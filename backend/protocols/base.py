"""
Base comun de los enlaces.

Todos los protocolos cumplen la misma interfaz —publicar, entregar,
informar de su salud— y **describen su propia configuracion**. La consola
del operario no sabe que es MQTT ni que es Modbus: pinta los campos que el
protocolo declara. Anadir un protocolo es escribir una clase aqui y
registrarla; el frontend no se toca.

La regla que comparten todos
----------------------------
Una direccion equivocada **no se rechaza**. Se acepta y los datos van a
donde diga, que puede ser ningun sitio o el punto de al lado. Ningun enlace
comprueba su configuracion contra la del centro de control: eso seria
corregir al operario, y entonces no habria nada que operar.
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone

from bus import TagFrame
from contracts import (
    ConfigField,
    Domain,
    ExpectedPoint,
    FrameLogEntry,
    LinkCounters,
    LinkHealth,
    LinkState,
)

FRAME_LOG_SIZE = 40


def now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class DomainState:
    """Contadores y buzon de un dominio dentro de un enlace."""

    domain: Domain
    settings: dict[str, str] = field(default_factory=dict)
    bindings: dict[str, dict[str, str]] = field(default_factory=dict)

    published: int = 0
    received: int = 0
    sent_counts: dict[str, int] = field(default_factory=dict)
    last_sent: dict[str, datetime] = field(default_factory=dict)

    # Lo ultimo que el lado receptor ha conseguido decodificar.
    inbox: dict[str, TagFrame] = field(default_factory=dict)

    def setting(self, key: str, default: str = "") -> str:
        return self.settings.get(key, default)

    def binding(self, tag: str, key: str, default: str = "") -> str:
        return self.bindings.get(tag, {}).get(key, default)

    def note_sent(self, tag: str) -> None:
        self.published += 1
        self.sent_counts[tag] = self.sent_counts.get(tag, 0) + 1
        self.last_sent[tag] = now()


class BaseLink(ABC):
    """Estado y utilidades que comparten todos los enlaces."""

    key: str = "base"
    name: str = "Enlace"
    transport: str = "emulated"
    summary: str = ""

    def __init__(self, session_code: str, expected_period: float) -> None:
        self.session_code = session_code
        self.expected_period = expected_period
        self.domains: dict[Domain, DomainState] = {}
        self.frames: deque[FrameLogEntry] = deque(maxlen=FRAME_LOG_SIZE)

        self.errors = 0
        self.last_error: str | None = None
        self.connected_since: datetime | None = None
        # Corte a mano, para practicar la reparacion sin tocar la infraestructura.
        self.suspended = False

    # --- Ciclo de vida (los enlaces con red lo sobrescriben) --------------

    async def start(self) -> None:
        self.connected_since = now()

    async def stop(self) -> None:
        self.connected_since = None

    # --- Estado por dominio ------------------------------------------------

    def domain(self, domain: Domain) -> DomainState:
        return self.domains.setdefault(domain, DomainState(domain=domain))

    def apply(self, domain: Domain, settings: dict[str, str], bindings: dict[str, dict[str, str]]) -> None:
        """Guarda la configuracion tal cual. Sin comprobarla contra nada."""
        entry = self.domain(domain)
        entry.settings.update({k: v.strip() for k, v in settings.items()})
        for tag, fields in bindings.items():
            entry.bindings.setdefault(tag, {}).update({k: v.strip() for k, v in fields.items()})

    def cut(self, domain: Domain) -> None:
        """Al cortar se vacia el buzon: sin datos, no datos viejos."""
        self.domain(domain).inbox.clear()

    # --- Interfaz de enlace ------------------------------------------------

    @abstractmethod
    async def publish(self, domain: Domain, frames: list[TagFrame]) -> None: ...

    # --- Mandos: el mismo enlace, en sentido contrario --------------------

    def command_address(self, domain: Domain, tag: str) -> str:
        """
        Direccion de mando de una senal, derivada de la de monitorizacion.

        Se deriva a proposito en vez de configurarse aparte: si el mapa de
        lectura esta mal, el de mando lo esta igual. Son el mismo enlace y
        deben romperse juntos.
        """
        return f"{tag}/cmd"

    def command_blocked(self, domain: Domain) -> str | None:
        """Motivo por el que este enlace no puede cursar mandos, si lo hay."""
        if self.suspended:
            return "El enlace esta cortado"
        if self.state(domain) is not LinkState.established:
            return "El enlace no esta entregando datos: no hay camino de vuelta"
        return None

    async def command(
        self, domain: Domain, tag: str, value: float
    ) -> tuple[str, str]:
        """
        Cursa un mando. Devuelve (resultado, detalle).

        A diferencia de la monitorizacion, aqui **siempre se responde**. Un
        mando que se pierde en silencio deja al centro de control creyendo
        que el equipo esta en un estado en el que no esta, y eso es peor que
        una lectura que falta.
        """
        blocked = self.command_blocked(domain)
        if blocked is not None:
            self.log("publish", f"Mando a {tag} rechazado", blocked, ok=False)
            return "rejected", blocked

        address = self.command_address(domain, tag)
        self.log("publish", f"Mando → {address}", f"valor {value:g}")
        return "delivered", f"Entregado en {address}"

    def deliver(self, domain: Domain) -> list[TagFrame] | None:
        entry = self.domains.get(domain)
        if entry is None or not entry.inbox:
            return None
        return list(entry.inbox.values())

    def state(self, domain: Domain) -> LinkState:
        if self.suspended:
            return LinkState.down
        entry = self.domains.get(domain)
        return LinkState.established if entry and entry.inbox else LinkState.down

    def health(self, domain: Domain) -> LinkHealth:
        entry = self.domains.get(domain)
        last = max(entry.last_sent.values(), default=None) if entry else None
        return LinkHealth(
            protocol=self.key,
            state=self.state(domain),
            expected_period=self.expected_period,
            last_rx=last.isoformat() if last else None,
            latency_ms=0.0,
        )

    def counters(self, domain: Domain) -> LinkCounters:
        entry = self.domain(domain)
        return LinkCounters(
            published=entry.published,
            received=entry.received,
            errors=self.errors,
            last_error=self.last_error,
            connected_since=self.connected_since.isoformat() if self.connected_since else None,
        )

    # --- Configuracion que declara el protocolo ---------------------------

    @abstractmethod
    def settings_schema(self, domain: Domain) -> list[ConfigField]: ...

    @abstractmethod
    def binding_schema(self, domain: Domain, tag: str, index: int) -> list[ConfigField]: ...

    @abstractmethod
    def expected_points(self, domain: Domain, variables: list[tuple[str, str]]) -> list[ExpectedPoint]: ...

    def defaults(self, domain: Domain, variables: list[tuple[str, str]]) -> None:
        """
        Rellena los valores por defecto al elegir el protocolo.

        Los defectos son deliberadamente **incompletos o plausibles pero
        equivocados**: si vinieran bien de fabrica no habria nada que
        configurar, que es justo el trabajo de este puesto.
        """
        entry = self.domain(domain)
        for schema_field in self.settings_schema(domain):
            entry.settings.setdefault(schema_field.key, schema_field.value)
        for index, (tag, _label) in enumerate(variables):
            for schema_field in self.binding_schema(domain, tag, index):
                entry.bindings.setdefault(tag, {}).setdefault(schema_field.key, schema_field.value)

    # --- Monitor -----------------------------------------------------------

    def log(self, direction: str, summary: str, detail: str, ok: bool = True) -> None:
        self.frames.appendleft(
            FrameLogEntry(
                id=uuid.uuid4().hex[:10],
                at=now().isoformat(),
                direction=direction,  # type: ignore[arg-type]
                summary=summary,
                detail=detail,
                ok=ok,
            )
        )

    def fail(self, message: str) -> None:
        self.errors += 1
        self.last_error = message


def field_spec(
    key: str,
    label: str,
    value: str,
    kind: str = "text",
    options: list[str] | None = None,
    hint: str = "",
) -> ConfigField:
    return ConfigField(
        key=key,
        label=label,
        value=value,
        kind=kind,  # type: ignore[arg-type]
        options=options or [],
        hint=hint,
    )
