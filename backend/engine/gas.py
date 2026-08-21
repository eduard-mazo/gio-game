"""
Dominio gas: estacion de regulacion y medida.

Una ERM baja el gas de la red de transporte (decenas de bar) a la de
distribucion (unos pocos), lo calienta, lo odoriza y lo mide. Las tres cosas
estan acopladas, y el operario tiene que sostener las tres a la vez.

Ecuaciones (dt = 0,2 s)
-----------------------
    carrera regulador  x_orden = x₀ + K_r · (P₂_cons − P₂)     banda proporcional
                       τ_r · dx/dt = x_orden − x               τ_r = 1,2 s
    caudal (flujo estrangulado, relacion critica r_c = 0,544)
                       y  = min(1, (P₁ − P₂) / (P₁·(1 − r_c)))
                       Q  = C_Q · x · P₁ · √y · (1 − SSV)
    presion de salida  dP₂/dt = (Q − Q_dem) / C_sal
    Joule-Thomson      T* = T_ent − μ_JT · (P₁ − P₂)          μ_JT = 0,5 °C/bar
                       carga = min(1, Q/Q_term):  sin caudal no hay
                       estrangulacion, y la linea se va al ambiente
                       τ_T · dT/dt = (T_amb + carga·(T* − T_amb)) − T   τ_T = 20 s
    precalentamiento   T_ent = T_amb + precalent · ΔT_max
    odorizacion        C* = k_od · tasa / Q                    mg/m³
                       τ_od · dC/dt = C* − C                   τ_od = 25 s
                       sin caudal el analizador ve lo que quedo en la linea
    seccionamiento     si P₂ > P_disp:  SSV ← 1  (ENCLAVADO)   P_disp = 4,8
                       rearme por FLANCO: hay que soltar la palanca

Matriz de acoplamiento
----------------------
    causa                    P₂       Q        T          C_od     SSV
    regulador abre           ↑ τ1,2s  ↑        ↑          ↓        dispara si P₂ > P_disp
    demanda baja             ↑ droop  ↓        ↑          ↑ τ25s   —
    demanda sube             ↓ droop  ↑        ↓          ↓ τ25s   —
    entrada P₁ sube          ↑        ↑        ↓ (JT)     ↓        —
    precalentador sube       —        —        ↑ τ20s     —        —
    seccionamiento           ↓ a 0    → 0      → ambiente  se queda  enclavado

Las tres lecciones del dominio
------------------------------
**La caida propia del regulador.** El piloto es proporcional, no integral:
sostiene la presion moviendo la carrera **en proporcion al error**, asi que
para pasar mas caudal necesita mas error. La salida cae unas decimas cuando
sube la demanda y sube cuando baja. Eso no es una averia: es la droop, y es
la razon por la que la presion de una ERM nunca esta clavada en la consigna.
Un regulador sin droop seria un integrador, y un integrador contra un
colector —que ya integra— oscila.

**El enfriamiento Joule-Thomson.** Cortar presion enfria el gas: medio grado
por bar. Con 40 bar a la entrada y 4 a la salida son 18 °C de caida, y por
eso una ERM real lleva precalentador. No se puede estrangular para salir de
una sobrepresion sin llevar el gas a la zona de formacion de hidratos.

**La odorizacion se divide por el caudal.** Si la demanda sube y la tasa de
odorante no la sigue, la concentracion cae. Es un fallo lento —tarda su
constante de mezcla en verse—, silencioso y con significado de seguridad: el
gas deja de olerse.
"""

from __future__ import annotations

from contracts import Domain

from .spec import ActuatorSpec, AlarmSpec, Inputs, State, VariableSpec, clamp, first_order


