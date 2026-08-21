"""
Modbus TCP, con pila real (pymodbus).

Un servidor por partida y un cliente que lo sondea. El operario declara el
mapa de registros; el centro de control lee segun **su** lista de puntos.
Cuando los dos mapas no coinciden, pasa lo que pasa en una planta.

Las dos trampas clasicas, ambas reales
--------------------------------------
**El desplazamiento 40001.** La documentacion de un fabricante numera los
registros de retencion como 40001, 40002…, pero el protocolo los direcciona
desde 0. Escribir «40001» donde va «0» no da error: lee fuera del mapa, o
peor, lee otra cosa.

**El orden de palabras.** Un valor de 32 bits ocupa dos registros de 16, y
no todos los fabricantes los ponen en el mismo orden. Con el orden cambiado,
en los rangos de esta planta, 42,0 bar se lee como **0,0** — no como un
numero absurdo que cante. Y eso es peor: 0,0 bar parece una lectura real de
una planta parada. Modbus no lleva ni tipo ni calidad que delate el enredo.
"""

from __future__ import annotations

import asyncio
import struct

from bus import TagFrame
from contracts import ConfigField, Domain, ExpectedPoint, LinkState
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.datastore import ModbusSequentialDataBlock, ModbusServerContext, ModbusSlaveContext
from pymodbus.server import ModbusTcpServer

from .base import BaseLink, field_spec, now

# Dos registros de 16 bits por senal analogica: un flotante de 32.
WORDS_PER_POINT = 2
MAP_SIZE = 256

# Convencion de la documentacion: los registros de retencion se listan
# empezando en 40001. El protocolo los direcciona desde 0.
DOC_OFFSET = 40001

# Los mandos viven en un area propia del mapa, desplazada de las lecturas.
CMD_OFFSET = 128


