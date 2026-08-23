"""
El barrio y la red de medida, sin servidor y sin partida.

Se prueban cinco cosas, y las cinco son la misma:

  1. lo real y lo medido son dos numeros, y cada averia los separa de una
     forma distinta;
  2. el consumo entra de verdad en la fisica de los tres dominios;
  3. el expediente de alta va en un solo sentido y cada paso es de alguien;
  4. rechazar un alta no ahorra un metro cubico: lo convierte en perdida;
  5. cada acometida cae en un sitio, siempre el mismo, y los tres tramos
     del balance de ese sitio cierran contra lo que se entrego alli;
  6. el barrio crece solo, a la misma hora en cada repeticion, y lo que
     llega entra anunciado — no dado de alta.

    make ami-test        # o bien:  python ami_test.py
"""

from __future__ import annotations

import sys

import geo
from ami import GROWTH_PERIOD, MAX_HOMES, AmiRegistry
from contracts import Domain, MeterState
from engine.energy import Substation
from engine.gas import GasStation
from engine.homes import DAY_SECONDS, Home, Neighbourhood
from engine.water import WaterPlant


class Fallo(AssertionError):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise Fallo(message)


def barrio(*, seed: int = 11) -> Neighbourhood:
    return Neighbourhood(seed=seed)


def casa(n: Neighbourhood, niu: str, premises: str = "vivienda", bot: bool = False) -> Home:
    return n.add(Home(niu=niu, name=f"Casa {niu}", premises=premises, is_bot=bot, seed=n.seed))


def settle(n: Neighbourhood, seconds: float) -> None:
    for _ in range(int(seconds / 0.2)):
        n.step(0.2)


# --------------------------------------------------------------------------


def test_lo_real_y_lo_medido_se_separan_de_tres_maneras() -> None:
    """
    Cada averia deja su propia huella. Esa es toda la investigacion.

    Una fuga la cuenta el medidor: esta despues de el. Un medidor frenado
    cuenta de menos. Una conexion directa no cuenta nada de lo que roba.
    Confundirlas manda al inspector al sitio equivocado.
    """
    n = barrio()
    sana = casa(n, "1000")
    con_fuga = casa(n, "2000")
    frenada = casa(n, "3000")
    directa = casa(n, "4000")

    for h in (sana, con_fuga, frenada, directa):
        h.switch("ducha", True)

    con_fuga.faults["fuga"] = 0.30
    frenada.faults["frenado"] = 0.40
    directa.faults["directa"] = 0.20

    settle(n, 2.0)

    r0, m0 = sana.draw(Domain.water)
    check(abs(r0 - m0) < 1e-9, f"una casa sana no puede descuadrar: {r0} vs {m0}")

    r1, m1 = con_fuga.draw(Domain.water)
    check(abs(r1 - m1) < 1e-9, "el medidor tiene que contar la fuga: esta despues de el")
    check(r1 > r0 + 0.25, f"la fuga no llega al caudal: {r1:.3f} vs {r0:.3f}")

    r2, m2 = frenada.draw(Domain.water)
    check(abs(r2 - r0) < 1e-9, "un medidor frenado no cambia lo que se consume")
    check(m2 < r2 * 0.65, f"el frenado no descuenta: real {r2:.3f} medido {m2:.3f}")

    r3, m3 = directa.draw(Domain.water)
    check(abs(r3 - r0) < 1e-9, "la directa tampoco cambia lo que se consume")
    check(abs((r3 - m3) - 0.20) < 1e-9, f"tiene que faltar exactamente lo desviado: {r3 - m3:.3f}")

    print(
        f"  huellas       fuga real={r1:.2f} medido={m1:.2f} (cuadra) · "
        f"frenado {r2:.2f}/{m2:.2f} · directa {r3:.2f}/{m3:.2f}"
    )


def test_la_fuga_se_ve_en_el_minimo_sostenido_y_no_en_la_punta() -> None:
    """
    El numero que delata una fuga no es el consumo: es el suelo.

    Una casa que se ducha y una casa con una fuga pueden gastar lo mismo al
    dia. Lo que las separa es que la primera baja a cero alguna vez.
    """
    n = barrio()
    normal = casa(n, "5000")
    fugada = casa(n, "6000")
    fugada.faults["fuga"] = 0.25

    # Las dos encienden y apagan la ducha; solo una vuelve a cero.
    for ciclo in range(3):
        for h in (normal, fugada):
            h.switch("ducha", True)
        settle(n, 40.0)
        for h in (normal, fugada):
            h.switch("ducha", False)
        settle(n, 45.0)
    del ciclo

    check(
        normal.base[Domain.water] < 0.05,
        f"una casa sana tiene que llegar a su suelo: {normal.base[Domain.water]:.3f}",
    )
    check(
        fugada.base[Domain.water] > 0.2,
        f"la fuga tiene que sostener el minimo: {fugada.base[Domain.water]:.3f}",
    )
    print(
        f"  minimo        sana {normal.base[Domain.water]:.3f} m³/h · "
        f"con fuga {fugada.base[Domain.water]:.3f} m³/h — la punta de las dos es la misma"
    )


