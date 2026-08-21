"""
Pruebas del motor de simulacion y del modelo de agua.

No levantan servidor ni base de datos: `step` es una funcion pura, asi que
basta con darle un estado y unas entradas y mirar la curva. Eso es lo que
hace que estas pruebas tarden milisegundos y que se pueda afinar la fisica
sin arrancar nada.

    make engine-test        # o bien:  python engine_test.py
"""

from __future__ import annotations

import sys

from engine import MODELS, TICK_SECONDS, GasStation, ProcessInstance, Substation, WaterPlant


class Fallo(AssertionError):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise Fallo(message)


def new_plant(seed: int = 1234) -> ProcessInstance:
    return ProcessInstance(model=WaterPlant(), seed=seed)


def run_for(plant: ProcessInstance, seconds: float) -> None:
    for _ in range(int(seconds / TICK_SECONDS)):
        plant.advance(TICK_SECONDS)


def alarm(plant: ProcessInstance, key: str) -> bool:
    return plant.alarms.states[key].active


def seconds_until_alarm(plant: ProcessInstance, key: str, limit: float = 30.0) -> float | None:
    """Avanza hasta que salta la alarma y devuelve cuanto tardo."""
    waited = 0.0
    while waited < limit:
        plant.advance(TICK_SECONDS)
        waited += TICK_SECONDS
        if alarm(plant, key):
            return round(waited, 1)
    return None


def test_steady_state() -> None:
    plant = new_plant()
    run_for(plant, 120)
    s = plant.state

    check(2.0 < s["pressure"] < 5.0, f"presion fuera de rango: {s['pressure']:.2f} bar")
    check(60 < s["flow"] < 110, f"caudal fuera de rango: {s['flow']:.1f} m³/h")
    check(10 < s["temperature"] < 30, f"temperatura fuera de rango: {s['temperature']:.1f} °C")
    check(not alarm(plant, "pressure_low"), "alarma de presion en regimen normal")
    print(
        f"  regimen       P={s['pressure']:.2f} bar  Q={s['flow']:.1f} m³/h  "
        f"T={s['temperature']:.1f} °C  N={s['turbidity']:.2f} NTU"
    )


def test_throttling_couples() -> None:
    """Estrangular: sube presion, baja caudal y —mas tarde— sube temperatura."""
    plant = new_plant()
    run_for(plant, 120)
    before = dict(plant.state)

    plant.actuate("valve_position", 30.0)
    run_for(plant, 10)
    mid = dict(plant.state)

    check(mid["pressure"] > before["pressure"], "estrangular no subio la presion")
    check(mid["flow"] < before["flow"], "estrangular no bajo el caudal")

    # La temperatura va con τ = 30 s: a los 10 s apenas se ha movido, y es
    # justo esa demora lo que se quiere comprobar.
    early_rise = mid["temperature"] - before["temperature"]
    run_for(plant, 90)
    late = dict(plant.state)
    late_rise = late["temperature"] - before["temperature"]

    check(late_rise > early_rise, "la temperatura no siguio subiendo con el retardo termico")
    check(late_rise > 1.0, f"la temperatura apenas reacciono: +{late_rise:.2f} °C")
    print(
        f"  acoplamiento  valvula 100%→30%:  P {before['pressure']:.2f}→{late['pressure']:.2f} bar  "
        f"Q {before['flow']:.1f}→{late['flow']:.1f} m³/h  "
        f"T +{early_rise:.2f}°C a los 10 s, +{late_rise:.2f}°C a los 100 s"
    )


def test_pump_trip_delay() -> None:
    """Parar la bomba hunde presion y caudal; la alarma tarda su retardo."""
    plant = new_plant()
    run_for(plant, 120)
    before = dict(plant.state)

    plant.actuate("pump_run", 0.0)
    plant.advance(TICK_SECONDS)
    check(not alarm(plant, "pressure_low"), "la alarma salto en el mismo instante del paro")

    waited = seconds_until_alarm(plant, "pressure_low")
    check(waited is not None, "la alarma de presion baja nunca salto")
    assert waited is not None

    spec = next(a for a in plant.model.alarms if a.key == "pressure_low")
    check(
        waited >= spec.on_delay,
        f"la alarma salto en {waited}s, antes del retardo de {spec.on_delay}s",
    )
    check(
        waited <= spec.on_delay + 4.0,
        f"la alarma tardo {waited}s, demasiado para un retardo de {spec.on_delay}s",
    )
    check(plant.state["flow"] < before["flow"] * 0.5, "el caudal no se hundio con la bomba parada")
    print(
        f"  paro de bomba P {before['pressure']:.2f}→{plant.state['pressure']:.2f} bar · "
        f"alarma a los {waited}s (retardo configurado {spec.on_delay}s)"
    )


