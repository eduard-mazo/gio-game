"""
Dominio agua: planta potabilizadora pequena.

Las variables NO son paseos aleatorios independientes: se influyen entre si
por relaciones fisicas explicitas. Estrangular la valvula sube la presion
aguas arriba y baja el caudal; con menos caudal, el mismo calor aportado se
reparte entre menos agua y la temperatura sube. Parar la bomba hunde presion
y caudal a la vez, y la alarma de baja presion salta **tres segundos
despues**, no en el acto.

Ecuaciones (dt = 0,2 s)
-----------------------
    carrera valvula   τ_x · dx/dt = x_orden − x                τ_x = 1,5 s
    altura de bomba   H   = u_p · (H₀ − k_p · Q²)
    resistencia       R_v = R_min / max(x, 0,02)²              estrangular ⇒ R ↑
    caudal objetivo   Q*  = √( max(0, P − P_bajo) / R_v )
    caudal            τ_Q · dQ/dt = Q* − Q                     τ_Q = 1,5 s
    presion objetivo  P*  = H − k_linea · Q²
    presion           τ_P · dP/dt = P* − P                     τ_P = 2,0 s
    nivel             dL/dt = (Q_ent − Q − b·Q_lav) · 100/(3600·V)
    temperatura       T*  = T_amb + K_cal / max(Q, Q_min)      poco caudal ⇒ T ↑
                      τ_T · dT/dt = T* − T                     τ_T = 30 s
    turbidez          dN/dt = a·(Q/Q_nom)² + c·(Q/Q_nom) − b·k_lav·N

Matriz de acoplamiento
----------------------
    causa                  P        Q        L      T          N
    valvula cierra         ↑ τ2s    ↓ τ1,5s  ↑      ↑ τ30s     ↓
    bomba para             ↓↓       ↓↓       ↑      ↑          ↓
    demanda sube           ↓        ↑        ↓      ↓          ↑
    lavado a contra        ↓        ↓ salida ↓      —          ↓↓

El termino de temperatura divide el calor aportado entre el caudal, asi que
la subida al estrangular es una consecuencia de la fisica y no un efecto
guionizado.
"""

from __future__ import annotations

from contracts import Domain

from .spec import ActuatorSpec, AlarmSpec, Inputs, State, VariableSpec, clamp, first_order