def test_una_vivienda_no_mueve_el_alimentador_y_un_conjunto_si() -> None:
    """
    La razon de ser de la medida avanzada, en dos numeros.

    Un usuario suelto no se nota mirando la subestacion, y por eso no se
    puede encontrar mirando la subestacion. El conjunto entero, si.
    """
    n = barrio()
    una = casa(n, "7000", "vivienda")
    for use in ("ducha", "aire", "lavadora", "iluminacion"):
        una.switch(use, True)
    settle(n, 1.0)
    sola = n.load_mva()

    n2 = barrio()
    cj = casa(n2, "8000", "conjunto")
    for use in ("ducha", "aire", "lavadora", "iluminacion"):
        cj.switch(use, True)
    settle(n2, 1.0)
    junto = n2.load_mva()

    check(sola < 0.02, f"una vivienda no puede pesar {sola:.3f} MVA")
    check(junto > 1.0, f"un conjunto entero tiene que pesar de verdad: {junto:.3f} MVA")

    # Y en la punta, la 51 empieza a contar. Un conjunto solo la ARRANCA y
    # no llega a disparar: la sobrecarga es marginal y la curva inversa
    # tarda mas de lo que dura la punta. Dos si. Esa diferencia —arrancar no
    # es disparar— es la mitad de lo que hay que entender de una 51.
    def punta(homes: float) -> tuple[float, float | None]:
        model = Substation()
        state, inputs = model.initial_state(), dict(model.initial_inputs())
        inputs["homes"] = homes
        peak, tripped = 0.0, None
        for step in range(int(500 / 0.2)):
            state = model.step(state, inputs, 0.2)
            peak = max(peak, state["current_13"])
            if state["feeder_13"] < 0.5 and tripped is None:
                tripped = step * 0.2
        return peak, tripped

    arranque = Substation.I_RATED_13 * Substation.PICKUP * 1000.0
    sin_barrio, _ = punta(0.0)
    uno, trip_uno = punta(junto)
    dos, trip_dos = punta(junto * 2)

    check(sin_barrio < arranque, f"sin barrio la 51 no arranca: {sin_barrio:.0f} A")
    check(uno > arranque, f"un conjunto en punta tiene que arrancar la 51: {uno:.0f} A")
    check(trip_uno is None, "pero no llega a disparar: la sobrecarga es marginal")
    check(trip_dos is not None, "dos conjuntos si tienen que disparar")

    print(
        f"  peso          vivienda {sola * 1000:.1f} kVA · conjunto {junto:.2f} MVA · "
        f"51 arranca en {arranque:.0f} A: sin barrio {sin_barrio:.0f}, "
        f"uno {uno:.0f} (sin disparo), dos {dos:.0f} → abre a los {trip_dos:.0f} s"
    )


def test_el_consumo_entra_en_los_tres_modelos() -> None:
    """El barrio no es un contador aparte: es una entrada de la fisica."""
    agua = WaterPlant()
    st, ins = agua.initial_state(), dict(agua.initial_inputs())
    for _ in range(2500):
        st = agua.step(st, ins, 0.2)
    red_sin = st["network_pressure"]

    st, ins = agua.initial_state(), dict(agua.initial_inputs())
    ins["homes"] = 45.0
    for _ in range(2500):
        st = agua.step(st, ins, 0.2)
    red_con = st["network_pressure"]

    check(red_sin > 0.95, f"sin barrio la red se queda como estaba: {red_sin:.2f}")
    check(red_con < 0.55, f"con 45 m³/h de barrio la red tiene que hundirse: {red_con:.2f}")

    gas = GasStation()
    gst, gins = gas.initial_state(), dict(gas.initial_inputs())
    for _ in range(600):
        gst = gas.step(gst, gins, 0.2)
    caudal_sin = gst["flow"]

    gst, gins = gas.initial_state(), dict(gas.initial_inputs())
    gins["homes"] = 600.0
    for _ in range(600):
        gst = gas.step(gst, gins, 0.2)
    caudal_con = gst["flow"]

    check(
        caudal_con > caudal_sin + 400,
        f"el regulador tiene que seguir al barrio: {caudal_sin:.0f} → {caudal_con:.0f}",
    )
    print(
        f"  acoplamiento  agua: red {red_sin:.2f} → {red_con:.2f} bar con 45 m³/h · "
        f"gas: caudal {caudal_sin:.0f} → {caudal_con:.0f} m³/h con 600 m³/h"
    )