def test_alarm_deadband() -> None:
    """Con la senal justo en el limite, la alarma no debe parpadear."""
    plant = new_plant()
    spec = next(a for a in plant.model.alarms if a.key == "level_low")

    transitions = 0
    previous = False
    # Nivel oscilando alrededor del punto de consigna, dentro de la banda.
    for i in range(400):
        plant.state["level"] = spec.setpoint - 0.5 + (0.6 if i % 2 else -0.6)
        plant.alarms.evaluate(plant.state, TICK_SECONDS, i * TICK_SECONDS)
        current = alarm(plant, "level_low")
        if current != previous:
            transitions += 1
            previous = current

    check(transitions <= 1, f"la alarma parpadeo {transitions} veces dentro de la banda muerta")
    print(f"  banda muerta  {transitions} transicion con la senal oscilando en el limite")


def test_backwash_clears_turbidity() -> None:
    plant = new_plant()
    plant.state["turbidity"] = 6.0
    plant.actuate("backwash", 1.0)
    run_for(plant, 20)

    check(plant.state["turbidity"] < 1.0, f"el lavado no limpio: {plant.state['turbidity']:.2f} NTU")
    print(f"  lavado        turbidez 6.00 → {plant.state['turbidity']:.2f} NTU en 20 s")


def test_pump_interlock_latches() -> None:
    """Marcha en seco: la bomba se enclava y no se repone sola."""
    plant = new_plant()
    plant.state["level"] = 6.0
    plant.advance(TICK_SECONDS)

    check(plant.state["pump_lockout"] >= 0.5, "la bomba no se enclavo con el nivel bajo")
    check(plant.state["pump_feedback"] < 0.5, "la bomba siguio en marcha enclavada")

    # El nivel se recupera, pero el enclavamiento sigue: hace falta llevar
    # la orden a parada y volver a arrancar.
    plant.state["level"] = 40.0
    run_for(plant, 5)
    check(plant.state["pump_lockout"] >= 0.5, "el enclavamiento se repuso solo al subir el nivel")

    plant.actuate("pump_run", 0.0)
    plant.advance(TICK_SECONDS)
    plant.actuate("pump_run", 1.0)
    run_for(plant, 2)
    check(plant.state["pump_lockout"] < 0.5, "el enclavamiento no se repuso tras el ciclo de parada")
    check(plant.state["pump_feedback"] >= 0.5, "la bomba no volvio a arrancar")
    print("  enclavamiento se traba con nivel bajo y solo repone tras ciclar la orden")


def test_determinism() -> None:
    """Misma semilla y mismas ordenes ⇒ mismas lecturas, ruido incluido."""
    def sequence(seed: int) -> list[float]:
        plant = new_plant(seed)
        readings = []
        for i in range(150):
            if i == 50:
                plant.actuate("valve_position", 45.0)
            plant.advance(TICK_SECONDS)
            frame = plant.frame()
            readings.append(next(v.value for v in frame.variables if v.key == "pressure"))
        return readings

    a, b, c = sequence(7), sequence(7), sequence(8)
    check(a == b, "la misma semilla dio lecturas distintas")
    check(a != c, "semillas distintas dieron exactamente lo mismo (el ruido no se siembra)")
    print(f"  determinismo  semilla 7 repetible ({len(a)} lecturas identicas), semilla 8 distinta")


