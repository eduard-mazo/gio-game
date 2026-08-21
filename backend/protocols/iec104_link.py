"""
IEC 60870-5-104, emulado.

No hay pila mantenida en Python puro, y una envoltura sobre la de C
escondera justo lo que aqui interesa ensenar: la construccion de las ASDU,
el direccionamiento por IOA y la ventana de envio. Asi que se reproduce la
semantica en proceso, con las tramas a la vista en el monitor.

Lo que se modela
----------------
  - **Tipo de ASDU**: M_ME_NC_1 (medida, flotante corto) y M_SP_NA_1
    (punto simple). Poner el tipo que no toca decodifica mal.
  - **IOA**: direccion del objeto de informacion. Una IOA equivocada aterriza
    en el punto de al lado sin que nadie proteste.
  - **CA**: direccion comun de ASDU. Si no coincide con la del centro de
    control, no se acepta nada.
  - **COT**: causa de transmision (3 espontanea, 20 interrogacion general).
  - **Ventana k**: cuantas ASDU pueden ir sin confirmar. Con k pequena el
    enlace se atasca esperando acuses, que es un fallo real y desconcertante.

Lo que NO se modela: la capa APCI completa, los temporizadores t1/t2/t3 y la
secuencia de arranque. Estan fuera del alcance y se dice aqui para que nadie
crea que esto interopera con un equipo de verdad.
"""

from __future__ import annotations

from bus import TagFrame
from contracts import ConfigField, Domain, ExpectedPoint

from .base import BaseLink, field_spec

# Tipos de ASDU que entiende esta implementacion.
M_ME_NC_1 = "13"  # valor medido, flotante corto
M_SP_NA_1 = "1"   # informacion de punto simple

ASDU_NAMES = {M_ME_NC_1: "M_ME_NC_1 (medida float)", M_SP_NA_1: "M_SP_NA_1 (punto simple)"}

BASE_IOA = 1001
DEFAULT_CA = "1"

# Los mandos van en su propio rango de IOA, separado de las medidas.
CMD_IOA_OFFSET = 4000
C_SC_NA_1 = "45"  # orden simple
C_SE_NC_1 = "50"  # consigna, flotante corto
CMD_NAMES = {C_SC_NA_1: "C_SC_NA_1 (orden simple)", C_SE_NC_1: "C_SE_NC_1 (consigna float)"}