def test_el_alta_va_en_un_solo_sentido() -> None:
    n = barrio()
    reg = AmiRegistry(session_code="ABC234", seed=11, barrio=n)

    m = reg.enrol(name="Casa Rincon", premises="vivienda", slot_id="butaca-1")
    check(m.state == MeterState.announced, "un medidor nuevo empieza anunciado")

    error = reg.decide(m.niu, True, "Carla")
    check(error is not None, "no se puede autorizar lo que no esta enrutado")
    check("enrutado" in error, f"el motivo tiene que decir por que: {error}")

    check(reg.route(m.niu) is None, "comunicaciones tiene que poder enrutarlo")
    check(m.state == MeterState.pending, "enrutado deja el medidor pendiente de alta")

    repetido = reg.route(m.niu)
    check(repetido is not None, "enrutar dos veces no puede colar")

    check(reg.decide(m.niu, True, "Carla Control") is None, "el centro tiene que poder resolver")
    check(m.state == MeterState.authorized, "autorizado")
    check(m.decided_by == "Carla Control", "el alta lleva nombre")

    check(m.topic(reg.base_topic).endswith(m.niu), "cada medidor publica en su propio tema")
    print(
        f"  alta          anunciado → enrutado → autorizado, tres puestos · "
        f"tema {m.topic(reg.base_topic)}"
    )


def test_rechazar_no_ahorra_nada_lo_convierte_en_perdida() -> None:
    """
    La leccion del modulo, en un balance.

    Un alta rechazada no cierra ninguna valvula. Deja el mismo consumo sin
    medir, y el balance lo dice entero.
    """
    n = barrio()
    reg = AmiRegistry(session_code="ABC234", seed=11, barrio=n)

    buena = reg.enrol(name="Conjunto La Ceiba", premises="conjunto", slot_id=None)
    mala = reg.enrol(name="Casa sin normalizar", premises="conjunto", slot_id=None)
    for m in (buena, mala):
        m.home.is_bot = False          # sin rutina: mandamos nosotros
        m.home.switch("ducha", True)
        reg.route(m.niu)
    # Consumos distintos a proposito: si las dos gastaran lo mismo, «sin
    # medir» y «sin leer» darian el mismo numero y la prueba no distinguiria
    # las dos cosas que existe para distinguir.
    mala.home.switch("riego", True)
    reg.decide(buena.niu, True, "Carla")
    reg.decide(mala.niu, False, "Carla")

    settle(n, 2.0)
    agua = next(b for b in reg.balance() if b.domain == Domain.water)

    check(agua.delivered > 0, "algo tiene que estarse entregando")
    check(
        abs(agua.measured - buena.home.last_measured[Domain.water]) < 1e-6,
        "solo cuentan los autorizados",
    )
    check(
        abs(agua.losses - mala.home.last_real[Domain.water]) < 1e-6,
        f"la perdida tiene que ser exactamente la del rechazado: {agua.losses:.3f}",
    )
    check(agua.index > 45.0, f"con la mitad del barrio sin medir el indice sube: {agua.index}")

    # Y un medidor mudo NO es lo mismo: es un hueco, no un robo.
    buena.home.faults["mudo"] = 1.0
    settle(n, 0.4)
    con_mudo = next(b for b in reg.balance() if b.domain == Domain.water)
    check(con_mudo.silent > 0, "un medidor mudo tiene que contarse aparte")
    check(
        con_mudo.unmetered > 0 and con_mudo.silent != con_mudo.unmetered,
        "sin medir y sin leer son dos cosas distintas",
    )

    print(
        f"  balance       entregado {agua.delivered:.1f} · medido {agua.measured:.1f} · "
        f"perdida {agua.losses:.1f} m³/h ({agua.index:.0f} %) — y el mudo, aparte"
    )


