"""
Barra de senales y enlace de datos.

Aqui vive la idea central de la Fase 4: **el valor nunca viaja solo**. Cada
lectura es una terna `(valor, calidad, sello de tiempo)`, y el sello se pone
en el campo, no al llegar. Eso es lo que permite que el centro de control
calcule la antiguedad de un dato en vez de suponer que es fresco.

El enlace de esta fase es directo y perfecto **a proposito**. Existe ya con
su forma definitiva —publicar, entregar, informar de su salud— para que el
centro de control se escriba contra calidad y antiguedad desde la primera
linea. Cuando en la Fase 5 lo sustituya MQTT o IEC-104, sera cambiar la
pieza y no reescribir la pantalla.

Reglas de derivacion de calidad, en orden de precedencia:

    no conectado   el enlace no esta establecido
    mala           el campo la marco mala, o la trama no se pudo decodificar
    obsoleta       antiguedad > 2 x periodo esperado
    buena          fresca, decodificada y marcada buena en origen
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Protocol

from contracts import (
    ActuatorView,
    AlarmLifecycle,
    AlarmRecord,
    ControlFrame,
    Domain,
    EventRecord,
    LinkHealth,
    LinkState,
    ProcessFrame,
    Quality,
    TagSample,
)
from engine.spec import AlarmSpec

# Cuantos periodos puede pasar un dato sin refrescarse antes de considerarse
# obsoleto. Dos deja margen para un tick perdido sin dar falsas alarmas.
STALE_PERIODS = 2.0


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------
# Lo que publica el campo
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TagFrame:
    """Una senal tal y como sale del campo, antes de cruzar el enlace."""

    tag_id: str
    tag: str
    label: str
    unit: str
    kind: str
    value: float | None
    # Calidad que asegura el propio campo. Un transmisor averiado o fuera de
    # rango publica `bad`; el enlace no puede saberlo por su cuenta.
    field_quality: Quality
    source_ts: datetime
    minimum: float
    maximum: float
    precision: int


def sample_process(domain: Domain, frame: ProcessFrame, now: datetime) -> list[TagFrame]:
    """Convierte la foto de un proceso en senales con calidad y sello."""
    return [
        TagFrame(
            tag_id=f"{domain.value}.{v.key}",
            tag=v.tag,
            label=v.label,
            unit=v.unit,
            kind=v.kind,
            value=v.value,
            # La calidad la asegura el campo: un transmisor averiado publica
            # `bad` y el enlace no puede saberlo por su cuenta.
            field_quality=Quality.good if v.good else Quality.bad,
            source_ts=now,
            minimum=v.minimum,
            maximum=v.maximum,
            precision=v.precision,
        )
        for v in frame.variables
    ]


def offline_tags(domain: Domain, model: object) -> list[TagFrame]:
    """
    Lista de puntos de un dominio sin nadie que lo opere.

    El centro de control necesita ver la lista completa aunque no llegue
    nada: una pantalla vacia no distingue «no hay datos» de «no hay
    pantalla». Con los puntos presentes y marcados sin conexion, la
    diferencia salta a la vista.
    """
    variables = getattr(model, "variables", ())
    return [
        TagFrame(
            tag_id=f"{domain.value}.{v.key}",
            tag=v.tag,
            label=v.label,
            unit=v.unit,
            kind=v.kind,
            value=None,
            field_quality=Quality.not_connected,
            source_ts=_now(),
            minimum=v.minimum,
            maximum=v.maximum,
            precision=v.precision,
        )
        for v in variables
    ]


# --------------------------------------------------------------------------
# El enlace
# --------------------------------------------------------------------------


class Link(Protocol):
    """
    Interfaz unica de todos los enlaces.

    La cumpliran igual el enlace directo de hoy y el MQTT, Modbus, DNP3 o
    IEC-104 de la Fase 6. El resto del sistema solo ve esto.
    """

    protocol: str
    expected_period: float

    async def publish(self, domain: Domain, frames: list[TagFrame]) -> None: ...

    def deliver(self, domain: Domain) -> list[TagFrame] | None: ...

    def state(self, domain: Domain) -> LinkState: ...

    def health(self, domain: Domain) -> LinkHealth: ...


@dataclass
class DirectLink:
    """
    Enlace directo: entrega lo publicado, intacto.

    No pierde tramas, no las retrasa y no las corrompe. Es deliberado: el
    valor de esta fase esta en que el camino exista, no en que falle. Los
    modos de fallo llegan con la capa de comunicaciones de verdad.
    """

    expected_period: float
    protocol: str = "direct"
    _buffer: dict[Domain, list[TagFrame]] = field(default_factory=dict)
    _last_rx: dict[Domain, datetime] = field(default_factory=dict)

    async def publish(self, domain: Domain, frames: list[TagFrame]) -> None:
        self._buffer[domain] = frames
        self._last_rx[domain] = _now()

    def deliver(self, domain: Domain) -> list[TagFrame] | None:
        return self._buffer.get(domain)

    def state(self, domain: Domain) -> LinkState:
        return LinkState.established if domain in self._buffer else LinkState.down

    async def command(self, domain: Domain, tag: str, value: float) -> tuple[str, str]:
        """Sin protocolo por medio, el mando llega si el enlace esta vivo."""
        if self.state(domain) is not LinkState.established:
            return "rejected", "El enlace directo no esta entregando datos"
        return "delivered", f"Entregado directamente a {tag}"

    def health(self, domain: Domain) -> LinkHealth:
        last = self._last_rx.get(domain)
        return LinkHealth(
            protocol=self.protocol,
            state=self.state(domain),
            expected_period=self.expected_period,
            last_rx=last.isoformat() if last else None,
            latency_ms=0.0,
        )


# --------------------------------------------------------------------------
# Derivacion de calidad
# --------------------------------------------------------------------------


def derive(
    frame: TagFrame, now: datetime, expected_period: float, link_state: LinkState
) -> TagSample:
    """
    Aplica las reglas de calidad. El cliente nunca las calcula.

    El orden importa: sin enlace da igual lo fresco que fuera el dato, y una
    lectura marcada mala en origen no mejora por ser reciente.
    """
    if link_state is not LinkState.established:
        quality = Quality.not_connected
        value = None
    elif frame.field_quality is Quality.bad or frame.value is None:
        # Nunca se entrega un numero con calidad mala: mas vale un hueco
        # visible que un valor verosimil en el que alguien confie.
        quality = Quality.bad
        value = None
    elif now - frame.source_ts > timedelta(seconds=STALE_PERIODS * expected_period):
        # El valor sigue siendo el ultimo conocido; lo que cambia es que se
        # entrega diciendo que ya no es de fiar.
        quality = Quality.stale
        value = frame.value
    else:
        quality = frame.field_quality
        value = frame.value

    return TagSample(
        tag_id=frame.tag_id,
        tag=frame.tag,
        label=frame.label,
        unit=frame.unit,
        kind=frame.kind,  # type: ignore[arg-type]
        value=value,
        quality=quality,
        source_ts=frame.source_ts.isoformat(),
        minimum=frame.minimum,
        maximum=frame.maximum,
        precision=frame.precision,
    )


# --------------------------------------------------------------------------
# Libro de alarmas (ISA-18.2)
# --------------------------------------------------------------------------


@dataclass(slots=True)
class AlarmEntry:
    state: AlarmLifecycle = AlarmLifecycle.norm
    raised_at: datetime | None = None
    acked_by: str | None = None
    acked_at: datetime | None = None


@dataclass(slots=True)
class AlarmBook:
    """
    Ciclo de vida y reconocimiento de las alarmas de una partida.

    El motor decide si la condicion se cumple; aqui se lleva la cuenta de
    quien la ha visto. Son cosas distintas y se separan a proposito: una
    alarma que vuelve a normal sin que nadie la reconozca **no desaparece**,
    pasa a `rtn_unack` y sigue en la lista. Si se borrara sola, nadie se
    enteraria de que llego a saltar.
    """

    entries: dict[tuple[Domain, str], AlarmEntry] = field(default_factory=dict)

    def _entry(self, domain: Domain, key: str) -> AlarmEntry:
        return self.entries.setdefault((domain, key), AlarmEntry())

    def observe(
        self, domain: Domain, key: str, active: bool, now: datetime
    ) -> tuple[AlarmEntry, str | None]:
        """
        Actualiza el ciclo de vida y dice si hubo transicion.

        El llamante usa esa transicion para anotar el suceso: sin ella
        habria que comparar fotos enteras para saber que ha cambiado.
        """
        entry = self._entry(domain, key)
        transition: str | None = None

        if active:
            if entry.state in (AlarmLifecycle.norm, AlarmLifecycle.rtn_unack):
                entry.state = AlarmLifecycle.unack
                entry.raised_at = now
                entry.acked_by = None
                entry.acked_at = None
                transition = "raised"
        else:
            if entry.state is AlarmLifecycle.unack:
                entry.state = AlarmLifecycle.rtn_unack
                transition = "cleared"
            elif entry.state is AlarmLifecycle.acked:
                entry.state = AlarmLifecycle.norm
                entry.raised_at = None
                transition = "cleared"
        return entry, transition

    def acknowledge(self, domain: Domain, key: str, who: str, now: datetime) -> bool:
        """Reconoce. Devuelve False si no habia nada que reconocer."""
        entry = self._entry(domain, key)
        if entry.state is AlarmLifecycle.unack:
            entry.state = AlarmLifecycle.acked
        elif entry.state is AlarmLifecycle.rtn_unack:
            # Ya volvio a normal: reconocerla la retira de la lista.
            entry.state = AlarmLifecycle.norm
            entry.raised_at = None
        else:
            return False

        entry.acked_by = who
        entry.acked_at = now
        return True

    def record(
        self,
        domain: Domain,
        spec: AlarmSpec,
        active: bool,
        default: AlarmSpec | None = None,
        scale: tuple[float, float, str] | None = None,
    ) -> AlarmRecord:
        entry = self._entry(domain, spec.key)
        return AlarmRecord(
            key=spec.key,
            tag=spec.tag,
            label=spec.label,
            domain=domain,
            state=entry.state,
            active=active,
            priority=spec.priority,
            setpoint=spec.setpoint,
            comparison=spec.comparison,
            raised_at=entry.raised_at.isoformat() if entry.raised_at else None,
            acked_by=entry.acked_by,
            acked_at=entry.acked_at.isoformat() if entry.acked_at else None,
            # Lo que hace falta para poder reajustar el limite con criterio:
            # de donde salio, cuanto margen hay y con que banda y retardo
            # esta puesto. Un limite que se cambia a ciegas no es un ajuste,
            # es una apuesta.
            default_setpoint=(default or spec).setpoint,
            on_delay=spec.on_delay,
            deadband=spec.deadband,
            unit=scale[2] if scale else "",
            minimum=scale[0] if scale else None,
            maximum=scale[1] if scale else None,
        )


# --------------------------------------------------------------------------
# Proyeccion para el centro de control
# --------------------------------------------------------------------------


def control_frame(
    domain: Domain,
    model: object,
    link: Link,
    book: AlarmBook,
    alarm_specs: tuple[AlarmSpec, ...],
    active_alarms: set[str],
    now: datetime,
    transitions: list[tuple[AlarmSpec, str]] | None = None,
    defaults: tuple[AlarmSpec, ...] | None = None,
) -> ControlFrame:
    """
    Construye lo que ve un puesto del centro de control.

    Se arma desde `link.deliver()`, **nunca** desde el estado del motor. Hoy
    el enlace no pierde nada y el resultado es el mismo, pero el camino ya
    es el definitivo: cuando la Fase 5 meta un protocolo por medio, lo que
    llegue aqui sera lo que ese protocolo haya conseguido entregar.
    """
    transitions = transitions if transitions is not None else []
    link_state = link.state(domain)
    delivered = link.deliver(domain)

    if delivered is None:
        delivered = offline_tags(domain, model)
        link_state = LinkState.down

    tags = [derive(f, now, link.expected_period, link_state) for f in delivered]

    # La escala del instrumento que vigila cada alarma, para que la sala
    # sepa entre que dos numeros puede mover el limite.
    scales = {
        v.key: (v.minimum, v.maximum, v.unit) for v in getattr(model, "variables", ())
    }
    factory = {d.key: d for d in (defaults or ())}

    alarms = []
    for spec in alarm_specs:
        active = spec.key in active_alarms
        _, transition = book.observe(domain, spec.key, active, now)
        if transition is not None:
            transitions.append((spec, transition))
        alarms.append(
            book.record(
                domain,
                spec,
                active,
                default=factory.get(spec.key),
                scale=scales.get(spec.variable),
            )
        )

    # Puntos de mando. El valor sale de la senalizacion de retorno que ha
    # llegado por el enlace —si la etiqueta coincide— y nunca del estado
    # interno del campo: el centro solo sabe lo que le han contado.
    feedback = {sample.tag: sample.value for sample in tags if sample.value is not None}
    commands = [
        ActuatorView(
            key=spec.key,
            tag=spec.tag,
            label=spec.label,
            kind=spec.kind,
            unit=spec.unit,
            value=round(feedback.get(spec.tag, 0.0), 1),
            minimum=spec.minimum,
            maximum=spec.maximum,
            step=spec.step,
            on_label=spec.on_label,
            off_label=spec.off_label,
            momentary=getattr(spec, "momentary", False),
        )
        for spec in getattr(model, "actuators", ())
    ]

    return ControlFrame(
        domain=domain,
        name=getattr(model, "name", domain.value),
        link=link.health(domain),
        tags=tags,
        alarms=alarms,
        commands=commands,
    )


def event(
    category: str, severity: str, text: str, domain: Domain | None = None
) -> EventRecord:
    return EventRecord(
        id=str(uuid.uuid4()),
        at=_now().isoformat(),
        category=category,  # type: ignore[arg-type]
        severity=severity,  # type: ignore[arg-type]
        text=text,
        domain=domain,
    )