def test_frame_shape() -> None:
    plant = new_plant()
    run_for(plant, 5)
    frame = plant.frame()

    check(frame.domain.value == "water", "el frame no declara su dominio")
    check(len(frame.variables) == len(plant.model.variables), "faltan variables en el frame")
    check(len(frame.actuators) == len(plant.model.actuators), "faltan actuadores en el frame")
    check(len(frame.alarms) == len(plant.model.alarms), "faltan alarmas en el frame")

    valve = next(v for v in frame.variables if v.key == "valve_position")
    check(90 <= valve.value <= 100, f"la valvula no se muestra en %: {valve.value}")

    tags = {v.tag for v in frame.variables}
    check("PT-102" in tags and "FT-101" in tags, "faltan etiquetas ISA en las variables")
    print(f"  frame         {len(frame.variables)} variables, {len(frame.alarms)} alarmas, etiquetas ISA")


# --------------------------------------------------------------------------
# Gas: estacion de regulacion
# --------------------------------------------------------------------------


def new_gas(seed: int = 4242) -> ProcessInstance:
    return ProcessInstance(model=GasStation(), seed=seed)


def test_gas_steady_state() -> None:
    plant = new_gas()
    run_for(plant, 300)
    s = plant.state
    check(3.5 < s["outlet_pressure"] < 4.5, f"presion de salida {s['outlet_pressure']:.2f} bar")
    check(2000 < s["flow"] < 5000, f"caudal {s['flow']:.0f} m³/h")
    check(not alarm(plant, "temperature_low"), "alarma de temperatura en regimen normal")
    check(not alarm(plant, "odorant_low"), "alarma de odorizacion en regimen normal")
    print(
        f"  gas regimen   P2={s['outlet_pressure']:.2f} bar  Q={s['flow']:.0f} m³/h  "
        f"T={s['temperature']:.1f} °C  odor={s['odorant']:.1f} mg/m³"
    )


def test_gas_joule_thomson_needs_preheat() -> None:
    """
    Cortar 36 bar enfria el gas 18 °C. Sin precalentador se va a hidratos.

    Es la razon por la que una ERM real lleva precalentador, y aqui sale de
    la fisica: no se puede estrangular para salir de una sobrepresion sin
    pagar en temperatura.
    """
    warm = new_gas()
    run_for(warm, 300)

    cold = new_gas()
    cold.actuate("preheat", 0.0)
    run_for(cold, 300)

    check(
        cold.state["temperature"] < warm.state["temperature"] - 10,
        f"sin precalentar solo bajo a {cold.state['temperature']:.1f} °C",
    )
    check(alarm(cold, "temperature_low"), "sin precalentar no salto la alarma de hidratos")
    print(
        f"  gas JT        con precalentador {warm.state['temperature']:.1f} °C · "
        f"sin el {cold.state['temperature']:.1f} °C → alarma de hidratos"
    )


def test_gas_slam_shut_latches() -> None:
    """La valvula de corte se enclava: no repone al bajar la presion."""
    plant = new_gas()
    run_for(plant, 60)
    plant.actuate("setpoint", 5.8)
    run_for(plant, 120)

    check(plant.state["slam_shut"] >= 0.5, "la sobrepresion no disparo el corte")
    check(plant.state["flow"] < 1.0, "sigue pasando gas con el corte disparado")

    # Baja la presion sola, pero el corte no repone hasta que se rearma.
    plant.actuate("setpoint", 4.0)
    run_for(plant, 60)
    check(plant.state["slam_shut"] >= 0.5, "el corte se repuso solo")

    plant.actuate("reset_ssv", 1.0)
    run_for(plant, 10)
    check(plant.state["slam_shut"] < 0.5, "el corte no repuso tras el rearme")
    print("  gas corte     se enclava con la sobrepresion y solo repone al rearmar")


def test_gas_odorant_divides_by_flow() -> None:
    """Si el caudal sube y la tasa no lo sigue, la concentracion cae."""
    plant = new_gas()
    run_for(plant, 300)
    before = plant.state["odorant"]

    plant.actuate("odorant_rate", 15.0)
    run_for(plant, 60)
    after = plant.state["odorant"]

    check(after < before, f"bajar la tasa no bajo la concentracion: {before} → {after}")
    check(alarm(plant, "odorant_low"), "la odorizacion insuficiente no salto")
    print(f"  gas odorante  tasa al 15 %: {before:.1f} → {after:.1f} mg/m³ → alarma")