class Iec104Link(BaseLink):
    key = "iec104"
    name = "IEC 60870-5-104"
    transport = "emulated"
    summary = "ASDU con IOA y causa de transmision. Ventana k de envio."

    # --- Mandos: ACT / ACTCON / ACTTERM -----------------------------------

    def command_address(self, domain: Domain, tag: str) -> str:
        """
        Los mandos usan un rango de IOA propio.

        Es la convencion habitual: separar la IOA de mando de la de
        monitorizacion evita que una orden aterrice sobre una medida.
        """
        entry = self.domain(domain)
        try:
            ioa = int(entry.binding(tag, "ioa", "0"))
        except ValueError:
            ioa = 0
        return str(ioa + CMD_IOA_OFFSET)

    async def command(self, domain: Domain, tag: str, value: float) -> tuple[str, str]:
        blocked = self.command_blocked(domain)
        if blocked is not None:
            self.log("publish", f"C_SC {tag} abortado", blocked, ok=False)
            return "rejected", blocked

        entry = self.domain(domain)
        try:
            ca = int(entry.setting("ca", DEFAULT_CA))
        except ValueError:
            return "rejected", "Direccion comun invalida"

        if ca != int(DEFAULT_CA):
            detail = f"CA {ca} no reconocida: la estacion responde a CA {DEFAULT_CA}"
            self.log("publish", "ACT descartada", detail, ok=False)
            return "rejected", detail

        ioa = self.command_address(domain, tag)
        # Tipo de mando segun el dato: orden simple para lo binario, consigna
        # de coma flotante para lo analogico. Mandar uno por el otro es el
        # error que la estacion rechaza con ACTCON negativo.
        binary = value in (0.0, 1.0)
        asdu = C_SC_NA_1 if binary else C_SE_NC_1
        name = CMD_NAMES[asdu]

        # ACT → ACTCON → ACTTERM: la estacion confirma primero que acepta la
        # orden y despues que la ha terminado. Sin ACTTERM el centro sabe
        # que la mando pero no que se completara.
        self.log("publish", f"ACT {name} CA={ca} IOA {ioa}", f"valor {value:g} · COT=6")
        self.log("receive", f"ACTCON {name} IOA {ioa}", "COT=7 · aceptada, sin negacion")
        self.log("receive", f"ACTTERM {name} IOA {ioa}", "COT=10 · ejecucion terminada")

        return "delivered", f"{name} IOA {ioa}: ACTCON y ACTTERM recibidos"

    def settings_schema(self, domain: Domain) -> list[ConfigField]:
        entry = self.domain(domain)
        return [
            field_spec(
                "ca", "Direccion comun (CA)", entry.setting("ca", DEFAULT_CA), "number",
                hint="Identifica la estacion. Si no coincide con la del centro, no se acepta nada.",
            ),
            field_spec(
                "k", "Ventana k", entry.setting("k", "12"), "number",
                hint="ASDU sin confirmar admitidas. Con k pequena el enlace se atasca.",
            ),
            field_spec(
                "cot", "Causa de transmision", entry.setting("cot", "3"), "select",
                ["1", "3", "20"],
                hint="1 periodica · 3 espontanea · 20 respuesta a interrogacion general.",
            ),
        ]

    def binding_schema(self, domain: Domain, tag: str, index: int) -> list[ConfigField]:
        entry = self.domain(domain)
        return [
            field_spec(
                "ioa", "IOA", entry.binding(tag, "ioa", str(BASE_IOA + index)), "number",
                hint="Direccion del objeto. Equivocada, el valor aterriza en otro punto.",
            ),
            field_spec(
                "asdu", "Tipo ASDU", entry.binding(tag, "asdu", M_ME_NC_1), "select",
                [M_ME_NC_1, M_SP_NA_1],
                hint="13 para medidas, 1 para senales digitales.",
            ),
        ]

    def expected_points(
        self, domain: Domain, variables: list[tuple[str, str]]
    ) -> list[ExpectedPoint]:
        return [
            ExpectedPoint(
                tag=tag,
                label=label,
                address=f"CA {DEFAULT_CA} · IOA {BASE_IOA + i} · {ASDU_NAMES[M_ME_NC_1]}",
            )
            for i, (tag, label) in enumerate(variables)
        ]

    async def publish(self, domain: Domain, frames: list[TagFrame]) -> None:
        if self.suspended:
            return
        entry = self.domain(domain)

        try:
            ca = int(entry.setting("ca", DEFAULT_CA))
            k = max(1, int(entry.setting("k", "12")))
        except ValueError:
            return
        cot = entry.setting("cot", "3")

        # El centro de control acepta una CA concreta. Otra, la descarta.
        if ca != int(DEFAULT_CA):
            entry.published += len(frames)
            if entry.published % 45 == 0:
                self.log(
                    "publish",
                    f"ASDU CA={ca} descartada",
                    f"el centro de control espera CA={DEFAULT_CA}",
                    ok=False,
                )
            return

        # Ventana k: solo caben k ASDU por ciclo sin confirmar. Lo que pasa
        # de ahi se queda esperando, y el centro ve datos a medias.
        admitted = frames[:k]
        stalled = len(frames) - len(admitted)

        # El centro indexa por IOA, no por etiqueta: dos senales con la misma
        # IOA se pisan, y una IOA ajena aterriza donde no debe.
        by_ioa: dict[int, TagFrame] = {}
        for frame in admitted:
            try:
                ioa = int(entry.binding(frame.tag, "ioa", "0"))
            except ValueError:
                continue
            asdu = entry.binding(frame.tag, "asdu", M_ME_NC_1)

            decoded = _decode(frame, asdu)
            if decoded is None:
                self.fail(f"IOA {ioa}: tipo ASDU {asdu} incompatible con {frame.tag}")
                continue

            by_ioa[ioa] = decoded
            entry.note_sent(frame.tag)

        # Lo que llega al centro se ordena por su lista de IOA. Si el mapa no
        # coincide, el valor de una senal aparece bajo el nombre de otra.
        expected_order = sorted(by_ioa)
        entry.inbox = {}
        for position, ioa in enumerate(expected_order):
            slot = BASE_IOA + position
            frame = by_ioa[ioa]
            entry.inbox[f"ioa-{slot}"] = frame
            entry.received += 1

        if entry.published % 45 == 0 and by_ioa:
            first = min(by_ioa)
            self.log(
                "publish",
                f"ASDU {ASDU_NAMES.get(M_ME_NC_1, '?')} CA={ca} IOA {first}…",
                f"COT={cot} · {len(by_ioa)} objetos"
                + (f" · {stalled} en espera por ventana k={k}" if stalled else ""),
                ok=not stalled,
            )


def _decode(frame: TagFrame, asdu: str) -> TagFrame | None:
    """
    Aplica el tipo de ASDU declarado.

    Mandar una medida como punto simple la aplasta a 0/1: el dato se pierde
    sin que salte ningun error, porque el tipo es sintacticamente valido.
    """
    if asdu == M_ME_NC_1:
        return frame
    if asdu == M_SP_NA_1:
        from dataclasses import replace

        return replace(frame, value=1.0 if (frame.value or 0) >= 0.5 else 0.0, kind="digital")
    return None
