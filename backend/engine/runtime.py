"""
El bucle de simulacion.

Una tarea por partida, a 5 Hz. El servidor es el unico que calcula estado:
el cliente pide mover un actuador y pinta lo que le llega.

Paso fijo con acumulador
------------------------
El modelo avanza **siempre** en pasos de 0,2 s, nunca con un `dt` variable.
Si un tick llega tarde, se ejecutan varios pasos seguidos para ponerse al
dia en vez de dar un paso grande. Cuesta lo mismo y conserva las dos cosas
que importan: el tiempo del modelo sigue al reloj, y la simulacion es
reproducible — un `dt` que depende de la carga de la maquina haria que la
misma partida repetida diera otro resultado.

Si el retraso pasa de un limite (una pausa larga, la maquina suspendida) se
descarta en lugar de intentar recuperarlo: correr diez minutos de fisica de
golpe no sirve a nadie.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from contracts import (
    ActuatorView,
    AlarmView,
    Domain,
    ProcessFrame,
    VariableView,
)

from .energy import Substation
from .gas import GasStation
from .faults import Fault, FaultBook
from .homes import Neighbourhood
from .spec import AlarmEvaluator, AlarmSpec, Inputs, ProcessModel, State, clamp
from .water import WaterPlant

TICK_SECONDS = 0.2
# Cuantos pasos seguidos se admiten para recuperar retraso antes de tirar
# la toalla. Cuatro son 0,8 s: cubre un pico de carga, no una suspension.
MAX_CATCHUP_STEPS = 4


# --------------------------------------------------------------------------
# Registro de modelos
# --------------------------------------------------------------------------

# Anadir un dominio es escribir su modelo y ponerlo aqui. El motor no se
# entera: solo ve la interfaz `ProcessModel`.
MODELS: dict[Domain, Callable[[], ProcessModel]] = {
    Domain.water: WaterPlant,
    Domain.gas: GasStation,
    Domain.energy: Substation,
}


def available_domains() -> tuple[Domain, ...]:
    return tuple(MODELS)


# --------------------------------------------------------------------------
# Una instancia de proceso
# --------------------------------------------------------------------------


@dataclass(slots=True)
class ProcessInstance:
    """Un proceso vivo: su modelo, su estado y sus alarmas."""

    model: ProcessModel
    seed: int
    state: State = field(default_factory=dict)
    inputs: Inputs = field(default_factory=dict)
    alarms: AlarmEvaluator = field(init=False)
    faults: FaultBook = field(default_factory=FaultBook)
    tick: int = 0
    elapsed: float = 0.0

    def __post_init__(self) -> None:
        if not self.state:
            self.state = self.model.initial_state()
        if not self.inputs:
            self.inputs = self.model.initial_inputs()
        self.alarms = AlarmEvaluator(self.model.alarms)

    def advance(self, dt: float) -> None:
        self.state = self.model.step(self.state, self.inputs, dt)
        self.tick += 1
        self.elapsed += dt
        self.faults.advance(dt)
        # Las alarmas se evaluan sobre el estado REAL, no sobre la lectura
        # averiada. Es lo que hace un enclavamiento cableado a proceso; el
        # desajuste entre lo que ve el operario y lo que hace la planta es
        # justamente lo que ensena una deriva.
        self.alarms.evaluate(self.state, dt, self.elapsed)

    def actuate(self, key: str, value: float) -> str | None:
        """Mueve un actuador. Devuelve el motivo si se rechaza."""
        spec = next((a for a in self.model.actuators if a.key == key), None)
        if spec is None:
            return f"Este proceso no tiene el actuador «{key}»"

        # Un actuador agarrotado ACEPTA la orden y no se mueve. No devuelve
        # error a proposito: la unica pista es que la senalizacion de retorno
        # no sigue al mando, como en el equipo real.
        if self.faults.actuator_blocked(key) is not None:
            return None

        if spec.kind == "binary":
            self.inputs[key] = 1.0 if value >= 0.5 else 0.0
        else:
            # Los actuadores analogicos se declaran en unidades de operario
            # (0-100 %) y el modelo trabaja normalizado.
            span = spec.maximum - spec.minimum or 1.0
            self.inputs[key] = clamp((value - spec.minimum) / span, 0.0, 1.0)
        return None

    def retune(self, key: str, setpoint: float | None) -> str | None:
        """
        Reajusta el punto de una alarma. Devuelve el motivo si se rechaza.

        Un limite fuera de la escala del instrumento no es un limite: es una
        alarma que no puede sonar (o que no puede callar). Se comprueba
        contra el rango de la variable que vigila, que es lo mismo que hace
        un SCADA cuando le escribes un limite absurdo.
        """
        spec = self.alarms.spec_of(key)
        if spec is None:
            return f"Este proceso no tiene la alarma «{key}»"

        if setpoint is not None:
            variable = next(
                (v for v in self.model.variables if v.key == spec.variable), None
            )
            if variable is not None and not (variable.minimum <= setpoint <= variable.maximum):
                return (
                    f"{spec.tag} mide de {variable.minimum:g} a {variable.maximum:g} "
                    f"{variable.unit}: {setpoint:g} queda fuera de escala"
                )

        self.alarms.retune(key, setpoint)
        return None

    def _noise(self, key: str, amplitude: float) -> float:
        """
        Ruido de medida reproducible.

        Va sembrado con (semilla, tick, variable), asi que no depende del
        orden de evaluacion ni de cuantos clientes esten mirando: repetir la
        partida da exactamente las mismas lecturas.
        """
        if amplitude <= 0:
            return 0.0
        rng = random.Random(f"{self.seed}:{self.tick}:{key}")
        return rng.uniform(-amplitude, amplitude)

    def frame(self) -> ProcessFrame:
        """Construye la foto que ve el operario de campo."""
        variables = []
        for spec in self.model.variables:
            raw = self.state.get(spec.key, 0.0)
            good = True
            if spec.kind == "analog":
                # La posicion de valvula se guarda normalizada y se muestra
                # en porcentaje, que es como la lee un operario.
                if spec.unit == "%" and spec.maximum == 100 and raw <= 1.0:
                    raw *= 100.0
                # Los fallos actuan aqui, entre la fisica y el ruido: es donde
                # se cuela una averia de instrumentacion de verdad.
                raw, good = self.faults.apply_to_reading(spec.tag, raw)
                raw = clamp(raw + self._noise(spec.key, spec.noise), spec.minimum, spec.maximum)
            else:
                _, good = self.faults.apply_to_reading(spec.tag, raw)
            variables.append(
                VariableView(
                    key=spec.key,
                    tag=spec.tag,
                    label=spec.label,
                    unit=spec.unit,
                    kind=spec.kind,
                    value=round(raw, spec.precision),
                    minimum=spec.minimum,
                    maximum=spec.maximum,
                    precision=spec.precision,
                    good=good,
                )
            )

        actuators = []
        for spec in self.model.actuators:
            raw = self.inputs.get(spec.key, 0.0)
            value = raw if spec.kind == "binary" else spec.minimum + raw * (
                spec.maximum - spec.minimum
            )
            actuators.append(
                ActuatorView(
                    key=spec.key,
                    tag=spec.tag,
                    label=spec.label,
                    kind=spec.kind,
                    unit=spec.unit,
                    value=round(value, 1),
                    minimum=spec.minimum,
                    maximum=spec.maximum,
                    step=spec.step,
                    on_label=spec.on_label,
                    off_label=spec.off_label,
                    momentary=spec.momentary,
                )
            )

        # De `self.alarms.specs`, no de `self.model.alarms`: si el centro ha
        # reajustado un limite, el campo tiene que ver el limite que hay
        # puesto. Dos pantallas con dos limites distintos para la misma
        # alarma es la discusion que nadie quiere tener por radio.
        alarms = [
            AlarmView(
                key=spec.key,
                tag=spec.tag,
                label=spec.label,
                active=self.alarms.states[spec.key].active,
                priority=spec.priority,
                setpoint=spec.setpoint,
                comparison=spec.comparison,
                on_delay=spec.on_delay,
            )
            for spec in self.alarms.specs
        ]

        return ProcessFrame(
            domain=self.model.domain,
            name=self.model.name,
            tick=self.tick,
            elapsed=round(self.elapsed, 2),
            variables=variables,
            actuators=actuators,
            alarms=alarms,
        )


# --------------------------------------------------------------------------
# El motor de una partida
# --------------------------------------------------------------------------

Emit = Callable[[Domain, ProcessFrame], Awaitable[None]]
# Se llama una vez por lote de pasos, con el numero de ciclo. Es por donde
# salen las vistas que no son de un dominio: el barrio y la red de medida.
Tick = Callable[[int], Awaitable[None]]


class SessionEngine:
    """Los procesos de una partida, el barrio que los consume y el bucle."""

    def __init__(
        self,
        session_id: str,
        seed: int,
        domains: tuple[Domain, ...],
        emit: Emit,
        on_tick: Tick | None = None,
    ) -> None:
        self.session_id = session_id
        self.seed = seed
        self.emit = emit
        self.on_tick = on_tick
        self.paused = False
        self.overruns = 0
        self.emit_errors = 0
        self.last_emit_error: str | None = None
        self.cycles = 0

        self.processes: dict[Domain, ProcessInstance] = {
            domain: ProcessInstance(model=MODELS[domain](), seed=seed)
            for domain in domains
            if domain in MODELS
        }

        # El barrio comparte reloj con la fisica y no tiene el suyo. Es lo
        # que hace que la punta de las seis de la tarde caiga sobre el
        # alimentador en el mismo instante en las dos pantallas, y que una
        # pausa detenga a la gente igual que detiene a la planta.
        self.barrio = Neighbourhood(seed=seed)
        # Averias que han aparecido solas en alguna acometida y que todavia
        # no ha recogido nadie. Se drenan desde fuera: el motor no sabe a
        # quien avisar.
        self.pending_home_faults: list[tuple[str, str]] = []

        self._task: asyncio.Task[None] | None = None

    # --- Ciclo de vida ----------------------------------------------------

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        self.paused = False

    # --- Mandos -----------------------------------------------------------

    def actuate(self, domain: Domain, actuator: str, value: float) -> str | None:
        process = self.processes.get(domain)
        if process is None:
            return "Ese proceso no esta en marcha"
        return process.actuate(actuator, value)

    def retune(self, domain: Domain, alarm: str, setpoint: float | None) -> str | None:
        process = self.processes.get(domain)
        if process is None:
            return "Ese proceso no esta en marcha"
        return process.retune(alarm, setpoint)

    def alarm_specs(self, domain: Domain) -> tuple[AlarmSpec, ...] | None:
        """Los puntos vigentes de un dominio, ya reajustados si los tocaron."""
        process = self.processes.get(domain)
        return process.alarms.specs if process else None

    def inject(self, domain: Domain, fault: Fault) -> str | None:
        process = self.processes.get(domain)
        if process is None:
            return "Ese proceso no esta en marcha"
        process.faults.inject(fault)
        return None

    def clear_fault(self, domain: Domain, kind: str, target: str = "") -> bool:
        process = self.processes.get(domain)
        return process.faults.clear(kind, target) if process else False

    def frame(self, domain: Domain) -> ProcessFrame | None:
        process = self.processes.get(domain)
        return process.frame() if process else None

    # --- Bucle ------------------------------------------------------------

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        previous = loop.time()
        accumulator = 0.0

        while True:
            await asyncio.sleep(TICK_SECONDS)
            now = loop.time()
            accumulator += now - previous
            previous = now

            if self.paused:
                # En pausa el tiempo del modelo no corre. Se descarta lo
                # acumulado para no soltar una rafaga al reanudar.
                accumulator = 0.0
                continue

            steps = 0
            while accumulator >= TICK_SECONDS and steps < MAX_CATCHUP_STEPS:
                # El barrio PRIMERO: la demanda de este paso es la que la
                # fisica tiene que atender en este paso. Al reves, la planta
                # respondia siempre a la demanda anterior y la punta llegaba
                # con un tick de retraso.
                for home, kind in self.barrio.step(TICK_SECONDS):
                    self.pending_home_faults.append((home.niu, kind))
                for domain, demand in self.barrio.inputs().items():
                    if process := self.processes.get(domain):
                        process.inputs["homes"] = demand

                for process in self.processes.values():
                    process.advance(TICK_SECONDS)
                accumulator -= TICK_SECONDS
                steps += 1
                self.cycles += 1

            if accumulator >= TICK_SECONDS:
                # Retraso mayor del recuperable: se tira. Correr diez
                # minutos de fisica de golpe no le sirve a nadie.
                self.overruns += 1
                accumulator = 0.0

            if steps:
                for domain, process in self.processes.items():
                    try:
                        await self.emit(domain, process.frame())
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        # Un fallo al entregar una foto NO puede parar la
                        # planta. Antes de este guardia, un error de
                        # serializacion mataba la tarea entera y la partida
                        # se quedaba congelada sin que nadie supiera por que.
                        self.emit_errors += 1
                        self.last_emit_error = f"{type(exc).__name__}: {exc}"

            # El barrio se publica aunque no haya ni un proceso en marcha:
            # una partida puede tener usuarios y ningun operario de campo, y
            # la red de medida sigue siendo suya.
            if steps and self.on_tick is not None:
                try:
                    await self.on_tick(self.cycles)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self.emit_errors += 1
                    self.last_emit_error = f"{type(exc).__name__}: {exc}"


# --------------------------------------------------------------------------
# Motores vivos, por partida
# --------------------------------------------------------------------------


class EngineRegistry:
    def __init__(self) -> None:
        self._engines: dict[str, SessionEngine] = {}

    def get(self, session_id: str) -> SessionEngine | None:
        return self._engines.get(session_id)

    def start(
        self,
        session_id: str,
        seed: int,
        domains: tuple[Domain, ...],
        emit: Emit,
        on_tick: Tick | None = None,
    ) -> SessionEngine:
        existing = self._engines.get(session_id)
        if existing is not None:
            existing.resume()
            return existing

        engine = SessionEngine(session_id, seed, domains, emit, on_tick)
        self._engines[session_id] = engine
        engine.start()
        return engine

    async def stop(self, session_id: str) -> None:
        engine = self._engines.pop(session_id, None)
        if engine is not None:
            await engine.stop()

    def pause(self, session_id: str) -> None:
        if engine := self._engines.get(session_id):
            engine.pause()

    def resume(self, session_id: str) -> None:
        if engine := self._engines.get(session_id):
            engine.resume()


engines = EngineRegistry()