def test_gas_regulator_has_droop_and_does_not_hunt() -> None:
    """
    El piloto es proporcional: sostiene la presion con caida propia (droop).

    Antes acumulaba la carrera, que es accion integral, y un integrador
    contra un colector —que ya integra— da un doble integrador sin
    amortiguar: en reposo oscilaba y con un escalon de consigna se pasaba,
    disparaba el corte y la salida se quedaba a cero para siempre. Aqui se
    comprueban las dos mitades: que la presion sigue a la demanda con una
    caida pequena y ordenada, y que subir la consigna sube la salida sin
    pasarse.
    """
    plant = new_gas()
    run_for(plant, 120)

    presiones = []
    for _ in range(int(480 / TICK_SECONDS)):  # dos ciclos de demanda enteros
        plant.advance(TICK_SECONDS)
        presiones.append(plant.state["outlet_pressure"])

    droop = max(presiones) - min(presiones)
    check(droop > 0.05, f"la presion no acusa la demanda en absoluto: {droop:.3f} bar")
    check(droop < 0.6, f"la caida propia es un descontrol: {droop:.3f} bar de banda")
    check(plant.state["slam_shut"] < 0.5, "se disparo el corte sin que nadie tocara nada")

    # Escalon de consigna: sube, y sube SIN pasarse del punto de corte.
    plant.actuate("setpoint", 4.4)
    picos = []
    for _ in range(int(120 / TICK_SECONDS)):
        plant.advance(TICK_SECONDS)
        picos.append(plant.state["outlet_pressure"])

    check(max(picos) < GasStation.P_TRIP, f"el escalon disparo el corte: {max(picos):.2f} bar")
    check(picos[-1] > 4.2, f"la consigna de 4,4 se quedo en {picos[-1]:.2f} bar")
    print(
        f"  gas droop     la salida acusa la demanda en {droop:.2f} bar y sigue "
        f"la consigna sin pasarse (pico {max(picos):.2f} < corte {GasStation.P_TRIP})"
    )


def test_gas_flow_is_choked() -> None:
    """
    Con 40 bar arriba y 4 abajo el flujo esta ESTRANGULADO.

    Por debajo de la relacion critica (0,544 para el gas natural) el caudal
    deja de depender de la presion de salida y pasa a ser proporcional a la
    de entrada: solo mandan la acometida y la carrera. Es la razon por la
    que el regulador tiene autoridad plena, y por la que una perturbacion
    aguas abajo no se ve en el caudal. La ecuacion anterior —√((P₁−P₂)·P₁)—
    arrastraba dependencia de P₂ en todo el rango.

    Se mide el caudal ESPECIFICO, Q/P₁: constante mientras haya
    estrangulacion, y decreciente en cuanto la relacion sube de la critica.
    """
    model = GasStation()
    entradas = model.initial_inputs()

    def especifico(p1: float) -> float:
        """Caudal por bar de entrada, con la salida clavada en 4 bar."""
        estado = model.initial_state()
        estado["inlet_pressure"] = p1
        estado["outlet_pressure"] = 4.0
        estado["regulator"] = 0.5
        return model.step(estado, entradas, TICK_SECONDS)["flow"] / p1

    # Relaciones 0,10 · 0,20 · 0,50: las tres por debajo de la critica.
    lejos, cerca, justo = especifico(40.0), especifico(20.0), especifico(8.0)
    check(
        abs(lejos - cerca) < 0.5 and abs(lejos - justo) < 0.5,
        f"el caudal estrangulado no es proporcional a la entrada: "
        f"{lejos:.1f} · {cerca:.1f} · {justo:.1f} m³/h por bar",
    )
    # Relacion 0,67: ya por encima de la critica, el caudal especifico cae.
    subcritico = especifico(6.0)
    check(subcritico < lejos * 0.9, f"el regimen subcritico no frena el caudal: {subcritico:.1f}")
    # Y con las dos presiones iguales no pasa nada, que es lo minimo exigible.
    check(especifico(4.0) < 0.01, "con presiones iguales sigue pasando gas")
    print(
        f"  gas critico   caudal especifico {lejos:.0f} m³/h·bar estable hasta la relacion "
        f"critica y {subcritico:.0f} por encima de ella"
    )


