"""
Pruebas de los cuatro protocolos.

Lo que se comprueba no es que funcionen bien configurados, sino que **fallan
como falla una planta**: cada protocolo tiene su modo de fallo caracteristico
y ninguno de ellos avisa.

    make protocols-test     # o bien:  python protocols_test.py
"""

from __future__ import annotations

import asyncio
import sys
from dataclasses import replace
from datetime import datetime, timezone

from contracts import Domain, LinkState, Quality
from bus import TagFrame
from protocols import catalogue, create
from protocols.modbus_link import _decode, _encode
from protocols.mqtt_link import expected_base

PERIOD = 0.2
CODE = "t" + datetime.now().strftime("%H%M%S")


class Fallo(AssertionError):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise Fallo(message)


def tag(name: str, value: float) -> TagFrame:
    return TagFrame(
        tag_id=f"water.{name.lower()}", tag=name, label=f"Senal {name}", unit="bar",
        kind="analog", value=value, field_quality=Quality.good,
        source_ts=datetime.now(timezone.utc), minimum=0.0, maximum=130.0, precision=2,
    )


SIGNALS = [tag("PT-102", 3.4), tag("FT-101", 85.3), tag("LT-104", 60.0)]
VARIABLES = [(s.tag, s.label) for s in SIGNALS]


async def prepare(key: str, code: str, slot: int = 0):
    link = create(key, code, PERIOD, slot)
    link.expected_points(Domain.water, VARIABLES)
    link.defaults(Domain.water, VARIABLES)
    await link.start()
    await asyncio.sleep(1.0)
    return link


async def pump(link, seconds: float = 1.5) -> None:
    deadline = asyncio.get_event_loop().time() + seconds
    while asyncio.get_event_loop().time() < deadline:
        await link.publish(Domain.water, SIGNALS)
        await asyncio.sleep(0.1)
    await asyncio.sleep(0.6)


# --------------------------------------------------------------------------
# Catalogo
# --------------------------------------------------------------------------


async def test_catalogue() -> None:
    protocols = catalogue()
    keys = {p.key for p in protocols}
    check(keys == {"mqtt", "modbus", "dnp3", "iec104"}, f"catalogo inesperado: {keys}")
    real = {p.key for p in protocols if p.transport == "real"}
    check(real == {"mqtt", "modbus"}, f"marcados como reales: {real}")
    print(f"  catalogo      4 protocolos · reales {sorted(real)} · el resto emulados")


# --------------------------------------------------------------------------
# MQTT
# --------------------------------------------------------------------------


async def test_mqtt_wrong_topic_is_silent() -> None:
    link = await prepare("mqtt", CODE + "m")
    link.apply(Domain.water, {"base_topic": "plant/water"}, {})
    await pump(link)

    entry = link.domain(Domain.water)
    check(link.deliver(Domain.water) is None, "llegaron datos con el tema equivocado")
    check(entry.published > 0, "no se publico nada")
    check(link.errors == 0, f"el tema equivocado genero {link.errors} errores")
    print(
        f"  mqtt tema     {entry.published} publicadas, {entry.received} recibidas, "
        f"{link.errors} errores — silencio"
    )
    await link.stop()


async def test_mqtt_correct_topic_delivers() -> None:
    link = await prepare("mqtt", CODE + "n")
    link.apply(Domain.water, {"base_topic": expected_base(link.session_code, Domain.water)}, {})
    await pump(link)

    delivered = link.deliver(Domain.water) or []
    check(len(delivered) == len(SIGNALS), f"llegaron {len(delivered)} de {len(SIGNALS)}")
    print(f"  mqtt correcto {len(delivered)} senales cruzan Mosquitto intactas")
    await link.stop()


# --------------------------------------------------------------------------
# Modbus TCP
# --------------------------------------------------------------------------


