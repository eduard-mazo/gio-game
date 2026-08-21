"""
Dominio energia: subestacion de transformacion 110/44/13,2 kV.

Una linea de 110 kV entra por su celda —seccionador, interruptor y
proteccion de sobreintensidad—, alimenta la barra de 110 y de ahi cuelga un
transformador de tres devanados de 40 MVA que reparte a dos barras: 44 kV y
13,2 kV, cada una con su salida y su interruptor.

Es el dominio con las constantes de tiempo mas dispares: la tension responde
en decimas de segundo y el aceite del transformador tarda **tres minutos**.

Por que tres devanados y no dos transformadores
-----------------------------------------------
Porque el cambiador de tap es **uno solo**, y esa es la leccion. Subir
taps para levantar los 13,2 kV levanta tambien los 44: no se puede regular
una salida sin mover la otra. En una subestacion real esa es la conversacion
de todas las tardes de verano, y con dos transformadores independientes no
existiria.

Ecuaciones (dt = 0,2 s)
-----------------------
    demanda de cada salida  S_i = base_i + oscilacion_i(t)   (potencia constante)
    potencia total          S   = S_44 + S_13
    intensidad de linea     I   = S / (√3 · V_110)
    tension de barra 110    V*  = V_red − √3·I·(R·cosφ + X·senφ)
                            τ_V · dV/dt = V* − V             τ_V = 0,1 s
    tension de cada salida  V_i* = V_110 · r_i · (1 + n·Δ_tap) − caida_i
    aceite (IEC 60076-7)
                            K  = S / S_nom
                            θ* = θ_amb + Δθ_nom · ((1 + R·K²)/(1 + R))^x
                            τ_θ · dθ/dt = θ* − θ             τ_θ = 180 s
    51 tiempo inverso (curva normal inversa IEC), en la salida de 13,2
                            t_disp = 0,14 · TMS / ((I_13/I_s)^0,02 − 1)
                            integra dt/t_disp; al llegar a 1 dispara CB-131 y enclava (86)
    cambiador de tap        n ← n ± 1 cada 5 s, n ∈ [−8, +8], ±1,25 % por tap

Matriz de acoplamiento
----------------------
    causa                V_110   V_44 / V_13   I_110   I_13   θ_aceite   Proteccion
    carga sube           ↓       ↓             ↑       ↑      ↑ τ180s    51 integra
    subir tap            —       ↑ las dos     —       ↓      —          alivia la 51
    bajar tap            —       ↓ las dos     —       ↑      —          aprieta la 51
    abrir CB-401         ↑ poco  13,2 sube     ↓ mucho —      ↓ lento    alivia el 49
    abrir CB-301         → red   0 las dos     0       0      ↓ lento    todo muerto
    ambiente sube        —       —             —       —      ↑          se acerca la alarma

Las cuatro lecciones del dominio
--------------------------------
**La curva, no el umbral.** La 51 no es un limite con temporizador fijo: una
sobrecarga fuerte dispara en menos de un segundo y una marginal tarda un
minuto. Se lee la curva, no el numero.

**La consecuencia llega tarde.** El aceite tiene τ = 180 s. Lo que se hace
ahora se ve dentro de tres minutos, y para entonces ya se ha hecho otra
cosa.

**La carga es de potencia constante.** Subir el tap sube la tension de la
salida y, a potencia constante, **baja** su intensidad — que es la palanca
contra la 51 de la salida. Con carga de impedancia constante seria al reves.

**Cada sobrecarga tiene su palanca, y no son la misma.** El tap alivia la
*salida*: sube V_13, baja I_13 y la 51 deja de acumular. Pero no alivia el
*transformador*: los MVA que atraviesan el nucleo son los mismos con el tap
arriba que abajo, asi que contra el 49 y contra el aceite solo hay una cosa
que hacer — soltar carga, abriendo CB-401. Confundir las dos palancas es el
error caracteristico de esta subestacion.

**Un cambiador para dos salidas.** El tap no distingue barras. Cuando los
13,2 kV se hunden y los 44 estan altos, subir taps arregla una salida y
empeora la otra.
"""

from __future__ import annotations

import math

from contracts import Domain

from .spec import ActuatorSpec, AlarmSpec, Inputs, State, VariableSpec, clamp, first_order

SQRT3 = 3.0**0.5


