"""
Como se declara un proceso.

Un modelo es una declaracion (que variables tiene, que se puede accionar,
que alarmas vigila) mas una funcion `step` **pura**. Esa pureza es lo que
hace que se pueda probar sin motor, sin sockets y sin partida: se le da un
estado y unas entradas, y se comprueba la curva de respuesta.

Anadir un dominio nuevo es escribir una clase que cumpla `ProcessModel` y
registrarla. El motor no cambia.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Literal, Protocol, runtime_checkable

from contracts import Domain

# Estado y entradas son diccionarios planos de numeros: sencillos de
# serializar, de comparar en las pruebas y de guardar para repetir una
# partida. Los booleanos viajan como 0.0/1.0.
State = dict[str, float]
Inputs = dict[str, float]


@dataclass(frozen=True, slots=True)
class VariableSpec:
    """Una magnitud observable del proceso."""

    key: str
    # Etiqueta ISA del instrumento (FT-101, PT-102…). Es la que veran tanto
    # el operario de campo como, mas adelante, el centro de control: que
    # coincidan es media conversacion resuelta cuando algo va mal.
    tag: str
    label: str
    unit: str
    kind: Literal["analog", "digital"]
    minimum: float
    maximum: float
    precision: int = 1
    # Ruido de medida, en unidades de ingenieria. Se aplica al muestrear,
    # no al integrar, para que el modelo siga siendo determinista.
    noise: float = 0.0


@dataclass(frozen=True, slots=True)
class ActuatorSpec:
    """Algo que el operario puede mover."""

    key: str
    tag: str
    label: str
    kind: Literal["binary", "analog"]
    unit: str = ""
    minimum: float = 0.0
    maximum: float = 1.0
    step: float = 1.0
    # Como se llaman los dos estados de un mando binario. Un interruptor no
    # esta «en marcha» sino cerrado, y un rearme no esta «parado». El
    # vocabulario de la interfaz es la senalizacion del que la opera: si no
    # coincide con el equipo, el operario duda.
    on_label: str = "En marcha"
    off_label: str = "Parado"
    # Palanca en vez de interruptor: vale 1 mientras se sujeta y vuelve a 0
    # al soltar. Los rearmes son asi en el equipo real y aqui tambien —
    # actuan por flanco, y un mando que se queda puesto anula el
    # enclavamiento que deberia proteger. Que sea el modelo quien lo declare
    # evita que la pantalla lo adivine por el nombre de la clave.
    momentary: bool = False


@dataclass(frozen=True, slots=True)
class AlarmSpec:
    """
    Una alarma con banda muerta y retardo.

    Los dos existen por la misma razon y son la mitad del oficio: sin banda
    muerta, una senal que oscila en torno al punto de consigna dispara y
    repone sin parar; sin retardo, cualquier transitorio normal —arrancar
    una bomba— levanta una alarma que no significa nada.
    """

    key: str
    tag: str
    label: str
    variable: str
    comparison: Literal["high", "low"]
    setpoint: float
    deadband: float
    on_delay: float
    off_delay: float = 0.0
    priority: Literal["low", "medium", "high"] = "medium"


@runtime_checkable
class ProcessModel(Protocol):
    """Un proceso simulado."""

    domain: Domain
    name: str
    variables: tuple[VariableSpec, ...]
    actuators: tuple[ActuatorSpec, ...]
    alarms: tuple[AlarmSpec, ...]

    def initial_state(self) -> State: ...

    def initial_inputs(self) -> Inputs: ...

    def step(self, state: State, inputs: Inputs, dt: float) -> State:
        """
        Avanza `dt` segundos. Pura: mismo estado y entradas, mismo
        resultado. Sin aleatoriedad, sin reloj, sin efectos.
        """
        ...


# --------------------------------------------------------------------------
# Utilidades numericas comunes a todos los modelos
# --------------------------------------------------------------------------


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def first_order(current: float, target: float, tau: float, dt: float) -> float:
    """
    Retardo de primer orden: τ·dx/dt = objetivo − x.

    Integrado con Euler explicito, que basta con τ >> dt (aqui el menor es
    1,2 s frente a un paso de 0,2 s). Se acota el factor a 1 para que un
    `dt` grande tras una pausa no haga que el valor se pase de largo y
    oscile.
    """
    if tau <= 0:
        return target
    return current + (target - current) * min(1.0, dt / tau)


@dataclass(slots=True)
class AlarmState:
    """Estado vivo de una alarma: activa o no, y cuanto lleva pendiente."""

    active: bool = False
    # Tiempo acumulado con la condicion cumplida (o incumplida) sin que el
    # retardo se haya consumido todavia.
    pending: float = 0.0
    since: float = 0.0


@dataclass(slots=True)
class AlarmEvaluator:
    """
    Evalua un juego de alarmas tick a tick.

    La condicion de disparo usa el punto de consigna; la de reposicion, el
    punto corrido por la banda muerta. Esa asimetria es lo que impide el
    parpadeo cuando la senal se queda justo en el limite.
    """

    specs: tuple[AlarmSpec, ...]
    states: dict[str, AlarmState] = field(default_factory=dict)
    # Los puntos de fabrica, para poder volver a ellos. `specs` lleva los
    # que estan puestos ahora mismo, que es lo que se evalua y lo que se
    # publica: si el centro cambia un limite, la pantalla del campo tiene
    # que ver el limite nuevo, no el del catalogo.
    defaults: tuple[AlarmSpec, ...] = field(init=False)

    def __post_init__(self) -> None:
        self.defaults = self.specs
        for spec in self.specs:
            self.states.setdefault(spec.key, AlarmState())

    def spec_of(self, key: str) -> AlarmSpec | None:
        return next((s for s in self.specs if s.key == key), None)

    def retune(self, key: str, setpoint: float | None) -> AlarmSpec | None:
        """
        Cambia el punto de consigna de una alarma, o lo devuelve al de fabrica.

        Reajustar limites es trabajo de sala de control de verdad —una
        maniobra programada, una estacion en verano— y por eso se puede
        hacer sin reiniciar la partida. Lo que no se toca es el resto de la
        alarma: la banda muerta y los retardos son lo que impide el
        parpadeo, y aflojarlos seria quitarle a la alarma lo que la hace
        creible.

        Devuelve la alarma ya reajustada, o `None` si no existe.
        """
        spec = self.spec_of(key)
        if spec is None:
            return None
        base = next(d for d in self.defaults if d.key == key)
        tuned = base if setpoint is None else replace(spec, setpoint=setpoint)
        self.specs = tuple(tuned if s.key == key else s for s in self.specs)
        # El estado se deja como esta: si la alarma esta activa y el limite
        # nuevo ya no se cumple, repone por su banda muerta y su retardo
        # como cualquier otra vez. Bajarla a mano seria borrar una alarma
        # sin que nadie la haya leido.
        return tuned

    def evaluate(self, values: State, dt: float, elapsed: float) -> None:
        for spec in self.specs:
            state = self.states[spec.key]
            value = values.get(spec.variable)
            if value is None:
                continue

            if spec.comparison == "high":
                tripped = value > spec.setpoint
                cleared = value < spec.setpoint - spec.deadband
            else:
                tripped = value < spec.setpoint
                cleared = value > spec.setpoint + spec.deadband

            if not state.active:
                state.pending = state.pending + dt if tripped else 0.0
                if tripped and state.pending >= spec.on_delay:
                    state.active = True
                    state.pending = 0.0
                    state.since = elapsed
            else:
                state.pending = state.pending + dt if cleared else 0.0
                if cleared and state.pending >= spec.off_delay:
                    state.active = False
                    state.pending = 0.0

    def active_keys(self) -> tuple[str, ...]:
        return tuple(key for key, state in self.states.items() if state.active)
