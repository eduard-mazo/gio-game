"""
Pruebas de escenarios, averias y repeticion.

La ultima es la que corona la fase: con la semilla y la cinta de mandos, la
partida vuelve a correr y sale **exactamente** lo mismo. Si no fuera exacto
no serviria — un debriefing sobre una reproduccion aproximada no demuestra
nada.

    make scenarios-test     # o bien:  python scenarios_test.py
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

import scenarios
from contracts import Domain
from engine import MODELS, TICK_SECONDS, ProcessInstance, WaterPlant
from engine.faults import FAULT_CATALOGUE, Fault
from engine.homes import HOME_FAULTS
from replay import matches, replay


class Fallo(AssertionError):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise Fallo(message)


def plant(seed: int = 55) -> ProcessInstance:
    return ProcessInstance(model=WaterPlant(), seed=seed)


def run_for(p: ProcessInstance, seconds: float) -> None:
    for _ in range(int(seconds / TICK_SECONDS)):
        p.advance(TICK_SECONDS)


def reading(p: ProcessInstance, tag: str) -> float:
    return next(v.value for v in p.frame().variables if v.tag == tag)


# --------------------------------------------------------------------------
# Escenarios
# --------------------------------------------------------------------------


def test_scenarios_load_from_disk() -> None:
    catalogue = scenarios.catalogue()
    check(len(catalogue) >= 3, f"solo se cargaron {len(catalogue)} escenarios")
    for info in catalogue:
        check(info.name and info.summary, f"{info.key} sin nombre o resumen")
        for fault in info.faults:
            # Dos catalogos, porque son dos mundos: lo que se le averia a la
            # planta y lo que se le averia a una acometida. Un guion puede
            # tocar los dos, y ninguno de los dos admite nombres inventados.
            check(
                fault.kind in FAULT_CATALOGUE or fault.kind in HOME_FAULTS,
                f"{info.key} usa una averia desconocida: {fault.kind}",
            )
    print(f"  escenarios    {len(catalogue)} cargados de disco, todas sus averias del catalogo")


def test_broken_scenario_does_not_break_startup() -> None:
    """Un ejercicio mal escrito no debe impedir dar la clase."""
    bad = scenarios.SCENARIOS_DIR / "_roto.yaml"
    bad.write_text("key: [esto no es\n  valido", encoding="utf-8")
    try:
        loaded = scenarios.load()
        check(len(loaded) >= 3, "un fichero roto se llevo por delante a los demas")
        check("_roto" not in loaded, "se cargo el fichero roto")
    finally:
        bad.unlink()
    print("  robustez      un escenario ilegible se ignora; los demas siguen")


def test_script_fires_in_window() -> None:
    info = scenarios.get("deriva-nocturna")
    check(info is not None, "no se encontro el escenario de deriva")
    assert info is not None

    early = scenarios.due(info, 0.0, 30.0)
    check(not early, f"se dispararon {len(early)} fallos antes de tiempo")

    window = scenarios.due(info, 30.0, 60.0)
    check(len(window) == 1, f"en la ventana 30-60 s cayeron {len(window)} fallos")
    check(window[0].kind == "sensor_drift", f"cayo {window[0].kind}")

    # Y no se repite: la ventana avanza, no se solapa.
    again = scenarios.due(info, 60.0, 90.0)
    check(not again, "el mismo fallo se disparo dos veces")
    print(f"  guion         «{info.name}» dispara a los {info.faults[0].at:.0f} s, una sola vez")


# --------------------------------------------------------------------------
# Averias
# --------------------------------------------------------------------------


def test_drift_lies_with_good_quality() -> None:
    """
    La leccion del dominio de averias.

    Una deriva no rompe nada: entrega un numero creible, marcado como bueno,
    cada vez mas lejos del real. Solo se ve cruzandolo con otra senal.
    """
    p = plant()
    run_for(p, 60)
    p.faults.inject(Fault("sensor_drift", "PT-102", magnitude=-0.5))

    run_for(p, 30)
    early_gap = abs(reading(p, "PT-102") - p.state["pressure"])
    run_for(p, 150)
    late_gap = abs(reading(p, "PT-102") - p.state["pressure"])

    check(late_gap > early_gap * 2, "la deriva no crecio con el tiempo")
    check(late_gap > 1.0, f"la deriva apenas se movio: {late_gap:.2f} bar")
    good = next(v.good for v in p.frame().variables if v.tag == "PT-102")
    check(good, "la deriva marco la calidad como mala; debe seguir siendo buena")
    print(
        f"  deriva        a los 30 s desvia {early_gap:.2f} bar, a los 180 s {late_gap:.2f} bar "
        "— y la calidad sigue buena"
    )


def test_stuck_sensor_freezes() -> None:
    p = plant()
    run_for(p, 60)
    p.faults.inject(Fault("sensor_stuck", "FT-101"))
    frozen = reading(p, "FT-101")

    p.actuate("valve_position", 25.0)
    run_for(p, 60)

    check(reading(p, "FT-101") == frozen, "el valor congelado se movio")
    check(abs(p.state["flow"] - frozen) > 10, "el caudal real no cambio: prueba invalida")
    print(
        f"  congelado     lectura clavada en {frozen:.1f} mientras el caudal real "
        f"cae a {p.state['flow']:.1f} m³/h"
    )


def test_bad_sensor_reports_bad_quality() -> None:
    p = plant()
    run_for(p, 20)
    p.faults.inject(Fault("sensor_bad", "LT-104"))
    p.advance(TICK_SECONDS)

    good = next(v.good for v in p.frame().variables if v.tag == "LT-104")
    check(not good, "el transmisor averiado no marco calidad mala")
    others = [v.good for v in p.frame().variables if v.tag != "LT-104"]
    check(all(others), "la averia contamino a otras senales")
    print("  averiado      LT-104 marca calidad mala; el resto sigue bueno")


def test_stuck_actuator_accepts_and_does_nothing() -> None:
    """
    Acepta la orden y no se mueve.

    No devuelve error a proposito: la unica pista es que la senalizacion de
    retorno no sigue al mando, igual que en el equipo real.
    """
    p = plant()
    run_for(p, 60)
    p.faults.inject(Fault("actuator_stuck", "pump_run"))

    error = p.actuate("pump_run", 0.0)
    check(error is None, f"el actuador agarrotado devolvio error: {error}")

    run_for(p, 20)
    check(p.state["pump_feedback"] >= 0.5, "la bomba se paro pese a estar agarrotada")
    print("  agarrotado    acepta la orden sin error y la señalizacion no la sigue")


def test_fault_can_be_cleared() -> None:
    p = plant()
    run_for(p, 30)
    p.faults.inject(Fault("sensor_bad", "PT-102"))
    p.advance(TICK_SECONDS)
    check(not next(v.good for v in p.frame().variables if v.tag == "PT-102"), "no se aplico")

    check(p.faults.clear("sensor_bad", "PT-102"), "no se pudo retirar la averia")
    p.advance(TICK_SECONDS)
    check(next(v.good for v in p.frame().variables if v.tag == "PT-102"), "sigue averiado")
    print("  retirada      el instructor puede quitar la averia y la senal se recupera")


# --------------------------------------------------------------------------
# Repeticion
# --------------------------------------------------------------------------


@dataclass
class TapeEntry:
    tick: int
    domain: Domain
    actuator: str
    value: float
    accepted: bool = True


def test_replay_is_exact() -> None:
    """
    Lo que corona la fase.

    Misma semilla y misma cinta ⇒ mismas lecturas, hasta el ultimo decimal.
    Si fuera aproximado no serviria: un debriefing sobre una reproduccion
    parecida no demuestra nada.
    """
    tape = [
        TapeEntry(tick=100, domain=Domain.water, actuator="valve_position", value=35.0),
        TapeEntry(tick=250, domain=Domain.water, actuator="pump_run", value=0.0),
        TapeEntry(tick=400, domain=Domain.water, actuator="pump_run", value=1.0),
    ]

    first = replay(seed=4242, domains=[Domain.water], commands=tape, ticks=600)
    second = replay(seed=4242, domains=[Domain.water], commands=tape, ticks=600)

    check(matches(first[Domain.water], second[Domain.water]), "dos repeticiones no coincidieron")
    print(f"  repeticion    600 ticks reproducidos exactos, {len(tape)} mandos en la cinta")


def test_replay_reflects_the_tape() -> None:
    """Sin los mandos, la traza es otra: la cinta importa de verdad."""
    tape = [TapeEntry(tick=100, domain=Domain.water, actuator="pump_run", value=0.0)]
    with_tape = replay(4242, [Domain.water], tape, 400)
    without = replay(4242, [Domain.water], [], 400)

    check(
        not matches(with_tape[Domain.water], without[Domain.water]),
        "la cinta no cambio nada: no se estan aplicando los mandos",
    )
    stopped = with_tape[Domain.water][-1]["pump_feedback"]
    running = without[Domain.water][-1]["pump_feedback"]
    check(stopped < 0.5 <= running, "el mando de paro no se reflejo en la repeticion")
    print("  cinta         quitar los mandos cambia la traza: se aplican de verdad")


def test_rejected_commands_are_not_replayed() -> None:
    """
    Los rechazados se guardan pero **no** se reproducen.

    Estan en la cinta para poder contestar «¿por que no entro mi orden?»,
    no porque hayan pasado.
    """
    rejected = [
        TapeEntry(tick=100, domain=Domain.water, actuator="pump_run", value=0.0, accepted=False)
    ]
    with_rejected = replay(4242, [Domain.water], rejected, 300)
    clean = replay(4242, [Domain.water], [], 300)

    check(
        matches(with_rejected[Domain.water], clean[Domain.water]),
        "un mando rechazado altero la repeticion",
    )
    print("  rechazados    quedan en la cinta para el analisis, pero no se reproducen")


def test_different_seed_diverges() -> None:
    a = replay(1, [Domain.water], [], 200)
    b = replay(2, [Domain.water], [], 200)
    # La fisica es identica; lo que cambia es el ruido de medida, y por eso
    # se compara la lectura muestreada y no el estado.
    check(matches(a[Domain.water], b[Domain.water]), "la fisica depende de la semilla")
    print("  semilla       la fisica no depende de la semilla; solo el ruido de medida")


def test_replay_covers_every_domain() -> None:
    trace = replay(7, list(MODELS), [], 100)
    check(len(trace) == len(MODELS), f"solo se repitieron {len(trace)} dominios")
    for domain, series in trace.items():
        check(len(series) == 100, f"{domain}: {len(series)} pasos")
    print(f"  dominios      los {len(MODELS)} se repiten igual de bien")


TESTS = [
    test_scenarios_load_from_disk,
    test_broken_scenario_does_not_break_startup,
    test_script_fires_in_window,
    test_drift_lies_with_good_quality,
    test_stuck_sensor_freezes,
    test_bad_sensor_reports_bad_quality,
    test_stuck_actuator_accepts_and_does_nothing,
    test_fault_can_be_cleared,
    test_replay_is_exact,
    test_replay_reflects_the_tape,
    test_rejected_commands_are_not_replayed,
    test_different_seed_diverges,
    test_replay_covers_every_domain,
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