class Substation:
    domain = Domain.energy
    name = "Subestacion 110/44/13,2 kV"

    # --- Red y linea de 110 kV ---------------------------------------------
    V_GRID = 110.0  # kV en el punto de entrega
    R_LINE = 2.0  # ohmios de la linea de 110
    X_LINE = 8.0
    TAU_VOLTAGE = 0.1

    # --- Transformador de tres devanados -----------------------------------
    S_RATED = 40.0  # MVA
    # Relacion EN VACIO, deliberadamente por encima de la nominal: un
    # transformador de distribucion se pide asi para que, con la caida de
    # plena carga descontada, la barra quede en su tension y no un 3 % por
    # debajo. Con la relacion nominal justa, la alarma de minima tension
    # sonaba en regimen normal, que es la forma mas rapida de ensenar a un
    # operario a ignorar las alarmas.
    RATIO_44 = 45.6 / 110.0
    RATIO_13 = 13.7 / 110.0
    # Intensidad nominal del lado de 110, que es donde vigila la 51.
    I_RATED = S_RATED / (SQRT3 * V_GRID)  # kA

    # --- Salidas ------------------------------------------------------------
    R_44, X_44 = 0.6, 1.2  # ohmios de la salida de 44
    R_13, X_13 = 0.10, 0.20  # ohmios de la salida de 13,2
    COS_PHI = 0.9

    # --- Cambiador de tap (OLTC) --------------------------------------------
    # Unico para los dos secundarios: es la limitacion que da caracter al
    # dominio, no una simplificacion.
    TAP_STEP = 0.0125  # 1,25 % por tap
    TAP_MIN, TAP_MAX = -8, 8
    TAP_SECONDS = 5.0

    # --- Carga de cada salida -----------------------------------------------
    # La punta conjunta se pasa un poco del arranque de la 51: la
    # subestacion no se muere sola, pero exige subir taps o soltar la
    # salida de 44 antes de que la curva acumule. Es el reto del dominio.
    LOAD_44, SWING_44, PERIOD_44 = 26.5, 5.2, 300.0
    LOAD_13, SWING_13, PERIOD_13 = 12.2, 3.0, 420.0

    # --- Termico del aceite (IEC 60076-7) ----------------------------------
    THETA_AMBIENT = 25.0
    DELTA_THETA_RATED = 45.0
    LOSS_RATIO = 5.0
    OIL_EXPONENT = 0.8
    TAU_OIL = 180.0

    # --- Proteccion 51 de la salida de 13,2 kV ------------------------------
    # Va en la salida, no en la linea: es donde el cambiador de tap tiene
    # autoridad. Una 51 puesta en el lado de 110 seria inmune a la unica
    # maniobra fina que tiene el operario, porque los MVA que cruzan el
    # transformador no cambian con el tap.
    S_FEEDER_13 = 14.5  # MVA nominales de la salida
    I_RATED_13 = S_FEEDER_13 / (SQRT3 * 13.2)  # kA
    PICKUP = 1.10  # veces la intensidad nominal de la salida
    TMS = 0.5

    variables = (
        # Lado de 110: la celda de linea.
        VariableSpec("voltage", "VT-301", "Tension de barra 110 kV", "kV", "analog", 90, 125, 2, 0.03),
        VariableSpec("current", "CT-302", "Intensidad de linea", "A", "analog", 0, 400, 0, 0.5),
        VariableSpec("power", "PT-303", "Potencia activa total", "MW", "analog", 0, 45, 1, 0.06),
        VariableSpec("reactive", "QT-304", "Potencia reactiva total", "MVAr", "analog", 0, 25, 1, 0.05),
        VariableSpec("oil_temp", "TT-305", "Temperatura del aceite", "°C", "analog", 0, 130, 1, 0.08),
        VariableSpec("tap", "TC-306", "Posicion de tap", "", "analog", -8, 8, 0),
        # Salida de 44 kV.
        VariableSpec("voltage_44", "VT-401", "Tension de barra 44 kV", "kV", "analog", 36, 50, 2, 0.015),
        VariableSpec("current_44", "CT-402", "Intensidad de salida 44 kV", "A", "analog", 0, 700, 0, 0.8),
        VariableSpec("power_44", "PT-403", "Potencia de salida 44 kV", "MW", "analog", 0, 35, 1, 0.05),
        # Salida de 13,2 kV.
        VariableSpec("voltage_13", "VT-131", "Tension de barra 13,2 kV", "kV", "analog", 10.5, 15.0, 2, 0.008),
        VariableSpec("current_13", "CT-132", "Intensidad de salida 13,2 kV", "A", "analog", 0, 900, 0, 1.1),
        VariableSpec("power_13", "PT-133", "Potencia de salida 13,2 kV", "MW", "analog", 0, 18, 1, 0.04),
        # Maniobra y enclavamientos.
        VariableSpec("breaker", "CB-301", "Interruptor de linea cerrado", "", "digital", 0, 1, 0),
        VariableSpec("disconnector", "DS-301", "Seccionador de linea cerrado", "", "digital", 0, 1, 0),
        VariableSpec("feeder_44", "CB-401", "Interruptor de 44 kV cerrado", "", "digital", 0, 1, 0),
        VariableSpec("feeder_13", "CB-131", "Interruptor de 13,2 kV cerrado", "", "digital", 0, 1, 0),
        VariableSpec("lockout", "CB-131-86", "Bloqueo de la 51 de 13,2 kV", "", "digital", 0, 1, 0),
        VariableSpec("ds_blocked", "DS-301-I", "Seccionador enclavado", "", "digital", 0, 1, 0),
    )

    actuators = (
        ActuatorSpec("breaker", "CB-301", "Interruptor de linea 110 kV", "binary",
                     on_label="Cerrado", off_label="Abierto"),
        ActuatorSpec("disconnector", "DS-301", "Seccionador de linea 110 kV", "binary",
                     on_label="Cerrado", off_label="Abierto"),
        ActuatorSpec("tap", "TC-306", "Cambiador de tap (OLTC)", "analog", "", -8, 8, 1),
        ActuatorSpec("feeder_44", "CB-401", "Interruptor de salida 44 kV", "binary",
                     on_label="Cerrado", off_label="Abierto"),
        ActuatorSpec("feeder_13", "CB-131", "Interruptor de salida 13,2 kV", "binary",
                     on_label="Cerrado", off_label="Abierto"),
        ActuatorSpec("reset_lockout", "CB-131-R", "Rearme del bloqueo (86)", "binary",
                     on_label="Rearmando", off_label="Rearmar 86", momentary=True),
    )

    alarms = (
        AlarmSpec(
            # La barra que primero se entera de una punta es la de 13,2: es
            # la que tiene la carga mas cerca y la que menos margen deja.
            "undervoltage", "VT-131", "Tension baja en 13,2 kV (27)", "voltage_13", "low",
            setpoint=12.20, deadband=0.15, on_delay=2.0, off_delay=2.0, priority="high",
        ),
        AlarmSpec(
            # 49: sobrecarga del transformador. Es aviso, no disparo — el
            # aceite tiene la ultima palabra y tarda tres minutos en decirla.
            "overload", "CT-302", "Sobrecarga del transformador (49)", "current", "high",
            setpoint=235.0, deadband=8.0, on_delay=5.0, off_delay=10.0, priority="medium",
        ),
        AlarmSpec(
            # Justo por debajo del arranque de la 51 (697 A): es el aviso de
            # que la curva esta a punto de empezar a acumular. La punta normal
            # llega a 664 A, asi que esto no suena si nadie baja taps.
            "feeder_overcurrent", "CT-132", "Sobreintensidad en salida 13,2 kV (51)",
            "current_13", "high",
            setpoint=680.0, deadband=15.0, on_delay=2.0, off_delay=5.0, priority="high",
        ),
        AlarmSpec(
            # Retardo de 60 s acorde a una constante termica de 180 s:
            # cualquier cosa mas rapida seria ruido.
            "oil_high", "TT-305", "Temperatura de aceite alta", "oil_temp", "high",
            setpoint=85.0, deadband=3.0, on_delay=60.0, off_delay=60.0, priority="medium",
        ),
        AlarmSpec(
            "oil_trip", "TT-305", "Disparo por temperatura de aceite", "oil_temp", "high",
            setpoint=105.0, deadband=3.0, on_delay=10.0, off_delay=60.0, priority="high",
        ),
    )

    def initial_state(self) -> State:
        return {
            "voltage": 108.2,
            "current": 205.0,
            "power": 34.2,
            "reactive": 16.6,
            "oil_temp": 68.0,
            "tap": 0.0,
            "voltage_44": 43.0,
            "current_44": 350.0,
            "power_44": 23.4,
            "voltage_13": 12.85,
            "current_13": 540.0,
            "power_13": 10.8,
            "breaker": 1.0,
            "disconnector": 1.0,
            "feeder_44": 1.0,
            "feeder_13": 1.0,
            "lockout": 0.0,
            "ds_blocked": 0.0,
            "elapsed": 0.0,
            "trip_integral": 0.0,
            "tap_timer": 0.0,
            # La palanca de rearme, ya gastada: se arma al soltarla.
            "reset_used": 0.0,
        }

    def initial_inputs(self) -> Inputs:
        return {
            "breaker": 1.0,
            "disconnector": 1.0,
            # El actuador analogico llega normalizado 0-1 sobre el rango
            # -8..+8, asi que el centro (tap 0) es 0,5.
            "tap": 0.5,
            "feeder_44": 1.0,
            "feeder_13": 1.0,
            "reset_lockout": 0.0,
        }

    def step(self, state: State, inputs: Inputs, dt: float) -> State:
        elapsed = state["elapsed"] + dt
        sin_phi = math.sin(math.acos(self.COS_PHI))

        breaker_cmd = inputs.get("breaker", 1.0) >= 0.5
        ds_cmd = inputs.get("disconnector", 1.0) >= 0.5
        feeder_44 = inputs.get("feeder_44", 1.0) >= 0.5
        feeder_13 = inputs.get("feeder_13", 1.0) >= 0.5
        reset_held = inputs.get("reset_lockout", 0.0) >= 0.5
        # La palanca de rearme rearma UNA VEZ por pulsacion. Dejarla puesta
        # anulaba el bloqueo: la 51 disparaba, el 86 se caia en el mismo
        # tick y el interruptor volvia a cerrar solo, una y otra vez (24
        # reenganches en 900 s). Un enclavamiento que se puede sujetar no es
        # un enclavamiento.
        reset_used = state.get("reset_used", 0.0) >= 0.5 and reset_held
        tap_cmd = clamp(inputs.get("tap", 0.5), 0.0, 1.0) * 16.0 - 8.0

        # --- Bloqueo de proteccion (86) -----------------------------------
        lockout = state["lockout"] >= 0.5
        if lockout and reset_held and not reset_used:
            lockout = False
            reset_used = True

        # El 86 enclava la SALIDA de 13,2, que es lo que dispara la 51. El
        # interruptor de linea no lo bloquea nadie: quien lo abre y lo cierra
        # es el operario.
        breaker = breaker_cmd
        feeder_13 = feeder_13 and not lockout

        # --- Seccionador: enclavado con carga ------------------------------
        # Abrir un seccionador con corriente produce un arco. El
        # enclavamiento lo impide, y se le dice al operario por que.
        ds_blocked = (not ds_cmd) and breaker and state["current"] > 5.0
        disconnector = state["disconnector"] >= 0.5 if ds_blocked else ds_cmd
        if not disconnector:
            breaker = False

        live = breaker and disconnector

        # --- Cambiador de tap: un tap cada cinco segundos -----------------
        tap = state["tap"]
        tap_timer = state["tap_timer"] + dt
        if tap_timer >= self.TAP_SECONDS and abs(tap_cmd - tap) >= 0.5:
            tap += 1.0 if tap_cmd > tap else -1.0
            tap = clamp(tap, float(self.TAP_MIN), float(self.TAP_MAX))
            tap_timer = 0.0

        # --- Demanda de cada salida: potencia constante -------------------
        # Dos perfiles de periodo distinto, que es lo que hace que la punta
        # conjunta no caiga siempre en el mismo sitio.
        demand_44 = self.LOAD_44 + self.SWING_44 * math.sin(
            2.0 * math.pi * elapsed / self.PERIOD_44
        )
        demand_13 = self.LOAD_13 + self.SWING_13 * math.sin(
            2.0 * math.pi * elapsed / self.PERIOD_13
        )
        # El barrio cuelga del alimentador de 13,2 kV, que es donde estan las
        # acometidas de baja. Llega en MVA y es lo REAL: que un medidor
        # cuente de menos no le ahorra un amperio al transformador.
        #
        # Se suma en vez de sustituir a la curva a proposito. La curva es el
        # resto del circuito —lo rural, lo que no tiene medida avanzada— y
        # esta ajustada para que el alimentador quede JUSTO por debajo del
        # arranque de la 51 en su punta. Basta un conjunto residencial
        # encendido del todo para pasarla, y esa es toda la leccion: la
        # sobrecarga no la trae la planta, la trae la gente.
        demand_13 += max(0.0, inputs.get("homes", 0.0))
        s44 = demand_44 if (live and feeder_44) else 0.0
        s13 = demand_13 if (live and feeder_13) else 0.0
        total = s44 + s13

        # --- Electrico ------------------------------------------------------
        # La intensidad se calcula con la tension del paso anterior: evita el
        # lazo algebraico y con τ = 0,1 s el error es despreciable.
        voltage = state["voltage"]
        if live:
            current_ka = total / (SQRT3 * max(voltage, 1.0))
            drop = SQRT3 * current_ka * (self.R_LINE * self.COS_PHI + self.X_LINE * sin_phi)
            voltage_target = self.V_GRID - drop
        else:
            current_ka = 0.0
            voltage_target = self.V_GRID

        voltage = first_order(voltage, voltage_target, self.TAU_VOLTAGE, dt)
        current_a = current_ka * 1000.0

        # Un solo cambiador para los dos secundarios: el tap los mueve a la
        # vez, para bien y para mal.
        ratio = 1.0 + tap * self.TAP_STEP
        v44 = state["voltage_44"]
        v13 = state["voltage_13"]

        if live:
            i44_ka = s44 / (SQRT3 * max(v44, 1.0)) if s44 > 0 else 0.0
            i13_ka = s13 / (SQRT3 * max(v13, 1.0)) if s13 > 0 else 0.0
            v44_target = voltage * self.RATIO_44 * ratio - SQRT3 * i44_ka * (
                self.R_44 * self.COS_PHI + self.X_44 * sin_phi
            )
            v13_target = voltage * self.RATIO_13 * ratio - SQRT3 * i13_ka * (
                self.R_13 * self.COS_PHI + self.X_13 * sin_phi
            )
        else:
            i44_ka = i13_ka = 0.0
            v44_target = v13_target = 0.0

        v44 = first_order(v44, v44_target, self.TAU_VOLTAGE, dt)
        v13 = first_order(v13, v13_target, self.TAU_VOLTAGE, dt)

        # --- Proteccion 51 de la salida, curva normal inversa IEC ---------
        # Se integra dt/t_disparo en vez de usar un temporizador fijo: asi
        # una corriente variable acumula como acumularia en un rele real.
        integral = state["trip_integral"]
        i13_a = i13_ka * 1000.0
        pickup = self.PICKUP * self.I_RATED_13 * 1000.0
        if feeder_13 and i13_a > pickup:
            ratio_i = i13_a / pickup
            trip_time = 0.14 * self.TMS / (ratio_i**0.02 - 1.0)
            integral += dt / max(trip_time, 0.05)
            if integral >= 1.0:
                # Dispara la salida y la enclava. La linea y los 44 kV siguen
                # en servicio: un disparo de salida no deja la subestacion a
                # oscuras, y distinguir las dos cosas es media guardia.
                feeder_13 = False
                lockout = True
                integral = 0.0
                i13_ka = 0.0
                s13 = 0.0
                total = s44
                v13 = voltage * self.RATIO_13 * ratio
        else:
            # Reposicion progresiva, no instantanea.
            integral = max(0.0, integral - dt / 30.0)

        # --- Aceite: modelo exponencial IEC 60076-7 -----------------------
        # Carga el transformador entero, no una salida: las dos comparten
        # nucleo y las dos calientan el mismo aceite.
        k = total / self.S_RATED
        oil_target = self.THETA_AMBIENT + self.DELTA_THETA_RATED * (
            (1.0 + self.LOSS_RATIO * k * k) / (1.0 + self.LOSS_RATIO)
        ) ** self.OIL_EXPONENT
        oil = first_order(state["oil_temp"], oil_target, self.TAU_OIL, dt)

        return {
            "voltage": clamp(voltage, 0.0, 130.0),
            "current": clamp(current_a, 0.0, 400.0),
            "power": clamp(total * self.COS_PHI, 0.0, 45.0),
            "reactive": clamp(total * sin_phi, 0.0, 25.0),
            "oil_temp": clamp(oil, 0.0, 130.0),
            "tap": tap,
            "voltage_44": clamp(v44, 0.0, 52.0),
            "current_44": clamp(i44_ka * 1000.0, 0.0, 700.0),
            "power_44": clamp(s44 * self.COS_PHI, 0.0, 35.0),
            "voltage_13": clamp(v13, 0.0, 16.0),
            "current_13": clamp(i13_ka * 1000.0, 0.0, 900.0),
            "power_13": clamp(s13 * self.COS_PHI, 0.0, 18.0),
            "breaker": 1.0 if breaker else 0.0,
            "disconnector": 1.0 if disconnector else 0.0,
            "feeder_44": 1.0 if feeder_44 and live else 0.0,
            "feeder_13": 1.0 if feeder_13 and live else 0.0,
            "lockout": 1.0 if lockout else 0.0,
            "ds_blocked": 1.0 if ds_blocked else 0.0,
            "elapsed": elapsed,
            "trip_integral": integral,
            "tap_timer": tap_timer,
            "reset_used": 1.0 if reset_used else 0.0,
        }