def test_gas_reset_is_a_lever_not_a_switch() -> None:
    """
    El rearme del corte actua por FLANCO. Sujetarlo no anula el enclavamiento.

    Con la condicion por nivel bastaba dejar el mando puesto: la SSV
    disparaba, reponia en cuanto la presion bajaba del punto de reposicion y
    volvia a disparar. Contamos 92 reenganches en 300 s.
    """
    plant = new_gas()
    plant.actuate("setpoint", 5.0)
    plant.actuate("reset_ssv", 1.0)  # sujeto desde antes del disparo

    reenganches = 0
    previo = plant.state["slam_shut"]
    for _ in range(int(600 / TICK_SECONDS)):
        plant.advance(TICK_SECONDS)
        if plant.state["slam_shut"] < previo:
            reenganches += 1
        previo = plant.state["slam_shut"]

    check(plant.state["slam_shut"] >= 0.5, "el corte acabo abierto con la consigna al tope")
    check(reenganches <= 1, f"repuso {reenganches} veces con la palanca sujeta")
    print(
        f"  gas palanca   sujeta reengancha {reenganches} vez y se acabo; "
        "el enclavamiento aguanta"
    )


def test_gas_shut_valve_stops_lying() -> None:
    """
    Con la valvula cerrada no hay expansion ni odorizacion, y se nota.

    Antes, con el corte disparado, el analizador marcaba fondo de escala
    —40 mg/m³ de una linea sin gas— porque la formula dividia entre un
    caudal minimo de guardia; y la temperatura seguia aplicando el
    enfriamiento Joule-Thomson, que es una consecuencia de estrangular y no
    un estado del gas. Con la valvula cerrada no se estrangula nada.
    """
    plant = new_gas()
    run_for(plant, 60)
    odorante_en_marcha = plant.state["odorant"]

    plant.actuate("setpoint", 5.0)
    run_for(plant, 300)
    check(plant.state["slam_shut"] >= 0.5, "no llego a dispararse el corte")

    s = plant.state
    check(s["odorant"] < 40.0, "el analizador marca fondo de escala sin gas circulando")
    check(
        abs(s["odorant"] - odorante_en_marcha) < 5.0,
        f"la concentracion salto sola al cerrar: {odorante_en_marcha:.1f} → {s['odorant']:.1f}",
    )
    check(
        abs(s["temperature"] - GasStation.T_AMBIENT) < 1.0,
        f"sin caudal la linea deberia ir al ambiente y esta a {s['temperature']:.1f} °C",
    )
    print(
        f"  gas cerrada   sin caudal: odorante se queda en {s['odorant']:.1f} mg/m³ "
        f"y la linea baja al ambiente ({s['temperature']:.1f} °C)"
    )


# --------------------------------------------------------------------------
# Energia: subestacion
# --------------------------------------------------------------------------


def new_energy(seed: int = 909) -> ProcessInstance:
    return ProcessInstance(model=Substation(), seed=seed)


def test_energy_steady_state() -> None:
    plant = new_energy()
    run_for(plant, 60)
    s = plant.state
    check(104.0 < s["voltage"] < 111.0, f"tension de 110 {s['voltage']:.2f} kV")
    check(150 < s["current"] < 300, f"intensidad de linea {s['current']:.0f} A")
    # Las dos salidas, cada una en su margen: la caida en la de 13,2 es
    # mayor en tanto por ciento porque lleva la carga mas cerca.
    check(41.0 < s["voltage_44"] < 45.0, f"tension de 44 {s['voltage_44']:.2f} kV")
    check(12.3 < s["voltage_13"] < 13.4, f"tension de 13,2 {s['voltage_13']:.2f} kV")
    check(s["breaker"] >= 0.5, "el interruptor de linea no arranco cerrado")
    check(s["feeder_44"] >= 0.5 and s["feeder_13"] >= 0.5, "alguna salida arranco abierta")
    print(
        f"  energia reg.  110 kV: {s['voltage']:.2f} kV / {s['current']:.0f} A · "
        f"44 kV: {s['voltage_44']:.2f} kV / {s['current_44']:.0f} A · "
        f"13,2 kV: {s['voltage_13']:.2f} kV / {s['current_13']:.0f} A · "
        f"aceite {s['oil_temp']:.1f} °C"
    )