def test_el_barrio_es_repetible() -> None:
    """Misma semilla, mismo barrio: averias, rutinas y registros incluidos."""
    def correr(seed: int) -> tuple[float, float, tuple[str, ...]]:
        n = Neighbourhood(seed=seed)
        reg = AmiRegistry(session_code="ABC234", seed=seed, barrio=n)
        reg.seed_bots(5)
        settle(n, DAY_SECONDS * 2.2)
        averias = tuple(
            sorted(f"{m.niu}:{k}" for m in reg.meters.values() for k in m.home.faults)
        )
        return n.load_mva(), n.demand(Domain.water)[0], averias

    a = correr(31)
    b = correr(31)
    c = correr(32)

    check(a == b, "la misma semilla tiene que dar el mismo barrio")
    check(a != c, "dos semillas distintas no pueden dar el mismo barrio")
    check(a[2], "en dos dias alguna acometida tiene que haberse estropeado sola")
    print(f"  repeticion    semilla 31 identica ({len(a[2])} averias solas), 32 distinta")




def test_cada_acometida_cae_donde_le_toca() -> None:
    """
    El mapa es repetible y el reparto no es al azar del todo.

    Dos cosas, y las dos son la misma que sostiene el resto del modulo. La
    primera: misma semilla y mismo NIU, mismo punto — si el barrio saltara
    entre dos ejecuciones de la misma partida, el debriefing no podria
    comentar la unica pantalla que dice DONDE. La segunda: una industria no
    aterriza en El Poblado. La forma de las perdidas tiene que parecerse a
    la forma de la ciudad o el mapa es un adorno.
    """
    a = geo.locate("4471000001", "industria", 77)
    b = geo.locate("4471000001", "industria", 77)
    c = geo.locate("4471000001", "industria", 78)

    check(a == b, "misma semilla y mismo NIU tienen que dar el mismo punto")
    check(a[0].key != c[0].key or a[1] != c[1], "dos semillas no pueden dar lo mismo")

    for premises in ("vivienda", "conjunto", "comercio", "industria"):
        for i in range(60):
            zona, punto = geo.locate(f"90000000{i:02d}", premises, 5)
            check(
                premises in zona.premises,
                f"un predio «{premises}» no puede caer en {zona.label}",
            )
            check(
                geo.inside_frame(punto),
                f"{zona.label} se sale del encuadre: {punto}",
            )

    check(
        all(geo.inside_frame(geo.Point(z.lat, z.lon)) for z in geo.BARRIOS),
        "hay un barrio fuera del encuadre",
    )
    check(
        all(geo.inside_frame(geo.Point(s.lat, s.lon)) for s in geo.SITES),
        "hay una planta fuera del encuadre",
    )
    check(len(geo.SITE_BY_DOMAIN) == 3, "tiene que haber una planta por servicio")
    print(f"  mapa          {len(geo.BARRIOS)} barrios repetibles, 3 plantas, reparto por predio")


def test_el_balance_del_barrio_cierra_contra_lo_entregado() -> None:
    """
    Los tres tramos suman lo entregado, barrio a barrio.

    Es la propiedad que hace legible una barra de proporcion, y en el mapa
    es la que hace legible el grosor de una banda: si los tramos no
    cerraran, la vaina de perdida no seria «lo que falta por medir» sino un
    numero suelto pintado encima de una linea.

    Y la suma de los barrios tiene que dar el balance del circuito: dos
    pantallas que cuentan distinto no se pueden creer ninguna de las dos.
    """
    n = barrio(seed=44)
    reg = AmiRegistry(session_code="MAPA", seed=44, barrio=n)
    reg.seed_bots(6)

    # Un rechazado, un mudo y un frenado: los tres tramos con algo dentro.
    medidores = list(reg.meters.values())
    for m in medidores:
        reg.route(m.niu)
    for m in medidores[2:]:
        reg.decide(m.niu, True, "instructor")
    reg.decide(medidores[0].niu, False, "instructor")
    medidores[3].home.faults["mudo"] = 1.0
    medidores[4].home.faults["frenado"] = 0.40

    settle(n, 90.0)

    filas = reg.barrio_balance()
    check(bool(filas), "el balance por barrio no puede venir vacio")

    for fila in filas:
        suma = fila.measured + fila.missing + fila.unread
        check(
            abs(suma - fila.delivered) < 0.05,
            f"{fila.label}/{fila.domain.value}: los tramos suman {suma:.3f} "
            f"y se entregaron {fila.delivered:.3f}",
        )

    for servicio in reg.balance():
        del_barrios = sum(f.delivered for f in filas if f.domain == servicio.domain)
        med_barrios = sum(f.measured for f in filas if f.domain == servicio.domain)
        check(
            abs(del_barrios - servicio.delivered) < 0.05,
            f"{servicio.domain.value}: el mapa entrega {del_barrios:.3f} y el "
            f"panel {servicio.delivered:.3f}",
        )
        check(
            abs(med_barrios - servicio.measured) < 0.05,
            f"{servicio.domain.value}: el mapa mide {med_barrios:.3f} y el "
            f"panel {servicio.measured:.3f}",
        )

    # La hoja de ruta se recorre de peor a mejor.
    for servicio in reg.balance():
        indices = [f.index for f in filas if f.domain == servicio.domain]
        check(indices == sorted(indices, reverse=True), "la hoja de ruta va desordenada")

    vista = reg.meter_view(medidores[0])
    check(vista.barrio in geo.BY_KEY, "el medidor tiene que llevar su barrio a la vista")
    check(vista.barrio_label == geo.BY_KEY[vista.barrio].label, "rotulo de barrio mal")

    zonas = {f.barrio for f in filas}
    print(f"  barrios       {len(zonas)} con acometidas, tramos cerrados contra el panel")




