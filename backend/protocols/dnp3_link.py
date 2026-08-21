"""
DNP3, emulado.

Tampoco hay pila mantenida en Python puro, y una envoltura sobre la de C++
escondera lo unico que aqui importa: el buffer de eventos. Un stack real lo
gestiona por ti; aqui se quiere que se vea llenarse.

Lo que se modela
----------------
  - **Datos estaticos y de evento**: lo estatico es «como esta ahora», lo de
    evento es «que ha cambiado». Son cosas distintas y se piden distinto.
  - **Clases 0/1/2/3**: la 0 es el estado completo y solo llega cuando el
    maestro hace una interrogacion de integridad. Las 1, 2 y 3 son eventos,
    y llegan solas si estan habilitadas las respuestas no solicitadas.
  - **Buffer de eventos**: tiene tamano finito. Cuando desborda se pierden
    los mas viejos y se enciende el bit IIN de desbordamiento.
  - **Direcciones de maestro y estacion**: si no casan, no hay dialogo.

El fallo de manual: poner todo en clase 0 y quejarse de que «no llega nada».
Llega, pero solo cuando alguien pregunta, y por defecto se pregunta cada 30
segundos. La otra cara: meterlo todo en clase 1 con respuestas no
solicitadas, y ahogar el enlace con eventos de una senal que cambia a 5 Hz.

Lo que NO se modela: la capa de enlace, la fragmentacion, la autenticacion
segura ni la sincronizacion horaria. Se dice aqui para que nadie crea que
esto interopera con equipo real.
"""

from __future__ import annotations

from bus import TagFrame
from contracts import ConfigField, Domain, ExpectedPoint

from .base import BaseLink, field_spec

GROUP_ANALOG = "30"  # Analog Input
GROUP_BINARY = "1"   # Binary Input
GROUP_NAMES = {GROUP_ANALOG: "g30 Analog Input", GROUP_BINARY: "g1 Binary Input"}

DEFAULT_MASTER = "1"
DEFAULT_OUTSTATION = "10"