async def test_modbus_word_order_lies() -> None:
    """
    El orden de palabras cambiado no da un numero absurdo: da 0,0.

    Y eso es peor. 1,7·10³⁸ canta; 0,0 bar parece la lectura de una planta
    parada, y alguien se la creera.
    """
    for value in (42.0, 3.4, 85.3):
        words = _encode(value, "big")
        good = _decode(words, "big")
        bad = _decode(words, "little")
        check(good == round(value, 3), f"orden correcto altero {value} → {good}")
        check(bad != good, f"el orden cambiado devolvio lo mismo para {value}")
        check(abs(bad) < 1.0, f"se esperaba un valor pequeno y creible, salio {bad}")
    print("  modbus orden  42.0 con el orden cambiado se lee 0.0 — creible y falso")


async def test_modbus_delivers() -> None:
    link = await prepare("modbus", CODE + "b", slot=1)
    # Direcciones correctas: base 0, dos registros por senal. El defecto que
    # ofrece la consola es 40001, que es el de la documentacion y NO el del
    # protocolo — la trampa esta en el defecto.
    link.apply(
        Domain.water,
        {"unit_id": "1", "word_order": "big", "poll_ms": "200"},
        {"PT-102": {"register": "0"}, "FT-101": {"register": "2"}, "LT-104": {"register": "4"}},
    )
    await pump(link, seconds=2.5)

    delivered = link.deliver(Domain.water) or []
    check(len(delivered) > 0, "el mapa correcto no entrego nada")
    pressure = next((f for f in delivered if f.tag == "PT-102"), None)
    check(pressure is not None, "PT-102 no llego")
    assert pressure is not None
    check(abs(pressure.value - 3.4) < 0.01, f"PT-102 llego como {pressure.value}")
    print(
        f"  modbus mapa   {len(delivered)} registros leidos por pymodbus real "
        f"(PT-102={pressure.value})"
    )
    await link.stop()


async def test_modbus_doc_offset_is_out_of_range() -> None:
    """Escribir «40001» tal cual: fuera del mapa, y se cuenta como error."""
    link = await prepare("modbus", CODE + "c", slot=2)
    link.apply(
        Domain.water,
        {"unit_id": "1", "word_order": "big"},
        {"PT-102": {"register": "40001"}},
    )
    await pump(link, seconds=1.2)

    check(link.errors > 0, "escribir en 40001 no dio ningun error")
    check(
        "Illegal Data Address" in (link.last_error or ""),
        f"mensaje inesperado: {link.last_error}",
    )
    print(f"  modbus 40001  «{link.last_error}»")
    await link.stop()


# --------------------------------------------------------------------------
# DNP3
# --------------------------------------------------------------------------


async def test_dnp3_class_zero_waits_for_integrity() -> None:
    """
    Clase 0: llega, pero solo cuando el maestro pregunta.

    Es el «no llega nada» de manual. Con la interrogacion cada 30 s por
    defecto, quien no lo sepa cree que el enlace esta roto.
    """
    link = await prepare("dnp3", CODE + "d")
    link.apply(Domain.water, {"integrity_s": "30", "unsolicited": "on"},
               {s.tag: {"class": "0"} for s in SIGNALS})
    await pump(link, seconds=1.0)

    check(link.deliver(Domain.water) is None, "la clase 0 llego sin interrogacion")
    print("  dnp3 clase 0  nada llega hasta la interrogacion de integridad (30 s)")

    # Con la interrogacion cada segundo, aparece.
    link.apply(Domain.water, {"integrity_s": "1"}, {})
    await pump(link, seconds=2.0)
    check(link.deliver(Domain.water) is not None, "ni con interrogacion rapida llego la clase 0")
    print("  dnp3 integr.  bajando la interrogacion a 1 s, los estaticos aparecen")
    await link.stop()