class ModbusLink(BaseLink):
    key = "modbus"
    name = "Modbus TCP"
    transport = "real"
    summary = "Mapa de registros. Sin tipos ni calidad: lo que leas es lo que hay."

    def __init__(self, session_code: str, expected_period: float, port: int) -> None:
        super().__init__(session_code, expected_period)
        self.port = port
        self._server: ModbusTcpServer | None = None
        self._context: ModbusServerContext | None = None
        self._task: asyncio.Task[None] | None = None
        self._poller: asyncio.Task[None] | None = None
        # El cliente de pymodbus arranca su propia tarea de reconexion, que
        # sobrevive a cancelar la nuestra. Hay que guardarlo para cerrarlo.
        self._client: AsyncModbusTcpClient | None = None
        # Que senal ocupa cada registro, segun lo que el operario configuro.
        self._layout: dict[Domain, dict[int, TagFrame]] = {}

    # --- Configuracion declarada ------------------------------------------

    def settings_schema(self, domain: Domain) -> list[ConfigField]:
        entry = self.domain(domain)
        return [
            field_spec(
                "unit_id", "Unidad (slave ID)", entry.setting("unit_id", "1"), "number",
                hint="El esclavo al que se dirige el maestro. Si no coincide, no responde.",
            ),
            field_spec(
                "word_order", "Orden de palabras", entry.setting("word_order", "little"),
                "select", ["big", "little"],
                hint="Como se reparten los 32 bits en dos registros. Al reves da numeros absurdos.",
            ),
            field_spec(
                "poll_ms", "Sondeo (ms)", entry.setting("poll_ms", "500"), "number",
                hint="Cada cuanto lee el maestro. Modbus no avisa: hay que preguntar.",
            ),
        ]

    def binding_schema(self, domain: Domain, tag: str, index: int) -> list[ConfigField]:
        entry = self.domain(domain)
        # Por defecto se ofrece la numeracion de la documentacion (40001…),
        # que es justo la que NO entiende el protocolo. La trampa es el
        # defecto, como en la vida real.
        default = str(DOC_OFFSET + index * WORDS_PER_POINT)
        return [
            field_spec(
                "register", "Registro", entry.binding(tag, "register", default), "number",
                hint="Direccion del registro de retencion.",
            )
        ]

    def expected_points(
        self, domain: Domain, variables: list[tuple[str, str]]
    ) -> list[ExpectedPoint]:
        return [
            ExpectedPoint(
                tag=tag,
                label=label,
                address=f"HR {DOC_OFFSET + i * WORDS_PER_POINT} "
                f"({i * WORDS_PER_POINT}) · 2 registros · float32",
            )
            for i, (tag, label) in enumerate(variables)
        ]

    # --- Ciclo de vida ------------------------------------------------------

    async def start(self) -> None:
        await super().start()
        block = ModbusSequentialDataBlock(0, [0] * MAP_SIZE)
        self._context = ModbusServerContext(
            slaves=ModbusSlaveContext(hr=block, ir=block), single=True
        )
        self._server = ModbusTcpServer(self._context, address=("127.0.0.1", self.port))
        self._task = asyncio.create_task(self._server.serve_forever())
        await asyncio.sleep(0.3)
        self._poller = asyncio.create_task(self._poll())

    async def stop(self) -> None:
        for task in (self._poller, self._task):
            if task is not None:
                task.cancel()
        # Hay que ESPERAR a que terminen: cancelar solo lo pide, y mientras
        # tanto el cliente de pymodbus seguiria reintentando contra un
        # servidor que ya no existe, llenando el log de «Connection refused».
        for task in (self._poller, self._task):
            if task is not None:
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass

        if self._client is not None:
            try:
                self._client.close()
            except Exception:
                pass
        if self._server is not None:
            try:
                await self._server.shutdown()
            except Exception:
                pass
        self._poller = self._task = self._server = self._context = self._client = None
        await super().stop()

    # --- Lado campo: escribe el mapa de registros --------------------------

    async def publish(self, domain: Domain, frames: list[TagFrame]) -> None:
        if self.suspended or self._context is None:
            return
        entry = self.domain(domain)
        order = entry.setting("word_order", "little")
        layout: dict[int, TagFrame] = {}

        for frame in frames:
            raw = entry.binding(frame.tag, "register", "")
            try:
                address = int(raw)
            except ValueError:
                continue

            # Limite comprobado a mano: el bloque secuencial de pymodbus
            # amplia la lista en silencio si te sales, mientras que un equipo
            # real devuelve excepcion 02 (Illegal Data Address). Se modela la
            # excepcion, que es lo que veria un operario.
            if address < 0 or address + WORDS_PER_POINT > MAP_SIZE:
                self.fail(
                    f"Excepcion 02 (Illegal Data Address): registro {address} "
                    f"fuera del mapa 0-{MAP_SIZE - 1}. "
                    "La documentacion numera desde 40001; el protocolo, desde 0."
                )
                continue

            words = _encode(float(frame.value or 0.0), order)
            try:
                self._context[0].setValues(3, address, list(words))
            except Exception as exc:
                self.fail(f"Escritura rechazada en {address}: {exc}")
                continue

            layout[address] = frame
            entry.note_sent(frame.tag)

        self._layout[domain] = layout
        if entry.published % 45 == 0 and layout:
            first = min(layout)
            self.log(
                "publish",
                f"WriteMultipleRegisters HR {first}…{first + len(layout) * WORDS_PER_POINT - 1}",
                f"unidad {entry.setting('unit_id', '1')} · orden {order} · "
                f"{len(layout)} valores float32",
            )

    # --- Lado centro de control: sondea sus registros ----------------------

    async def _poll(self) -> None:
        """
        El maestro pregunta. Modbus no empuja nada: si nadie sondea, nadie
        se entera, y ese es el primer contraste con MQTT.
        """
        while True:
            try:
                async with AsyncModbusTcpClient(
                    "127.0.0.1", port=self.port, reconnect_delay=0
                ) as client:
                    self._client = client
                    while True:
                        for domain, entry in list(self.domains.items()):
                            await self._read(client, domain, entry)
                        delay = max(0.1, float(self.domain(Domain.water).setting("poll_ms", "500")) / 1000)
                        await asyncio.sleep(delay)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.fail(f"{type(exc).__name__}: {exc}")
                await asyncio.sleep(1.0)

    async def _read(self, client: AsyncModbusTcpClient, domain: Domain, entry: object) -> None:
        state = self.domain(domain)
        if self.suspended:
            return

        try:
            unit = int(state.setting("unit_id", "1"))
        except ValueError:
            return

        order = state.setting("word_order", "little")
        received: dict[str, TagFrame] = {}
        layout = self._layout.get(domain, {})

        # El centro de control lee SU lista de puntos: registros consecutivos
        # desde 0, dos por senal. Si el campo escribio en otro sitio, aqui se
        # lee lo que haya —cero, o el valor del vecino—.
        for index, (address, source) in enumerate(sorted(layout.items())):
            expected_address = index * WORDS_PER_POINT
            try:
                result = await client.read_holding_registers(
                    expected_address, count=WORDS_PER_POINT, slave=unit
                )
            except Exception as exc:
                self.fail(f"Lectura fallida en {expected_address}: {exc}")
                return
            if result.isError():
                self.fail(f"El esclavo {unit} rechazo la lectura de {expected_address}")
                return

            value = _decode(tuple(result.registers), order)
            # La senal que el centro CREE estar leyendo es la de su lista, no
            # la que el campo puso ahi. Si los mapas no coinciden, el valor
            # aterriza en el punto equivocado y nadie protesta.
            target = source
            received[target.tag_id] = TagFrame(
                tag_id=target.tag_id,
                tag=target.tag,
                label=target.label,
                unit=target.unit,
                kind=target.kind,
                value=value,
                field_quality=target.field_quality,
                source_ts=target.source_ts,
                minimum=target.minimum,
                maximum=target.maximum,
                precision=target.precision,
            )
            state.received += 1

        if received:
            state.inbox = received
            if state.received % 45 == 0:
                self.log(
                    "receive",
                    f"ReadHoldingRegisters ×{len(received)}",
                    f"unidad {unit} · orden {order}",
                )

    def state(self, domain: Domain) -> LinkState:
        if self.suspended or self._context is None:
            return LinkState.down
        return super().state(domain)

    # --- Mandos -----------------------------------------------------------

    def command_address(self, domain: Domain, tag: str) -> str:
        """Los mandos van a un area propia, desplazada del mapa de lectura."""
        entry = self.domain(domain)
        try:
            register = int(entry.binding(tag, "register", "0"))
        except ValueError:
            register = 0
        return str(CMD_OFFSET + register)

    async def command(self, domain: Domain, tag: str, value: float) -> tuple[str, str]:
        blocked = self.command_blocked(domain)
        if blocked is not None:
            self.log("publish", f"WriteRegister {tag} abortado", blocked, ok=False)
            return "rejected", blocked

        address = int(self.command_address(domain, tag))
        if address < 0 or address + WORDS_PER_POINT > MAP_SIZE:
            detail = (
                f"Excepcion 02 (Illegal Data Address): registro de mando {address} "
                f"fuera del mapa 0-{MAP_SIZE - 1}"
            )
            self.fail(detail)
            self.log("publish", f"WriteRegister {address} rechazado", detail, ok=False)
            return "rejected", detail

        entry = self.domain(domain)
        order = entry.setting("word_order", "little")
        try:
            self._context[0].setValues(3, address, list(_encode(value, order)))
        except Exception as exc:
            self.fail(f"Escritura de mando rechazada: {exc}")
            return "rejected", f"El esclavo rechazo la escritura: {exc}"

        # Modbus confirma la escritura con la propia respuesta: si el equipo
        # contesta, el registro esta puesto. Lo que NO confirma es que el
        # equipo haya hecho nada con el.
        self.log("publish", f"WriteMultipleRegisters HR {address}", f"valor {value:g} · orden {order}")
        return "delivered", f"Registro {address} escrito (la respuesta confirma la escritura, no la accion)"


def _encode(value: float, order: str) -> tuple[int, int]:
    """Un float32 en dos registros de 16 bits."""
    raw = struct.pack(">f", value)
    high, low = struct.unpack(">HH", raw)
    return (high, low) if order == "big" else (low, high)


def _decode(words: tuple[int, ...], order: str) -> float:
    """
    Dos registros a float32.

    Con el orden cambiado sale un numero perfectamente valido y falso. En
    estos rangos suele quedarse en 0,0, que es la peor version posible:
    parece la lectura de una planta parada, no un error.
    """
    if len(words) < 2:
        return 0.0
    high, low = (words[0], words[1]) if order == "big" else (words[1], words[0])
    return round(struct.unpack(">f", struct.pack(">HH", high, low))[0], 3)
