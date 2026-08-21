"""
MQTT sobre Mosquitto, con broker real.

Publicador y suscriptor son conexiones distintas al broker, como en la
realidad son equipos distintos. Si el broker se cae, se cae de verdad.

El suscriptor se suscribe a los temas **uno a uno**, tomados de la lista de
puntos del centro de control. No usa `base/+`, y la diferencia importa: con
comodin, publicar en `.../pt_102` en vez de `.../pt-102` seguiria llegando, y
la errata —el fallo mas comun de todos— no tendria consecuencia.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any

import aiomqtt

from bus import TagFrame
from contracts import ConfigField, Domain, ExpectedPoint, LinkState, Quality

from .base import BaseLink, field_spec, now

RECONNECT_MIN = 1.0
RECONNECT_MAX = 10.0


def default_suffix(tag: str) -> str:
    """Convencion por defecto: la etiqueta ISA en minusculas."""
    return tag.lower()


def expected_base(session_code: str, domain: Domain) -> str:
    """Tema al que el centro de control esta suscrito."""
    return f"irs/{session_code.lower()}/{domain.value}"


class MqttLink(BaseLink):
    key = "mqtt"
    name = "MQTT"
    transport = "real"
    summary = "Temas jerarquicos, QoS y retencion. Publicar y suscribirse."

    def __init__(
        self,
        session_code: str,
        expected_period: float,
        host: str,
        port: int,
        username: str | None = None,
        password: str | None = None,
    ) -> None:
        super().__init__(session_code, expected_period)
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.client_id = f"irs-{session_code.lower()}"
        self.expected: dict[Domain, list[str]] = {}
        self._outbox: asyncio.Queue[tuple[str, bytes, int, bool]] = asyncio.Queue(maxsize=2000)
        self._tasks: list[asyncio.Task[None]] = []
        self._connected = False

    # --- Configuracion declarada ------------------------------------------

    def settings_schema(self, domain: Domain) -> list[ConfigField]:
        entry = self.domain(domain)
        return [
            field_spec(
                # Vacio por defecto: sin configurar no llega nada, y ahi
                # empieza el trabajo del puesto.
                "base_topic", "Tema base de publicacion", entry.setting("base_topic", ""),
                "text", hint="Cada senal se publica en <tema base>/<etiqueta>.",
            ),
            field_spec(
                "qos", "QoS", entry.setting("qos", "1"), "select", ["0", "1", "2"],
                hint="0 como mucho una vez · 1 al menos una vez · 2 exactamente una.",
            ),
            field_spec(
                "retain", "Retener", entry.setting("retain", "off"), "select", ["on", "off"],
                hint="El broker guarda el ultimo valor. Comodo, y una trampa: puede ser viejo.",
            ),
        ]

    def binding_schema(self, domain: Domain, tag: str, index: int) -> list[ConfigField]:
        entry = self.domain(domain)
        return [
            field_spec(
                "suffix", "Sufijo del tema", entry.binding(tag, "suffix", default_suffix(tag)),
                "text", hint="Se anade al tema base.",
            )
        ]

    def expected_points(
        self, domain: Domain, variables: list[tuple[str, str]]
    ) -> list[ExpectedPoint]:
        base = expected_base(self.session_code, domain)
        self.expected[domain] = [f"{base}/{default_suffix(tag)}" for tag, _ in variables]
        return [
            ExpectedPoint(tag=tag, label=label, address=f"{base}/{default_suffix(tag)}")
            for tag, label in variables
        ]

    def topic_for(self, domain: Domain, tag: str) -> str:
        entry = self.domain(domain)
        base = entry.setting("base_topic", "").strip("/")
        suffix = entry.binding(tag, "suffix", default_suffix(tag))
        return f"{base}/{suffix}" if base else suffix

    # --- Ciclo de vida ------------------------------------------------------

    async def start(self) -> None:
        await super().start()
        if not self._tasks:
            self._tasks = [
                asyncio.create_task(self._publisher()),
                asyncio.create_task(self._subscriber()),
            ]

    async def stop(self) -> None:
        tasks, self._tasks = self._tasks, []
        for task in tasks:
            task.cancel()
        for task in tasks:
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._connected = False
        await super().stop()

    # --- Interfaz de enlace ------------------------------------------------

    async def publish(self, domain: Domain, frames: list[TagFrame]) -> None:
        entry = self.domain(domain)
        if self.suspended or not entry.setting("base_topic"):
            return

        try:
            qos = int(entry.setting("qos", "1"))
        except ValueError:
            qos = 1
        retain = entry.setting("retain", "off") == "on"

        for frame in frames:
            topic = self.topic_for(domain, frame.tag)
            payload = json.dumps(
                {
                    "tag": frame.tag, "tag_id": frame.tag_id, "label": frame.label,
                    "unit": frame.unit, "kind": frame.kind, "value": frame.value,
                    "quality": frame.field_quality.value,
                    # El sello viaja DENTRO del mensaje: si el enlace se
                    # atasca, el dato conserva su edad de origen.
                    "source_ts": frame.source_ts.isoformat(),
                    "minimum": frame.minimum, "maximum": frame.maximum,
                    "precision": frame.precision,
                }
            ).encode()

            try:
                self._outbox.put_nowait((topic, payload, qos, retain))
            except asyncio.QueueFull:
                self.fail("Cola de salida llena: se descartan tramas")
                return
            entry.note_sent(frame.tag)

        if entry.published % 45 == 0:
            self.log(
                "publish", f"PUBLISH {self.topic_for(domain, frames[0].tag)} …",
                f"QoS {qos}{' · retenido' if retain else ''} · {len(frames)} temas",
            )

    def publish_raw(self, topic: str, payload: bytes, qos: int = 1, retain: bool = False) -> bool:
        """
        Saca un mensaje que no es de ningun dominio por el mismo broker.

        Lo usa la red de medida avanzada: la cabecera de AMI es otro cliente
        del mismo bus, igual que en una empresa de verdad, y no tiene por que
        montar su propia conexion. Devuelve si salio — con el broker caido no
        sale, y quien llama lo dice en su monitor en vez de fingir que si.
        """
        if self.suspended or not self._connected:
            return False
        try:
            self._outbox.put_nowait((topic, payload, qos, retain))
        except asyncio.QueueFull:
            self.fail("Cola de salida llena: se descarta una lectura de medida")
            return False
        return True

    def state(self, domain: Domain) -> LinkState:
        if not self._connected:
            return LinkState.down
        return super().state(domain)

    # --- Mandos -----------------------------------------------------------

    def command_address(self, domain: Domain, tag: str) -> str:
        """Rama de mando bajo el mismo tema base: `<base>/cmd/<sufijo>`."""
        entry = self.domain(domain)
        base = entry.setting("base_topic", "").strip("/")
        suffix = entry.binding(tag, "suffix", default_suffix(tag))
        return f"{base}/cmd/{suffix}" if base else f"cmd/{suffix}"

    async def command(self, domain: Domain, tag: str, value: float) -> tuple[str, str]:
        blocked = self.command_blocked(domain)
        if blocked is not None:
            self.log("publish", f"PUBLISH mando {tag} abortado", blocked, ok=False)
            return "rejected", blocked

        topic = self.command_address(domain, tag)
        payload = json.dumps({"tag": tag, "value": value}).encode()
        try:
            # QoS 2 para los mandos: «exactamente una vez». Un mando
            # duplicado abre y cierra un interruptor, y eso no se arregla
            # reintentando.
            self._outbox.put_nowait((topic, payload, 2, False))
        except asyncio.QueueFull:
            self.fail("Cola de salida llena: el mando no salio")
            return "rejected", "Cola de salida llena"

        self.log("publish", f"PUBLISH {topic}", f"QoS 2 · valor {value:g}")
        # MQTT no lleva confirmacion de aplicacion: el QoS 2 garantiza la
        # entrega al broker, no que nadie lo haya ejecutado. Se dice asi.
        return "delivered", f"Publicado en {topic} con QoS 2 (entrega al broker, no ejecucion)"

    # --- Tareas de conexion ------------------------------------------------

    async def _publisher(self) -> None:
        delay = RECONNECT_MIN
        while True:
            try:
                async with aiomqtt.Client(
                    self.host, self.port, identifier=f"{self.client_id}-pub",
                    username=self.username, password=self.password,
                ) as client:
                    self._connected = True
                    self.connected_since = now()
                    self.last_error = None
                    delay = RECONNECT_MIN
                    while True:
                        topic, payload, qos, retain = await self._outbox.get()
                        await client.publish(topic, payload, qos=qos, retain=retain)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._connected = False
                self.connected_since = None
                self.fail(f"{type(exc).__name__}: {exc}")
                await asyncio.sleep(delay)
                delay = min(delay * 2, RECONNECT_MAX)

    async def _subscriber(self) -> None:
        delay = RECONNECT_MIN
        while True:
            try:
                async with aiomqtt.Client(
                    self.host, self.port, identifier=f"{self.client_id}-sub",
                    username=self.username, password=self.password,
                ) as client:
                    delay = RECONNECT_MIN
                    for topics in self.expected.values():
                        for topic in topics:
                            await client.subscribe(topic, qos=1)
                    async for message in client.messages:
                        self._ingest(str(message.topic), message.payload)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.fail(f"{type(exc).__name__}: {exc}")
                for entry in self.domains.values():
                    entry.inbox.clear()
                await asyncio.sleep(delay)
                delay = min(delay * 2, RECONNECT_MAX)

    def _ingest(self, topic: str, payload: Any) -> None:
        raw = payload.decode() if isinstance(payload, (bytes, bytearray)) else str(payload or "")
        domain = next(
            (d for d in Domain if topic.startswith(expected_base(self.session_code, d) + "/")), None
        )
        if domain is None:
            return

        try:
            data = json.loads(raw)
            frame = TagFrame(
                tag_id=data["tag_id"], tag=data["tag"], label=data["label"],
                unit=data["unit"], kind=data["kind"], value=data["value"],
                field_quality=Quality(data["quality"]),
                source_ts=datetime.fromisoformat(data["source_ts"]),
                minimum=data["minimum"], maximum=data["maximum"], precision=data["precision"],
            )
        except Exception as exc:
            self.fail(f"Trama ilegible en {topic}: {exc}")
            return

        entry = self.domain(domain)
        entry.inbox[topic] = frame
        entry.received += 1
        if entry.received % 45 == 0:
            self.log("receive", f"MESSAGE {topic}", raw[:110])