async def test_dnp3_event_buffer_overflows() -> None:
    """Todo en clase 1 con buffer pequeno: desborda y enciende el bit IIN."""
    link = await prepare("dnp3", CODE + "e")
    link.apply(
        Domain.water,
        {"unsolicited": "off", "buffer": "5", "integrity_s": "999"},
        {s.tag: {"class": "1"} for s in SIGNALS},
    )
    await pump(link, seconds=2.0)

    check(link.errors > 0, "el buffer no desbordo")
    check("IIN" in (link.last_error or ""), f"mensaje inesperado: {link.last_error}")
    print(f"  dnp3 buffer   «{link.last_error}»")
    await link.stop()


# --------------------------------------------------------------------------
# IEC 60870-5-104
# --------------------------------------------------------------------------


async def test_iec104_common_address_must_match() -> None:
    link = await prepare("iec104", CODE + "f")
    link.apply(Domain.water, {"ca": "7"}, {})
    await pump(link, seconds=1.0)

    check(link.deliver(Domain.water) is None, "se acepto una CA que no coincide")
    check(link.errors == 0, "una CA equivocada genero errores; debe descartarse en silencio")
    print("  104 CA        con la direccion comun equivocada no se acepta nada, sin aviso")

    link.apply(Domain.water, {"ca": "1"}, {})
    await pump(link, seconds=1.0)
    check(link.deliver(Domain.water) is not None, "con la CA correcta tampoco llego nada")
    print("  104 correcto  con CA=1 las ASDU se aceptan")
    await link.stop()


async def test_iec104_wrong_asdu_type_flattens_value() -> None:
    """
    Mandar una medida como punto simple la aplasta a 0/1.

    El tipo es sintacticamente valido, asi que no salta nada: el dato se
    pierde en silencio, convertido en un booleano.
    """
    link = await prepare("iec104", CODE + "g")
    link.apply(Domain.water, {"ca": "1"}, {"PT-102": {"asdu": "1"}})
    await pump(link, seconds=1.0)

    delivered = link.deliver(Domain.water) or []
    flattened = [f for f in delivered if f.kind == "digital"]
    check(flattened, "la medida enviada como punto simple no se aplasto")
    check(flattened[0].value in (0.0, 1.0), f"valor aplastado inesperado: {flattened[0].value}")
    check(link.errors == 0, "el tipo equivocado genero errores; debe ser silencioso")
    print(
        f"  104 tipo      medida como M_SP_NA_1 → {flattened[0].value} "
        "(0/1), sin error de por medio"
    )
    await link.stop()


async def test_iec104_k_window_stalls() -> None:
    """Con la ventana k pequena solo pasan k objetos; el resto espera."""
    link = await prepare("iec104", CODE + "h")
    link.apply(Domain.water, {"ca": "1", "k": "1"}, {})
    await pump(link, seconds=1.0)

    delivered = link.deliver(Domain.water) or []
    check(len(delivered) == 1, f"con k=1 pasaron {len(delivered)} objetos")
    print(f"  104 ventana   k=1: solo {len(delivered)} de {len(SIGNALS)} objetos cruzan")
    await link.stop()


# --------------------------------------------------------------------------
# Mandos: el mismo enlace, en sentido contrario
# --------------------------------------------------------------------------


async def _armed(key: str, code: str, slot: int = 0):
    """Deja un enlace entregando datos, que es requisito para mandar."""
    link = await prepare(key, code, slot)
    if key == "mqtt":
        link.apply(Domain.water, {"base_topic": expected_base(link.session_code, Domain.water)}, {})
    elif key == "modbus":
        link.apply(
            Domain.water,
            {"unit_id": "1", "word_order": "big", "poll_ms": "200"},
            {"PT-102": {"register": "0"}, "FT-101": {"register": "2"}, "LT-104": {"register": "4"}},
        )
    elif key == "iec104":
        link.apply(Domain.water, {"ca": "1"}, {})
    else:
        link.apply(Domain.water, {"integrity_s": "1", "unsolicited": "on"},
                   {s.tag: {"class": "2"} for s in SIGNALS})
    await pump(link, seconds=2.5)
    return link