class GasStation:
    domain = Domain.gas
    name = "Estacion de regulacion y medida"

    # --- Red de entrada ----------------------------------------------------
    P_INLET = 40.0  # bar, red de transporte
    P_SETPOINT = 4.0  # bar, consigna de salida
    # Tope del piloto. Queda POR ENCIMA del punto de corte a proposito: en
    # una ERM real el margen de ajuste del regulador solape con el tarado de
    # la valvula de seguridad, y desajustar el piloto es la causa mas comun
    # de un cierre por sobrepresion. Con el tope por debajo, la SSV seria
    # decorado.
    P_SETPOINT_MAX = 5.0

    # --- Regulador ---------------------------------------------------------
    # Piloto proporcional. K_REG es la carrera por bar de error: con 1,2 la
    # valvula recorre todo su rango en 0,83 bar, que es una banda estrecha
    # pero estable contra un colector de 5000 (margen de fase ~40°).
    K_REG = 1.2
    X_BIAS = 0.467  # apertura de reposo: la que pasa la demanda nominal
    TAU_REG = 1.2
    C_Q = 150.0  # m³/h por bar de presion de entrada, a plena apertura
    R_CRIT = 0.544  # relacion critica del gas natural, (2/(k+1))^(k/(k-1))
    C_OUT = 5000.0  # capacidad del colector de salida

    # --- Demanda -----------------------------------------------------------
    DEMAND_BASE = 2800.0  # m³/h
    DEMAND_SWING = 900.0
    DEMAND_PERIOD = 240.0  # s

    # --- Termico -----------------------------------------------------------
    T_AMBIENT = 8.0
    PREHEAT_MAX = 32.0  # °C que anade el precalentador al 100 %
    MU_JT = 0.5  # °C por bar de caida
    TAU_TEMP = 20.0
    # Caudal a partir del cual el tramo esta «en servicio termico». Por
    # debajo no hay estrangulacion que enfrie: el gas parado se pone a la
    # temperatura de la intemperie, no a la que tendria expandiendose.
    Q_THERMAL = 400.0

    # --- Odorizacion -------------------------------------------------------
    # La tasa llega normalizada 0-1, no en porcentaje: con tasa 0,5 y el
    # caudal base (2800 m³/h) deben salir unos 12 mg/m³.
    K_ODOR = 67000.0
    Q_MIN_ODOR = 200.0
    TAU_ODOR = 25.0  # mezcla y transporte hasta el analizador

    # --- Seccionamiento de seguridad --------------------------------------
    # Enclavado: no repone al bajar la presion. Hay que llevar el regulador a
    # cero y rearmar, como una valvula de corte real. El rearme actua **por
    # flanco**: con la palanca sujeta no vuelve a rearmar sola, que es lo que
    # convierte un enclavamiento en un adorno.
    P_TRIP = 4.8
    P_RESET = 4.2

    variables = (
        VariableSpec("outlet_pressure", "PT-201", "Presion de salida", "bar", "analog", 0, 8, 2, 0.008),
        VariableSpec("inlet_pressure", "PT-200", "Presion de entrada", "bar", "analog", 0, 60, 1, 0.05),
        VariableSpec("flow", "FT-202", "Caudal", "m³/h", "analog", 0, 6000, 0, 12.0),
        VariableSpec("temperature", "TT-203", "Temperatura del gas", "°C", "analog", -20, 60, 1, 0.06),
        VariableSpec("odorant", "AT-204", "Concentracion de odorante", "mg/m³", "analog", 0, 40, 1, 0.05),
        VariableSpec("regulator", "PCV-201", "Apertura del regulador", "%", "analog", 0, 100, 0),
        VariableSpec("slam_shut", "SSV-201", "Valvula de corte", "", "digital", 0, 1, 0),
        VariableSpec("demand", "FQ-205", "Demanda de la red", "m³/h", "analog", 0, 6000, 0, 8.0),
        # --- Senalizacion de retorno de los mandos -------------------------
        # Un mando sin punto telemedido no se puede leer desde el centro de
        # control: la consola no sabria en que posicion esta y pintaria un
        # cero. Estas tres son la posicion de consigna tal y como la publica
        # el campo, y son las que cierran el lazo con el supervisor.
        VariableSpec("setpoint_fb", "PIC-201", "Consigna del regulador", "bar", "analog", 0, 5, 2),
        VariableSpec("preheat_fb", "TIC-203", "Demanda del precalentador", "%", "analog", 0, 100, 0),
        VariableSpec("odorant_fb", "FIC-204", "Tasa de odorante", "%", "analog", 0, 100, 0),
    )

    actuators = (
        # Escala del piloto: 0 a 5 bar. El aviso esta en 4,4 (alarma) y la
        # seguridad en 4,8 (corte). Que el mando llegue mas arriba que la
        # seguridad es lo que hace que la seguridad signifique algo.
        ActuatorSpec("setpoint", "PIC-201", "Consigna de presion", "analog", "bar", 0, 5.0, 0.1),
        ActuatorSpec("preheat", "TIC-203", "Precalentador", "analog", "%", 0, 100, 5),
        ActuatorSpec("odorant_rate", "FIC-204", "Tasa de odorante", "analog", "%", 0, 100, 5),
        ActuatorSpec("reset_ssv", "SSV-201-R", "Rearme del corte", "binary",
                     on_label="Rearmando", off_label="Rearmar SSV", momentary=True),
    )

    alarms = (
        AlarmSpec(
            "pressure_high", "PT-201", "Sobrepresion de salida", "outlet_pressure", "high",
            setpoint=4.4, deadband=0.15, on_delay=1.0, off_delay=2.0, priority="high",
        ),
        AlarmSpec(
            "pressure_low", "PT-201", "Presion de salida baja", "outlet_pressure", "low",
            setpoint=2.5, deadband=0.15, on_delay=3.0, off_delay=3.0, priority="high",
        ),
        AlarmSpec(
            # Riesgo de hidratos: el gas frio y humedo forma tapones.
            "temperature_low", "TT-203", "Temperatura de gas baja", "temperature", "low",
            setpoint=2.0, deadband=1.0, on_delay=15.0, off_delay=15.0, priority="high",
        ),
        AlarmSpec(
            # Retardo largo a proposito: vigila una deriva, no un transitorio.
            "odorant_low", "AT-204", "Odorizacion insuficiente", "odorant", "low",
            setpoint=8.0, deadband=1.0, on_delay=30.0, off_delay=30.0, priority="high",
        ),
    )

    def initial_state(self) -> State:
        return {
            "outlet_pressure": 4.0,
            "inlet_pressure": self.P_INLET,
            "flow": self.DEMAND_BASE,
            # En regimen: 8 °C de ambiente + 19,2 del precalentador al 60 %,
            # menos los 18 que se lleva la expansion de 40 a 4 bar.
            "temperature": 9.2,
            "odorant": 12.0,
            "regulator": self.X_BIAS,
            "slam_shut": 0.0,
            "demand": self.DEMAND_BASE,
            "setpoint_fb": self.P_SETPOINT,
            "preheat_fb": 0.6,
            "odorant_fb": 0.5,
            # La palanca de rearme, ya gastada: se arma al soltarla.
            "reset_used": 0.0,
            "elapsed": 0.0,
        }

    def initial_inputs(self) -> Inputs:
        return {
            "setpoint": self.P_SETPOINT / self.P_SETPOINT_MAX,
            "preheat": 0.6,
            "odorant_rate": 0.5,
            "reset_ssv": 0.0,
        }

    def step(self, state: State, inputs: Inputs, dt: float) -> State:
        elapsed = state["elapsed"] + dt

        # --- Demanda de la red ------------------------------------------
        # Perfil lento y determinista: da algo a lo que reaccionar sin
        # introducir aleatoriedad que rompa la repetibilidad.
        phase = 2.0 * 3.141592653589793 * elapsed / self.DEMAND_PERIOD
        demand = self.DEMAND_BASE + self.DEMAND_SWING * _sin(phase)
        # Y encima, el barrio: las acometidas con medida avanzada. Entra en
        # m³/h y es lo REAL, fugas incluidas — el regulador no distingue el
        # gas que alguien quema del que se escapa por una junta, y esa es
        # exactamente la razon por la que hay que buscarlo en el balance y no
        # en el caudalimetro.
        demand += max(0.0, inputs.get("homes", 0.0))

        setpoint = clamp(inputs.get("setpoint", 0.8), 0.0, 1.0) * self.P_SETPOINT_MAX
        preheat = clamp(inputs.get("preheat", 0.6), 0.0, 1.0)
        odorant_rate = clamp(inputs.get("odorant_rate", 0.5), 0.0, 1.0)

        pressure = state["outlet_pressure"]
        inlet = state["inlet_pressure"]

        # --- Seccionamiento de seguridad ----------------------------------
        # El rearme es una palanca, no un interruptor: rearma una vez por
        # pulsacion. Sujetarla no vuelve a rearmar, asi que un corte no se
        # puede «anular» dejando el mando puesto. Sin esto el enclavamiento
        # reenganchaba solo en cuanto la presion bajaba del punto de reposicion.
        reset_held = inputs.get("reset_ssv", 0.0) >= 0.5
        reset_used = state.get("reset_used", 0.0) >= 0.5 and reset_held

        slam = state["slam_shut"] >= 0.5
        if pressure > self.P_TRIP:
            slam = True
        elif slam and reset_held and not reset_used and pressure < self.P_RESET:
            slam = False
            reset_used = True

        # --- Regulador ----------------------------------------------------
        # Piloto PROPORCIONAL sobre una apertura de reposo. La carrera es
        # funcion del error, no su acumulado: eso le da caida propia (droop) y
        # es lo que mantiene estable el lazo contra un colector, que ya es un
        # integrador. Acumular la carrera —como se hacia antes— convertia el
        # conjunto en un doble integrador: oscilaba en reposo y con un escalon
        # de consigna se pasaba, disparaba el corte y no volvia.
        travel_target = clamp(self.X_BIAS + self.K_REG * (setpoint - pressure), 0.0, 1.0)
        travel = first_order(state["regulator"], travel_target, self.TAU_REG, dt)

        # --- Caudal: regimen critico --------------------------------------
        # Con 40 bar a la entrada y 4 a la salida la relacion esta muy por
        # debajo de la critica: el flujo esta ESTRANGULADO y no depende de la
        # presion de salida. Por eso el regulador tiene autoridad plena y por
        # eso una perturbacion aguas abajo no se ve en el caudal.
        span = inlet * (1.0 - self.R_CRIT)
        expansion = clamp((inlet - pressure) / span, 0.0, 1.0) if span > 0 else 0.0
        flow = 0.0 if slam else self.C_Q * travel * inlet * expansion**0.5

        # --- Presion de salida ---------------------------------------------
        pressure += (flow - demand) / self.C_OUT * dt
        pressure = clamp(pressure, 0.0, 8.0)

        # --- Termico: Joule-Thomson contra el precalentador ----------------
        # Sin caudal no hay expansion: el JT es una consecuencia de estrangular,
        # no un estado del gas. Con la valvula cerrada la linea se pone a la
        # temperatura de la intemperie.
        inlet_temp = self.T_AMBIENT + preheat * self.PREHEAT_MAX
        expanded = inlet_temp - self.MU_JT * max(0.0, inlet - pressure)
        duty = clamp(flow / self.Q_THERMAL, 0.0, 1.0)
        temp_target = self.T_AMBIENT + duty * (expanded - self.T_AMBIENT)
        temperature = first_order(state["temperature"], temp_target, self.TAU_TEMP, dt)

        # --- Odorizacion: la tasa se reparte entre el caudal ---------------
        # Con una constante de mezcla, que es lo que la convierte en la deriva
        # lenta que dice el enunciado. Sin caudal no se inyecta nada y el
        # analizador sigue viendo lo que quedo en la conduccion: marcar fondo
        # de escala con la valvula cerrada era el peor de los dos errores.
        if flow > self.Q_MIN_ODOR:
            injected = self.K_ODOR * odorant_rate / flow
            odorant = first_order(state["odorant"], injected, self.TAU_ODOR, dt)
        else:
            odorant = state["odorant"]

        return {
            "outlet_pressure": pressure,
            "inlet_pressure": clamp(inlet, 0.0, 60.0),
            "flow": clamp(flow, 0.0, 6000.0),
            "temperature": clamp(temperature, -20.0, 60.0),
            "odorant": clamp(odorant, 0.0, 40.0),
            "regulator": travel,
            "slam_shut": 1.0 if slam else 0.0,
            "demand": demand,
            # Senalizacion de retorno: lo que el campo publica de sus mandos.
            "setpoint_fb": setpoint,
            "preheat_fb": preheat,
            "odorant_fb": odorant_rate,
            "reset_used": 1.0 if reset_used else 0.0,
            "elapsed": elapsed,
        }


def _sin(x: float) -> float:
    import math

    return math.sin(x)