def test_energy_load_couples() -> None:
    """Mas carga: menos tension, mas intensidad, mas calor en el aceite."""
    plant = new_energy()
    run_for(plant, 20)
    low = dict(plant.state)
    run_for(plant, 55)  # hacia la punta del perfil
    high = dict(plant.state)

    check(high["current"] > low["current"], "la punta no subio la intensidad")
    check(high["voltage"] < low["voltage"], "la punta no hundio la tension")
    print(
        f"  energia carga punta: V {low['voltage']:.2f}→{high['voltage']:.2f} kV · "
        f"I {low['current']:.0f}→{high['current']:.0f} A"
    )


def test_energy_survives_the_peak_unattended() -> None:
    """
    La punta aprieta la 51 pero no mata la subestacion sola.

    Es lo que dice el encabezado del modelo — «no se muere sola, pero exige
    subir tomas antes de que la curva acumule»— y durante un tiempo no fue
    cierto: con TMS 0,2 la punta acumulaba 1,8 por ciclo y el interruptor
    disparaba a los ~100 s sin que nadie tocara nada. Una planta que se
    suicida sin operario no ensena a operar; ensena a mirar.
    """
    plant = new_energy()
    peak = 0.0
    for _ in range(int(900 / TICK_SECONDS)):  # tres ciclos de carga enteros
        plant.advance(TICK_SECONDS)
        peak = max(peak, plant.state["current"])

    check(plant.state["breaker"] >= 0.5, "la subestacion disparo sola, sin sobrecarga")
    check(plant.state["feeder_13"] >= 0.5, "la salida de 13,2 disparo sola")
    check(plant.state["lockout"] < 0.5, "el 86 se enclavo sin motivo")
    # Y tampoco es un paseo: la punta se pasa del arranque del 49 (235 A),
    # que son 40 MVA cruzando un transformador de 40. Si esto se quedara
    # holgado, la punta no ensenaria nada.
    check(peak > 235.0, f"la punta ni siquiera roza el 49: {peak:.0f} A")
    print(
        f"  energia punta la linea llega a {peak:.0f} A y avisa el 49 (235 A); "
        "aprieta sin matar al que no toca nada"
    )


def test_energy_51_curve_trips_and_latches() -> None:
    """
    La 51 integra la curva: una sobrecarga sostenida acaba disparando.

    No es un umbral con temporizador fijo — se acumula dt/t_disparo, que es
    lo que hace un rele de tiempo inverso de verdad. Aqui la sobrecarga se
    provoca bajando tomas, que es la forma honesta: con carga de potencia
    constante, menos tension en la salida es mas intensidad en la salida.

    Y dispara la SALIDA, no la linea: los 44 kV siguen en servicio. Un
    disparo de salida no deja la subestacion a oscuras, y distinguir las dos
    cosas es media guardia.
    """
    plant = new_energy()
    plant.actuate("tap", -8.0)
    run_for(plant, 300)

    check(plant.state["feeder_13"] < 0.5, "la sobrecarga sostenida no disparo la salida")
    check(plant.state["lockout"] >= 0.5, "el disparo no enclavo el 86")
    check(plant.state["breaker"] >= 0.5, "el disparo de la salida se llevo la linea por delante")
    check(plant.state["feeder_44"] >= 0.5, "el disparo de 13,2 se llevo tambien los 44 kV")

    # No cierra por mucho que se le mande: hay que rearmar.
    plant.actuate("feeder_13", 1.0)
    run_for(plant, 10)
    check(plant.state["feeder_13"] < 0.5, "la salida cerro con el 86 activo")

    plant.actuate("reset_lockout", 1.0)
    run_for(plant, 2)
    plant.actuate("reset_lockout", 0.0)
    run_for(plant, 5)
    check(plant.state["lockout"] < 0.5, "el 86 no repuso tras el rearme")
    print("  energia 51    dispara la salida por curva y enclava el 86; no cierra sin rearmar")


