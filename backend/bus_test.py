"""
Pruebas de la barra de senales.

Aqui se ejercitan los caminos de calidad y el ciclo de vida de las alarmas
sin levantar nada. Incluye los estados que la partida **todavia no produce
por si sola** —calidad mala, obsolescencia— porque el mecanismo tiene que
estar probado antes de que la Fase 5 empiece a generarlos de verdad. Si se
esperase a tener quien los produzca, se escribirian dos cosas a la vez y no
se sabria cual de las dos falla.

    make bus-test           # o bien:  python bus_test.py
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone

from bus import STALE_PERIODS, AlarmBook, DirectLink, TagFrame, derive
from contracts import AlarmLifecycle, Domain, LinkState, Quality
from engine.spec import AlarmSpec

PERIOD = 0.2


class Fallo(AssertionError):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise Fallo(message)


def frame(value: float | None, quality: Quality, ts: datetime) -> TagFrame:
    return TagFrame(
        tag_id="water.pressure",
        tag="PT-102",
        label="Presion de impulsion",
        unit="bar",
        kind="analog",
        value=value,
        field_quality=quality,
        source_ts=ts,
        minimum=0.0,
        maximum=8.0,
        precision=2,
    )


def test_good() -> None:
    now = datetime.now(timezone.utc)
    sample = derive(frame(3.4, Quality.good, now), now, PERIOD, LinkState.established)
    check(sample.quality is Quality.good, f"calidad {sample.quality}")
    check(sample.value == 3.4, "el valor bueno no llego intacto")
    print("  buena         valor fresco y marcado bueno en origen → good")


def test_stale_keeps_last_value() -> None:
    """Obsoleta NO borra el valor: informa de que ya no es de fiar."""
    now = datetime.now(timezone.utc)
    old = now - timedelta(seconds=STALE_PERIODS * PERIOD + 0.05)
    sample = derive(frame(3.4, Quality.good, old), now, PERIOD, LinkState.established)

    check(sample.quality is Quality.stale, f"calidad {sample.quality}")
    check(sample.value == 3.4, "obsoleta borro el ultimo valor conocido")
    print(
        f"  obsoleta      antiguedad > {STALE_PERIODS:.0f}x periodo → stale, "
        "conservando el ultimo valor"
    )


def test_just_within_period_is_good() -> None:
    """Justo dentro del margen no debe marcarse obsoleta."""
    now = datetime.now(timezone.utc)
    recent = now - timedelta(seconds=STALE_PERIODS * PERIOD - 0.05)
    sample = derive(frame(3.4, Quality.good, recent), now, PERIOD, LinkState.established)
    check(sample.quality is Quality.good, f"marco obsoleta dentro del margen: {sample.quality}")
    print("  margen        justo dentro del doble de periodo sigue siendo good")


def test_bad_never_returns_a_number() -> None:
    """Una lectura mala llega sin valor: mas vale hueco que numero creible."""
    now = datetime.now(timezone.utc)
    sample = derive(frame(999.0, Quality.bad, now), now, PERIOD, LinkState.established)
    check(sample.quality is Quality.bad, f"calidad {sample.quality}")
    check(sample.value is None, f"una lectura mala trajo el valor {sample.value}")
    print("  mala          calidad mala → valor nulo, nunca un numero verosimil")


def test_link_down_wins_over_freshness() -> None:
    """Sin enlace da igual lo fresco que fuera el dato."""
    now = datetime.now(timezone.utc)
    sample = derive(frame(3.4, Quality.good, now), now, PERIOD, LinkState.down)
    check(sample.quality is Quality.not_connected, f"calidad {sample.quality}")
    check(sample.value is None, "sin conexion trajo valor")
    print("  precedencia   enlace caido gana sobre la frescura → not_connected")


def test_direct_link_roundtrip() -> None:
    import asyncio

    link = DirectLink(expected_period=PERIOD)
    check(link.state(Domain.water) is LinkState.down, "el enlace nacio establecido")

    now = datetime.now(timezone.utc)
    asyncio.run(link.publish(Domain.water, [frame(3.4, Quality.good, now)]))

    check(link.state(Domain.water) is LinkState.established, "el enlace no se establecio")
    delivered = link.deliver(Domain.water)
    check(delivered is not None and len(delivered) == 1, "el enlace no entrego lo publicado")
    check(link.health(Domain.water).protocol == "direct", "protocolo inesperado")
    print("  enlace        directo: entrega intacto lo publicado y reporta su salud")


# --------------------------------------------------------------------------
# Ciclo de vida ISA-18.2
# --------------------------------------------------------------------------

SPEC = AlarmSpec(
    "pressure_low", "PT-102", "Presion baja", "pressure", "low",
    setpoint=1.5, deadband=0.1, on_delay=3.0,
)


def test_alarm_lifecycle() -> None:
    book = AlarmBook()
    now = datetime.now(timezone.utc)
    d = Domain.water

    entry, transition = book.observe(d, SPEC.key, True, now)
    check(entry.state is AlarmLifecycle.unack, f"estado {entry.state}")
    check(transition == "raised", f"transicion {transition}")

    check(book.acknowledge(d, SPEC.key, "Carla", now), "no dejo reconocer una alarma activa")
    check(book.entries[(d, SPEC.key)].state is AlarmLifecycle.acked, "no paso a reconocida")

    entry, transition = book.observe(d, SPEC.key, False, now)
    check(entry.state is AlarmLifecycle.norm, f"al reponerse quedo en {entry.state}")
    print("  ciclo         norm → unack → acked → norm")


def test_return_without_ack_stays_visible() -> None:
    """
    El caso que la gente olvida y el que mas importa.

    Si una alarma que vuelve a normal sin que nadie la vea desapareciera de
    la lista, nadie se enteraria de que llego a saltar.
    """
    book = AlarmBook()
    now = datetime.now(timezone.utc)
    d = Domain.water

    book.observe(d, SPEC.key, True, now)
    entry, _ = book.observe(d, SPEC.key, False, now)
    check(entry.state is AlarmLifecycle.rtn_unack, f"quedo en {entry.state}, no en rtn_unack")

    record = book.record(d, SPEC, active=False)
    check(record.state is AlarmLifecycle.rtn_unack, "el registro no refleja rtn_unack")
    check(not record.active, "figura activa tras reponerse")

    check(book.acknowledge(d, SPEC.key, "Carla", now), "no dejo reconocer una rtn_unack")
    check(book.entries[(d, SPEC.key)].state is AlarmLifecycle.norm, "no se retiro al reconocer")
    print("  sin reconocer alarma repuesta sigue en lista (rtn_unack) hasta que alguien la ve")


def test_ack_of_quiet_alarm_is_rejected() -> None:
    book = AlarmBook()
    now = datetime.now(timezone.utc)
    check(
        not book.acknowledge(Domain.water, SPEC.key, "Carla", now),
        "dejo reconocer una alarma que nunca salto",
    )
    print("  reconocer     rechaza reconocer lo que no esta pendiente")


def test_reraise_after_ack() -> None:
    """Una alarma reconocida que vuelve a saltar exige verse otra vez."""
    book = AlarmBook()
    now = datetime.now(timezone.utc)
    d = Domain.water

    book.observe(d, SPEC.key, True, now)
    book.acknowledge(d, SPEC.key, "Carla", now)
    book.observe(d, SPEC.key, False, now)

    entry, transition = book.observe(d, SPEC.key, True, now)
    check(entry.state is AlarmLifecycle.unack, f"al repetirse quedo en {entry.state}")
    check(transition == "raised", "no se anoto la segunda subida")
    check(entry.acked_by is None, "conservo el reconocimiento anterior")
    print("  repeticion    al volver a saltar vuelve a unack y olvida el reconocimiento previo")


TESTS = [
    test_good,
    test_stale_keeps_last_value,
    test_just_within_period_is_good,
    test_bad_never_returns_a_number,
    test_link_down_wins_over_freshness,
    test_direct_link_roundtrip,
    test_alarm_lifecycle,
    test_return_without_ack_stays_visible,
    test_ack_of_quiet_alarm_is_rejected,
    test_reraise_after_ack,
]


def main_() -> int:
    for test in TESTS:
        try:
            test()
        except Fallo as exc:
            print(f"  FALLO en {test.__name__}: {exc}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main_())