class WaterPlant:
    domain = Domain.water
    name = "Planta potabilizadora"

    # --- Constantes hidraulicas -------------------------------------------
    H0 = 6.5  # altura a caudal cero, bar
    K_PUMP = 0.00022  # caida de la curva de la bomba
    R_MIN = 0.00030  # resistencia de la valvula abierta del todo
    K_LINE = 0.00009  # perdida de carga de la linea
    P_DOWN = 1.0  # presion NOMINAL del colector aguas abajo, bar

    # --- Red de distribucion ------------------------------------------------
    # Lo que hay detras del colector: el pueblo. `Q_TOWN` es la demanda que
    # sostiene la red a su presion nominal, y las acometidas con medida
    # avanzada se suman a ella. La presion de red es lo unico de esta planta
    # que el usuario nota desde su casa, y por eso es una variable y no un
    # numero interno: es la queja que entra por telefono.
    Q_TOWN = 95.0  # m³/h a P_DOWN. Con esta demanda la red queda en 1,0 bar
    TAU_NET = 8.0
    P_NET_MAX = 1.4  # tope: producir de mas no presuriza la red sin limite
    P_NET_MIN = 0.15

    TAU_VALVE = 1.5
    TAU_FLOW = 1.5
    TAU_PRESSURE = 2.0
    TAU_TEMP = 30.0

    # --- Deposito ----------------------------------------------------------
    TANK_VOLUME = 12.0  # m³
    FEED_FLOW = 62.0  # m³/h de agua bruta
    BACKWASH_FLOW = 25.0  # m³/h extra durante el lavado

    # --- Termico -----------------------------------------------------------
    T_AMBIENT = 12.0
    K_HEAT = 450.0  # aporte de calor, °C·m³/h
    Q_MIN_HEAT = 8.0  # evita dividir por cero con la bomba parada

    # --- Turbidez ----------------------------------------------------------
    N_FLOW = 0.006  # arrastre del lecho, proporcional a (Q/Q_nom)²
    Q_NOM = 90.0
    # Ensuciamiento del lecho. Va con el caudal que lo atraviesa, no con
    # el reloj: con la bomba parada no entra agua al filtro y no hay nada
    # que ensuciar. Antes seguia subiendo con el caudal a cero.
    N_FOULING = 0.0015
    K_BACKWASH = 0.35  # eficacia del lavado

    # --- Enclavamiento de la bomba ----------------------------------------
    # Marcha en seco: por debajo de este nivel la bomba se para sola y queda
    # enclavada. No se repone al subir el nivel: hay que llevar la orden a
    # parada y volver a arrancar, como un rele de bloqueo real.
    LEVEL_INTERLOCK = 8.0
    LEVEL_RESET = 12.0

    variables = (
        VariableSpec("pressure", "PT-102", "Presion de impulsion", "bar", "analog", 0, 8, 2, 0.012),
        VariableSpec("flow", "FT-101", "Caudal tratado", "m³/h", "analog", 0, 130, 1, 0.35),
        VariableSpec("level", "LT-104", "Nivel del deposito", "%", "analog", 0, 100, 1, 0.08),
        VariableSpec("temperature", "TT-103", "Temperatura de linea", "°C", "analog", 0, 70, 1, 0.05),
        VariableSpec("turbidity", "AT-105", "Turbidez", "NTU", "analog", 0, 20, 2, 0.015),
        VariableSpec("network_pressure", "PT-106", "Presion de red", "bar", "analog", 0, 3, 2, 0.008),
        VariableSpec("pump_feedback", "PMP-01", "Bomba en marcha", "", "digital", 0, 1, 0),
        VariableSpec("pump_lockout", "PMP-01-86", "Bloqueo de la bomba", "", "digital", 0, 1, 0),
        VariableSpec("valve_position", "FCV-101", "Posicion de valvula", "%", "analog", 0, 100, 0),
        VariableSpec("backwash_active", "BW-01", "Lavado a contracorriente", "", "digital", 0, 1, 0),
    )

    actuators = (
        ActuatorSpec("pump_run", "PMP-01", "Bomba de impulsion", "binary",
                     on_label="En marcha", off_label="Parada"),
        ActuatorSpec("valve_position", "FCV-101", "Valvula de regulacion", "analog", "%", 0, 100, 5),
        ActuatorSpec("backwash", "BW-01", "Lavado a contracorriente", "binary",
                     on_label="Lavando", off_label="Detenido"),
    )

    alarms = (
        AlarmSpec(
            "pressure_low", "PT-102", "Presion baja", "pressure", "low",
            setpoint=1.5, deadband=0.1, on_delay=3.0, off_delay=2.0, priority="high",
        ),
        AlarmSpec(
            "level_low", "LT-104", "Nivel bajo", "level", "low",
            setpoint=15.0, deadband=3.0, on_delay=5.0, off_delay=5.0, priority="high",
        ),
        AlarmSpec(
            "level_high", "LT-104", "Nivel alto", "level", "high",
            setpoint=90.0, deadband=3.0, on_delay=5.0, off_delay=5.0, priority="medium",
        ),
        AlarmSpec(
            # La unica alarma de esta planta que no la levanta la planta:
            # la levanta la calle. Salta cuando la red no da para lo que el
            # barrio esta pidiendo, y se arregla produciendo mas o pidiendo
            # menos — nunca tocando el instrumento.
            "network_low", "PT-106", "Presion de red baja", "network_pressure", "low",
            setpoint=0.55, deadband=0.08, on_delay=8.0, off_delay=8.0, priority="high",
        ),
        AlarmSpec(
            "turbidity_high", "AT-105", "Turbidez alta", "turbidity", "high",
            setpoint=5.0, deadband=0.5, on_delay=10.0, off_delay=10.0, priority="high",
        ),
        AlarmSpec(
            "temperature_high", "TT-103", "Temperatura alta", "temperature", "high",
            setpoint=45.0, deadband=2.0, on_delay=15.0, off_delay=15.0, priority="medium",
        ),
    )

    def initial_state(self) -> State:
        """Arranca en regimen: bomba en marcha, valvula abierta, todo nominal."""
        return {
            "pressure": 3.2,
            "flow": 85.0,
            "level": 60.0,
            "temperature": 17.0,
            "turbidity": 0.8,
            "network_pressure": 1.0,
            "valve_position": 1.0,
            "pump_feedback": 1.0,
            "pump_lockout": 0.0,
            "backwash_active": 0.0,
        }

    def initial_inputs(self) -> Inputs:
        return {"pump_run": 1.0, "valve_position": 1.0, "backwash": 0.0}

    def step(self, state: State, inputs: Inputs, dt: float) -> State:
        # --- Actuadores ---------------------------------------------------
        # La valvula no salta: recorre. Sin esta carrera, cerrar de golpe
        # daria un escalon de presion que ningun proceso real produce.
        x_cmd = clamp(inputs.get("valve_position", 1.0), 0.0, 1.0)
        x = first_order(state["valve_position"], x_cmd, self.TAU_VALVE, dt)

        backwash = 1.0 if inputs.get("backwash", 0.0) >= 0.5 else 0.0
        pump_cmd = 1.0 if inputs.get("pump_run", 1.0) >= 0.5 else 0.0

        level = state["level"]
        lockout = state["pump_lockout"] >= 0.5
        if level < self.LEVEL_INTERLOCK:
            lockout = True
        elif lockout and pump_cmd < 0.5 and level > self.LEVEL_RESET:
            # Reposicion: nivel recuperado y la orden llevada a parada.
            lockout = False
        pump = 0.0 if lockout else pump_cmd

        # --- Red de distribucion --------------------------------------------
        # La red es el pueblo mas las acometidas medidas. Si la planta
        # entrega menos de lo que se pide, la presion baja; si entrega mas,
        # sube hasta un tope — una red no se presuriza sin limite porque las
        # fugas y los aliviaderos se llevan el exceso.
        #
        # Es una realimentacion suave y deliberada: al bajar la presion de
        # red crece el salto en la valvula y la planta entrega mas sola. Esa
        # es la razon por la que una punta de barrio se ve primero en el
        # caudal y solo despues en el nivel del deposito.
        homes = max(0.0, inputs.get("homes", 0.0))
        flow = state["flow"]
        # Al cuadrado, porque la perdida de carga de una red va con el
        # cuadrado del caudal. Es lo que hace que la presion aguante bien un
        # exceso pequeno de demanda y se hunda de golpe con uno grande, en
        # vez de bajar en linea recta: la queja no llega poco a poco, llega
        # toda junta y del tercer piso para arriba.
        ratio = clamp(flow / max(self.Q_TOWN + homes, 1.0), 0.0, 1.4)
        network_target = clamp(self.P_DOWN * ratio * ratio, 0.0, self.P_NET_MAX)
        network = first_order(
            state.get("network_pressure", self.P_DOWN), network_target, self.TAU_NET, dt
        )
        network = clamp(network, 0.0, self.P_NET_MAX)
        p_down = clamp(network, self.P_NET_MIN, self.P_DOWN)

        # --- Hidraulica ----------------------------------------------------
        pressure = state["pressure"]

        head = pump * max(0.0, self.H0 - self.K_PUMP * flow * flow)
        resistance = self.R_MIN / max(x, 0.02) ** 2
        flow_target = (max(0.0, pressure - p_down) / resistance) ** 0.5
        flow = first_order(flow, flow_target, self.TAU_FLOW, dt)

        pressure_target = head - self.K_LINE * flow * flow
        pressure = first_order(pressure, max(0.0, pressure_target), self.TAU_PRESSURE, dt)

        # --- Deposito -------------------------------------------------------
        outflow = flow + backwash * self.BACKWASH_FLOW
        level += (self.FEED_FLOW - outflow) * 100.0 / (3600.0 * self.TANK_VOLUME) * dt

        # --- Termico ---------------------------------------------------------
        # El aporte de calor se reparte entre el caudal: menos caudal, mas
        # temperatura. Aqui esta el acoplamiento que pide el enunciado.
        temp_target = self.T_AMBIENT + self.K_HEAT / max(flow, self.Q_MIN_HEAT)
        temperature = first_order(state["temperature"], temp_target, self.TAU_TEMP, dt)

        # --- Turbidez ---------------------------------------------------------
        turbidity = state["turbidity"]
        turbidity += (
            self.N_FLOW * (flow / self.Q_NOM) ** 2
            + self.N_FOULING * (flow / self.Q_NOM)
            - backwash * self.K_BACKWASH * turbidity
        ) * dt

        return {
            "pressure": clamp(pressure, 0.0, 8.0),
            "flow": clamp(flow, 0.0, 130.0),
            "level": clamp(level, 0.0, 100.0),
            "temperature": clamp(temperature, 0.0, 70.0),
            "turbidity": clamp(turbidity, 0.0, 20.0),
            "network_pressure": network,
            "valve_position": x,
            "pump_feedback": pump,
            "pump_lockout": 1.0 if lockout else 0.0,
            "backwash_active": backwash,
        }