def test_el_barrio_crece_solo_y_siempre_igual() -> None:
    """
    Cada cinco minutos de partida se conecta alguien nuevo.

    Tres cosas se comprueban, y las tres son la misma de siempre. Que llega
    ANUNCIADO: el que se muda tampoco entra dado de alta, y si entrara, el
    puesto de comunicaciones no tendria trabajo despues del arranque. Que
    llega a la misma hora en cada repeticion de la semilla, porque va contra
    el tiempo del modelo. Y que el barrio deja de crecer en el techo, para
    que no acabe tapando lo que la partida vino a ensenar.

    El goteo es la leccion: un alta sin resolver no se queda quieta, se suma
    a la siguiente.
    """

    def correr(seed: int, minutos: float) -> list[tuple[str, str, str]]:
        reg = AmiRegistry(session_code="CRECE", seed=seed, barrio=Neighbourhood(seed=seed))
        llegadas: list[tuple[str, str, str]] = []
        t = 0.0
        paso = 30.0
        while t < minutos * 60:
            t += paso
            if (nuevo := reg.grow(t)) is not None:
                llegadas.append((nuevo.niu, nuevo.home.premises, nuevo.state.value))
        return llegadas

    a = correr(19, 21)
    b = correr(19, 21)
    c = correr(20, 21)

    check(len(a) == 4, f"en 21 minutos tienen que llegar 4 acometidas, llegaron {len(a)}")
    check(a == b, "la misma semilla tiene que traer a los mismos a la misma hora")
    check(a != c, "dos semillas distintas no pueden traer exactamente lo mismo")
    check(
        all(estado == "announced" for _, _, estado in a),
        "el que llega nuevo tiene que llegar anunciado, no dado de alta",
    )

    # Ni antes de tiempo ni dos de golpe.
    reg = AmiRegistry(session_code="CRECE", seed=19, barrio=Neighbourhood(seed=19))
    check(reg.grow(GROWTH_PERIOD - 0.1) is None, "ha llegado antes de que le tocara")
    check(reg.grow(GROWTH_PERIOD) is not None, "no ha llegado cuando le tocaba")
    check(reg.grow(GROWTH_PERIOD) is None, "han llegado dos en el mismo turno")

    # El techo. Se le da tiempo de sobra: lo que tiene que parar es el limite.
    lleno = AmiRegistry(session_code="TOPE", seed=7, barrio=Neighbourhood(seed=7))
    lleno.seed_bots(5)
    for i in range(1, 200):
        lleno.grow(i * GROWTH_PERIOD)
    check(
        len(lleno.meters) == MAX_HOMES,
        f"el barrio se paso del techo: {len(lleno.meters)} de {MAX_HOMES}",
    )

    predios = sorted({p for _, p, _ in a})
    print(f"  crecimiento   4 altas en 21 min, repetibles, anunciadas · predios {predios}")


TESTS = [
    test_lo_real_y_lo_medido_se_separan_de_tres_maneras,
    test_la_fuga_se_ve_en_el_minimo_sostenido_y_no_en_la_punta,
    test_una_vivienda_no_mueve_el_alimentador_y_un_conjunto_si,
    test_el_consumo_entra_en_los_tres_modelos,
    test_el_alta_va_en_un_solo_sentido,
    test_rechazar_no_ahorra_nada_lo_convierte_en_perdida,
    test_el_barrio_es_repetible,
    test_cada_acometida_cae_donde_le_toca,
    test_el_balance_del_barrio_cierra_contra_lo_entregado,
    test_el_barrio_crece_solo_y_siempre_igual,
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