async def test_commands_need_a_data_path() -> None:
    """
    Sin camino de datos no hay camino de vuelta.

    Y —a diferencia de las lecturas— se dice. Un mando que se pierde en
    silencio deja al centro creyendo que el equipo esta donde no esta.
    """
    for key in ("mqtt", "modbus", "dnp3", "iec104"):
        link = await prepare(key, CODE + "x" + key[0], slot=8)
        outcome, detail = await link.command(Domain.water, "PT-102", 1.0)
        check(outcome == "rejected", f"{key}: sin datos el mando salio {outcome}")
        check(detail, f"{key}: rechazo sin motivo")
        await link.stop()
    print("  mando sin via los cuatro protocolos RECHAZAN y dan motivo, no callan")


async def test_command_mechanics_per_protocol() -> None:
    """Cada protocolo cursa el mando con su propia mecanica, y se ve."""
    expectations = {
        "mqtt": ("QoS 2", "cmd/"),
        "modbus": ("Registro", "128"),
        "dnp3": ("SELECT", "OPERATE"),
        "iec104": ("ACTCON", "ACTTERM"),
    }
    for key, (must_a, must_b) in expectations.items():
        link = await _armed(key, CODE + "y" + key[0], slot=9 if key == "modbus" else 0)
        outcome, detail = await link.command(Domain.water, "PT-102", 1.0)
        check(outcome == "delivered", f"{key}: el mando salio {outcome}: {detail}")

        trail = detail + " " + " ".join(f.summary + " " + f.detail for f in link.frames)
        check(must_a in trail, f"{key}: no aparece «{must_a}» en el rastro")
        check(must_b in trail, f"{key}: no aparece «{must_b}» en el rastro")
        print(f"  mando {key:7} {detail[:64]}")
        await link.stop()


async def test_iec104_command_address_is_separate() -> None:
    """
    Los mandos de 104 van en su propio rango de IOA.

    Separar la IOA de mando de la de medida evita que una orden aterrice
    sobre una lectura, que es de los errores mas caros del protocolo.
    """
    link = await _armed("iec104", CODE + "z")
    monitor_ioa = link.domain(Domain.water).binding("PT-102", "ioa", "?")
    command_ioa = link.command_address(Domain.water, "PT-102")
    check(command_ioa != monitor_ioa, "la IOA de mando coincide con la de medida")
    check(int(command_ioa) > int(monitor_ioa), "el rango de mando no esta por encima")
    print(f"  104 rangos    medida IOA {monitor_ioa} · mando IOA {command_ioa}")
    await link.stop()


async def test_modbus_command_area_is_separate() -> None:
    """Los mandos de Modbus van a un area propia, no sobre las lecturas."""
    link = await _armed("modbus", CODE + "w", slot=10)
    read_register = link.domain(Domain.water).binding("PT-102", "register", "?")
    write_register = link.command_address(Domain.water, "PT-102")
    check(write_register != read_register, "el registro de mando pisa el de lectura")
    print(f"  modbus areas  lectura HR {read_register} · mando HR {write_register}")
    await link.stop()


TESTS = [
    test_catalogue,
    test_mqtt_wrong_topic_is_silent,
    test_mqtt_correct_topic_delivers,
    test_modbus_word_order_lies,
    test_modbus_delivers,
    test_modbus_doc_offset_is_out_of_range,
    test_dnp3_class_zero_waits_for_integrity,
    test_dnp3_event_buffer_overflows,
    test_iec104_common_address_must_match,
    test_iec104_wrong_asdu_type_flattens_value,
    test_iec104_k_window_stalls,
    test_commands_need_a_data_path,
    test_command_mechanics_per_protocol,
    test_iec104_command_address_is_separate,
    test_modbus_command_area_is_separate,
]


async def run() -> int:
    for test in TESTS:
        try:
            await test()
        except Fallo as exc:
            print(f"  FALLO en {test.__name__}: {exc}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