class Dnp3Link(BaseLink):
    key = "dnp3"
    name = "DNP3"
    transport = "emulated"
    summary = "Clases 0/1/2/3, interrogacion de integridad y buffer de eventos."

    def __init__(self, session_code: str, expected_period: float) -> None:
        super().__init__(session_code, expected_period)
        # Buffer de eventos por dominio. Finito a proposito.
        self._events: dict[Domain, list[tuple[str, TagFrame]]] = {}
        self._overflow: dict[Domain, bool] = {}
        self._since_integrity: dict[Domain, float] = {}

    # --- Configuracion declarada ------------------------------------------

    # --- Mandos: CROB con seleccion previa --------------------------------

    def command_address(self, domain: Domain, tag: str) -> str:
        """Grupo 12 (Control Relay Output Block), mismo indice que la lectura."""
        entry = self.domain(domain)
        return f"g12 indice {entry.binding(tag, 'index', '0')}"

    async def command(self, domain: Domain, tag: str, value: float) -> tuple[str, str]:
        blocked = self.command_blocked(domain)
        if blocked is not None:
            self.log("publish", f"CROB {tag} abortado", blocked, ok=False)
            return "rejected", blocked

        entry = self.domain(domain)
        try:
            master = int(entry.setting("master", DEFAULT_MASTER))
        except ValueError:
            return "rejected", "Direccion de maestro invalida"

        if master != int(DEFAULT_MASTER):
            detail = f"La estacion no responde al maestro {master}"
            self.log("publish", "SELECT rechazado", detail, ok=False)
            return "rejected", detail

        address = self.command_address(domain, tag)

        # Seleccion previa a la ejecucion: el maestro SELECCIONA el punto, la
        # estacion devuelve el mismo objeto como acuse, y solo entonces se
        # OPERA. Existe para que un mando mal dirigido se detecte antes de
        # mover nada — si el eco no coincide, no se ejecuta.
        self.log("publish", f"SELECT {address}", f"CROB valor {value:g}")
        self.log("receive", f"SELECT confirmado {address}", "el objeto devuelto coincide")
        self.log("publish", f"OPERATE {address}", f"CROB valor {value:g}")

        return "delivered", f"CROB {address}: SELECT confirmado y OPERATE ejecutado"

    def settings_schema(self, domain: Domain) -> list[ConfigField]:
        entry = self.domain(domain)
        return [
            field_spec(
                "master", "Direccion del maestro", entry.setting("master", DEFAULT_MASTER),
                "number", hint="Si no coincide con la del centro de control, no hay dialogo.",
            ),
            field_spec(
                "outstation", "Direccion de la estacion",
                entry.setting("outstation", DEFAULT_OUTSTATION), "number",
            ),
            field_spec(
                "unsolicited", "Respuestas no solicitadas",
                entry.setting("unsolicited", "on"), "select", ["on", "off"],
                hint="Con «off» los eventos solo salen cuando el maestro pregunta.",
            ),
            field_spec(
                "integrity_s", "Interrogacion de integridad (s)",
                entry.setting("integrity_s", "30"), "number",
                hint="Cada cuanto se pide la clase 0 completa. Es lo unico que trae lo estatico.",
            ),
            field_spec(
                "buffer", "Tamano del buffer de eventos", entry.setting("buffer", "50"), "number",
                hint="Cuando desborda se pierden los eventos mas viejos y salta el bit IIN.",
            ),
        ]

    def binding_schema(self, domain: Domain, tag: str, index: int) -> list[ConfigField]:
        entry = self.domain(domain)
        return [
            field_spec(
                "index", "Indice de punto", entry.binding(tag, "index", str(index)), "number",
                hint="Dentro de su grupo. Equivocado, aterriza en otro punto.",
            ),
            field_spec(
                "group", "Grupo", entry.binding(tag, "group", GROUP_ANALOG), "select",
                [GROUP_ANALOG, GROUP_BINARY],
            ),
            field_spec(
                # Por defecto clase 0: llega, pero solo en la interrogacion de
                # integridad. Es el defecto que provoca el «no llega nada».
                "class", "Clase", entry.binding(tag, "class", "0"), "select",
                ["0", "1", "2", "3"],
                hint="0 estatica (solo por interrogacion) · 1-3 eventos.",
            ),
        ]

    def expected_points(
        self, domain: Domain, variables: list[tuple[str, str]]
    ) -> list[ExpectedPoint]:
        return [
            ExpectedPoint(
                tag=tag,
                label=label,
                address=f"{GROUP_NAMES[GROUP_ANALOG]} indice {i} · clase 2",
            )
            for i, (tag, label) in enumerate(variables)
        ]

    # --- Ciclo ------------------------------------------------------------

    async def publish(self, domain: Domain, frames: list[TagFrame]) -> None:
        if self.suspended:
            return
        entry = self.domain(domain)

        try:
            master = int(entry.setting("master", DEFAULT_MASTER))
            buffer_size = max(1, int(entry.setting("buffer", "50")))
            integrity = max(1.0, float(entry.setting("integrity_s", "30")))
        except ValueError:
            return
        unsolicited = entry.setting("unsolicited", "on") == "on"

        if master != int(DEFAULT_MASTER):
            entry.published += len(frames)
            if entry.published % 45 == 0:
                self.log(
                    "publish", f"Maestro {master} no reconocido",
                    f"la estacion responde al maestro {DEFAULT_MASTER}", ok=False,
                )
            return

        events = self._events.setdefault(domain, [])
        static: dict[int, TagFrame] = {}

        for frame in frames:
            try:
                index = int(entry.binding(frame.tag, "index", "0"))
            except ValueError:
                continue
            klass = entry.binding(frame.tag, "class", "0")
            entry.note_sent(frame.tag)

            if klass == "0":
                # Estatica: se queda esperando a la interrogacion.
                static[index] = frame
                continue

            events.append((f"idx-{index}", frame))

        # Desbordamiento: se pierden los MAS VIEJOS, que es lo que hace un
        # equipo real, y se enciende el bit IIN.
        if len(events) > buffer_size:
            dropped = len(events) - buffer_size
            del events[:dropped]
            if not self._overflow.get(domain):
                self._overflow[domain] = True
                self.fail(
                    f"Buffer de eventos desbordado ({buffer_size}): "
                    f"{dropped} eventos perdidos, bit IIN 2.3 encendido"
                )
                self.log(
                    "publish", "IIN 2.3 · buffer de eventos desbordado",
                    f"se descartan los {dropped} eventos mas antiguos", ok=False,
                )

        # Interrogacion de integridad: trae la clase 0 completa.
        elapsed = self._since_integrity.get(domain, 0.0) + self.expected_period
        do_integrity = elapsed >= integrity
        if do_integrity:
            self._since_integrity[domain] = 0.0
        else:
            self._since_integrity[domain] = elapsed

        delivered: dict[str, TagFrame] = dict(entry.inbox)

        if do_integrity and static:
            for index, frame in static.items():
                delivered[f"idx-{index}"] = frame
                entry.received += 1
            self.log(
                "receive", "Respuesta a interrogacion de integridad (clase 0)",
                f"{len(static)} puntos estaticos", ok=True,
            )

        if unsolicited and events:
            for key, frame in events:
                delivered[key] = frame
                entry.received += 1
            events.clear()
            self._overflow[domain] = False

        entry.inbox = delivered

        if entry.published % 45 == 0:
            pending = len(events)
            self.log(
                "publish",
                f"Eventos en buffer: {pending}/{buffer_size}",
                f"no solicitadas {'on' if unsolicited else 'off'} · "
                f"integridad cada {integrity:.0f}s",
                ok=pending < buffer_size,
            )