def test_energy_reset_is_a_lever_not_a_switch() -> None:
    """
    El rearme del 86 actua por FLANCO, no por nivel.

    Con nivel bastaba dejar el mando puesto para anular el enclavamiento: la
    51 disparaba, el 86 se caia en el mismo tick y el interruptor volvia a
    cerrar solo. Contamos 24 reenganches en 900 s. Un enclavamiento que se
    puede sujetar no es un enclavamiento, es un adorno.
    """
    plant = new_energy()
    plant.actuate("tap", -8.0)
    plant.actuate("reset_lockout", 1.0)  # y se queda sujeto todo el rato

    closes = 0
    previous = plant.state["feeder_13"]
    for _ in range(int(900 / TICK_SECONDS)):
        plant.advance(TICK_SECONDS)
        if plant.state["feeder_13"] > previous:
            closes += 1
        previous = plant.state["feeder_13"]

    check(plant.state["feeder_13"] < 0.5, "la salida acabo cerrada con la sobrecarga")
    # Uno si: la palanca ya estaba bajada cuando cayo el 86, y esa pulsacion
    # cuenta. Lo que no puede es valer para todas las siguientes.
    check(closes <= 1, f"reengancho {closes} veces con la palanca sujeta")
    print(
        f"  energia 86    con la palanca sujeta reengancha {closes} vez y se acabo: "
        "rearma quien la suelta"
    )


def test_energy_tap_lowers_the_feeder_but_not_the_line() -> None:
    """
    Subir la toma baja la intensidad DE LA SALIDA. La de la linea, no.

    Es la palanca contra la 51 de la salida —con carga de potencia constante,
    mas tension es menos intensidad— y no sirve de nada contra el 49 ni
    contra el aceite: los MVA que cruzan el nucleo son los mismos con la toma
    arriba que abajo. Confundir las dos palancas es el error caracteristico
    del dominio, asi que aqui esta medido.
    """
    idle = new_energy()
    run_for(idle, 120)

    tapped = new_energy()
    tapped.actuate("tap", 5.0)
    run_for(tapped, 120)

    check(tapped.state["voltage_13"] > idle.state["voltage_13"], "la toma no subio los 13,2 kV")
    check(tapped.state["voltage_44"] > idle.state["voltage_44"], "la toma no subio los 44 kV")
    check(
        tapped.state["current_13"] < idle.state["current_13"] - 10.0,
        "subir la toma no alivio la salida de 13,2",
    )
    # Y la linea ni se entera: misma potencia, misma tension de 110, misma
    # intensidad. Un par de amperios de margen para el ruido de medida.
    check(
        abs(tapped.state["current"] - idle.state["current"]) < 5.0,
        f"la toma movio la intensidad de linea: "
        f"{idle.state['current']:.0f} → {tapped.state['current']:.0f} A",
    )
    print(
        f"  energia toma  +5 tomas: la salida baja de {idle.state['current_13']:.0f} a "
        f"{tapped.state['current_13']:.0f} A y la linea se queda en "
        f"{tapped.state['current']:.0f} A"
    )


def test_energy_shedding_relieves_the_transformer() -> None:
    """
    Contra el transformador solo hay una palanca: soltar carga.

    Se abre la salida de 44 kV —la mitad larga de la carga— y se mira lo que
    pasa: la linea se descarga de golpe, los 13,2 kV suben porque ya no
    comparten caida, y el aceite tarda sus minutos en enterarse.
    """
    plant = new_energy()
    run_for(plant, 120)
    before = dict(plant.state)

    plant.actuate("feeder_44", 0.0)
    run_for(plant, 10)
    shed = dict(plant.state)

    check(shed["current_44"] < 1.0, "la salida de 44 no se quedo sin intensidad")
    check(shed["current"] < before["current"] * 0.6, "soltar los 44 no descargo la linea")
    check(shed["voltage_13"] > before["voltage_13"], "soltar carga no levanto los 13,2 kV")
    check(shed["feeder_13"] >= 0.5, "abrir los 44 se llevo por delante los 13,2")

    run_for(plant, 300)
    check(
        plant.state["oil_temp"] < shed["oil_temp"] - 10.0,
        "el aceite no acuso el alivio ni en cinco minutos",
    )
    print(
        f"  energia carga soltar los 44 kV: linea {before['current']:.0f}→{shed['current']:.0f} A, "
        f"13,2 kV {before['voltage_13']:.2f}→{shed['voltage_13']:.2f} kV y el aceite "
        f"{shed['oil_temp']:.1f}→{plant.state['oil_temp']:.1f} °C a los 5 min"
    )


def test_energy_oil_is_slow() -> None:
    """
    El aceite tarda tres minutos: la consecuencia llega mucho despues.

    Se abre el interruptor —la intensidad cae a cero de golpe— y se mira
    cuanto tarda la temperatura en enterarse. Es lo mas dificil de operar de
    todo el sistema, y aqui lo hace la aritmetica.
    """
    plant = new_energy()
    plant.actuate("tap", 5.0)
    run_for(plant, 60)
    before = plant.state["oil_temp"]

    plant.actuate("breaker", 0.0)
    run_for(plant, 1)
    check(plant.state["current"] < 1.0, "la intensidad no cayo al abrir")

    run_for(plant, 30)
    after_30 = plant.state["oil_temp"]
    run_for(plant, 300)
    after_330 = plant.state["oil_temp"]

    moved_30 = before - after_30
    moved_330 = before - after_330
    check(moved_330 > moved_30 * 2, "el aceite no siguio bajando con el retardo termico")
    check(moved_30 < moved_330 * 0.4, f"a los 30 s ya habia bajado {moved_30:.1f} °C")
    print(
        f"  energia aceit interruptor abierto: I=0 al instante, pero el aceite baja "
        f"{moved_30:.1f} °C a los 30 s y {moved_330:.1f} °C a los 330 s (τ = 180 s)"
    )


def test_energy_disconnector_interlocked() -> None:
    """Abrir el seccionador con carga produciria un arco: esta enclavado."""
    plant = new_energy()
    plant.actuate("tap", 5.0)
    run_for(plant, 20)
    check(plant.state["current"] > 5.0, "no hay corriente para probar el enclavamiento")

    plant.actuate("disconnector", 0.0)
    run_for(plant, 2)
    check(plant.state["disconnector"] >= 0.5, "el seccionador se abrio con carga")
    check(plant.state["ds_blocked"] >= 0.5, "no se senalo el enclavamiento")

    # Con el interruptor abierto ya no hay corriente: entonces si abre.
    plant.actuate("breaker", 0.0)
    run_for(plant, 3)
    check(plant.state["disconnector"] < 0.5, "el seccionador no abrio sin carga")
    print("  energia secc. enclavado con carga; abre solo tras abrir el interruptor")


# --------------------------------------------------------------------------
# Los tres dominios comparten forma
# --------------------------------------------------------------------------


def test_every_domain_is_registered() -> None:
    check(len(MODELS) == 3, f"hay {len(MODELS)} dominios registrados")
    for domain, factory in MODELS.items():
        model = factory()
        check(model.domain == domain, f"{domain} declara {model.domain}")
        check(model.variables and model.actuators and model.alarms, f"{domain} incompleto")

        plant = ProcessInstance(model=model, seed=1)
        run_for(plant, 10)
        frame = plant.frame()
        check(len(frame.variables) == len(model.variables), f"{domain}: faltan variables")
        tags = {v.tag for v in frame.variables}
        check(len(tags) == len(frame.variables), f"{domain}: etiquetas ISA repetidas")
    print(f"  registro      {len(MODELS)} dominios, todos con etiquetas ISA unicas")


TESTS = [
    test_steady_state,
    test_throttling_couples,
    test_pump_trip_delay,
    test_alarm_deadband,
    test_backwash_clears_turbidity,
    test_pump_interlock_latches,
    test_determinism,
    test_frame_shape,
    test_gas_steady_state,
    test_gas_joule_thomson_needs_preheat,
    test_gas_slam_shut_latches,
    test_gas_odorant_divides_by_flow,
    test_gas_regulator_has_droop_and_does_not_hunt,
    test_gas_flow_is_choked,
    test_gas_reset_is_a_lever_not_a_switch,
    test_gas_shut_valve_stops_lying,
    test_energy_steady_state,
    test_energy_load_couples,
    test_energy_survives_the_peak_unattended,
    test_energy_51_curve_trips_and_latches,
    test_energy_reset_is_a_lever_not_a_switch,
    test_energy_tap_lowers_the_feeder_but_not_the_line,
    test_energy_shedding_relieves_the_transformer,
    test_energy_oil_is_slow,
    test_energy_disconnector_interlocked,
    test_every_domain_is_registered,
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
