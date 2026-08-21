"""
El barrio: los usuarios que estan al otro lado del contador.

Los tres procesos de este simulador existen para servir a alguien. Hasta
ahora ese alguien era una curva: `LOAD_13`, `DEMAND_BASE`, un seno lento y
determinista. Este modulo lo sustituye por gente —jugadores o automatas—
que enciende y apaga cosas, y cuyo consumo entra en la fisica de los tres
dominios por la misma puerta que entraba la curva.

Lo real y lo medido son dos numeros distintos
---------------------------------------------
Es la unica idea importante de todo el modulo, y la que hace que la medida
avanzada tenga sentido:

    real     lo que la acometida se lleva de verdad. Es lo que ve la
             planta: el caudal que sale, los MVA que cruzan el trafo.
    medido   lo que el medidor dice que se llevo. Es lo que ve el centro
             de control por la red de medida.

En una instalacion sana los dos coinciden. Dejan de coincidir por tres
motivos, y los tres son averias distintas con la misma huella:

    fuga        se consume sin que nadie lo use. El medidor de agua o gas
                SI lo cuenta: la diferencia no esta en el balance sino en
                el minimo sostenido, que deja de bajar por la noche.
    frenado     el medidor cuenta de menos. Real > medido.
    directa     hay consumo antes del medidor. El medidor no ve nada.

La diferencia entre lo entregado y la suma de lo medido es la **perdida no
tecnica**, y encontrar de quien es, es el trabajo del centro de control.

El factor de coincidencia
-------------------------
Una acometida no es una bombilla. Detras de un conjunto residencial hay
ciento ochenta viviendas que no se duchan todas a la vez, y detras de una
industria hay motores que arrancan juntos. Cada tipo de predio declara
**cuantas unidades equivalentes** cuelgan de el, y no es el mismo numero
para los tres servicios: la punta electrica de un conjunto coincide mucho
mas que su punta de agua. Por eso `factors` es un diccionario por dominio y
no un solo numero.

La consecuencia se ve al jugar: una vivienda sola no mueve el alimentador
de 13,2 kV ni un milimetro, y esta bien que asi sea. Un usuario suelto no
se nota; el barrio entero, si. Eso es exactamente lo que obliga a mirar el
balance en vez de fiarse del ojo.

El dia comprimido
-----------------
Los automatas viven un dia de 24 h en `DAY_SECONDS` de reloj. La rutina es
determinista —madrugada, punta de la manana, valle, punta de la tarde— con
un desfase propio de cada casa sembrado en su NIU, para que no enciendan
todas en el mismo tick. Repetir la partida con la misma semilla reproduce
el barrio entero, averias incluidas.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from contracts import Domain

# Un dia de barrio en segundos de reloj. Diez minutos: suficiente para que
# una punta se vea llegar y no tanto como para aburrir esperandola.
DAY_SECONDS = 600.0

# Factor de potencia de la carga residencial. Los usos se declaran en kW
# —que es lo que dice la placa del aparato— y el alimentador se carga en
# MVA, que es lo que aguanta el transformador.
POWER_FACTOR = 0.95

# Cada cuanto se cierra el cubo del minimo sostenido. Dos minutos de reloj
# son casi cinco horas del dia comprimido: la ventana en la que un consumo
# de verdad llega a bajar a cero y una fuga no.
BASE_WINDOW = 120.0


# --------------------------------------------------------------------------
# Catalogo: que se puede encender en una acometida
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Use:
    """
    Un uso del predio, con lo que se lleva de cada servicio.

    `draws` es por **unidad equivalente**: una vivienda. Lo que se lleva la
    acometida entera es esto por el factor de coincidencia del predio.

    Que un mismo uso figure en dos servicios no es un adorno. La ducha
    electrica es el aparato que mas manda en la punta de un barrio
    colombiano y consume las dos cosas a la vez: cuando el centro de
    control ve subir el alimentador y el caudal de agua en el mismo minuto,
    no son dos casualidades.
    """

    key: str
    label: str
    hint: str
    draws: dict[Domain, float]
    premises: tuple[str, ...]
    # Los usos de base no se apagan: la nevera y el consumo sanitario estan
    # ahi con la casa vacia. Son la linea de fondo contra la que se lee un
    # minimo sostenido, y poder apagarlos convertiria la deteccion de fugas
    # en un juego de escondite.
    always: bool = False


RESIDENCIAL = ("vivienda", "conjunto")
TODOS = ("vivienda", "conjunto", "comercio", "industria")

USES: tuple[Use, ...] = (
    Use("nevera", "Nevera", "No se apaga. Es el suelo del consumo electrico.",
        {Domain.energy: 0.15}, TODOS, always=True),
    Use("sanitario", "Consumo sanitario", "El goteo normal de una casa habitada.",
        {Domain.water: 0.02}, TODOS, always=True),
    Use("iluminacion", "Iluminacion", "Poco vatio y muchas horas.",
        {Domain.energy: 0.20}, TODOS),
    Use("ducha", "Ducha electrica", "El aparato que hace la punta de la tarde: agua y 4 kW.",
        {Domain.energy: 4.0, Domain.water: 0.42}, RESIDENCIAL),
    Use("lavadora", "Lavadora", "Calienta y bombea a la vez.",
        {Domain.energy: 0.50, Domain.water: 0.14}, RESIDENCIAL),
    Use("estufa", "Estufa de gas", "Media hora al mediodia y otra por la noche.",
        {Domain.gas: 0.55}, RESIDENCIAL),
    Use("calentador", "Calentador de paso", "Gas para calentar agua que ya pagaste una vez.",
        {Domain.gas: 1.30, Domain.water: 0.30}, TODOS),
    Use("aire", "Aire acondicionado", "Sube con el calor del dia y no con la gente.",
        {Domain.energy: 1.60}, TODOS),
    Use("riego", "Manguera y riego", "Caudal grande, sostenido y facil de olvidar abierto.",
        {Domain.water: 0.75}, ("vivienda", "conjunto", "comercio")),
    Use("motores", "Motores de planta", "Arranque duro: la punta cae toda junta.",
        {Domain.energy: 3.2}, ("comercio", "industria")),
    Use("horno", "Horno de proceso", "Gas a caudal firme durante todo el turno.",
        {Domain.gas: 2.4}, ("industria",)),
)

USE_BY_KEY = {use.key: use for use in USES}


@dataclass(frozen=True, slots=True)
class PremisesSpec:
    """Un tipo de acometida: cuantas unidades cuelgan de ella, por servicio."""

    key: str
    label: str
    summary: str
    factors: dict[Domain, float]


PREMISES: dict[str, PremisesSpec] = {
    "vivienda": PremisesSpec(
        "vivienda", "Vivienda", "Una casa. No mueve la red y por eso ensena lo que ensena.",
        {Domain.energy: 1.0, Domain.gas: 1.0, Domain.water: 1.0},
    ),
    "conjunto": PremisesSpec(
        "conjunto", "Conjunto residencial", "180 apartamentos tras un solo medidor.",
        {Domain.energy: 180.0, Domain.gas: 150.0, Domain.water: 18.0},
    ),
    "comercio": PremisesSpec(
        "comercio", "Local comercial", "Horario de dia, punta plana.",
        {Domain.energy: 26.0, Domain.gas: 18.0, Domain.water: 6.0},
    ),
    "industria": PremisesSpec(
        "industria", "Industria", "Motores y horno. La acometida que se nota sola.",
        {Domain.energy: 240.0, Domain.gas: 200.0, Domain.water: 12.0},
    ),
}


# --------------------------------------------------------------------------
# Averias de la acometida
# --------------------------------------------------------------------------

# La huella de cada una en el balance. Es la tabla que el centro de control
# tiene que aprender a leer, y por eso vive aqui y no en la pantalla.
HOME_FAULTS: dict[str, dict[str, str]] = {
    "fuga": {
        "name": "Fuga",
        "service": "Agua o gas",
        "symptom": "El minimo sostenido no baja nunca. El medidor SI la cuenta: "
                   "no sale en el balance, sale en la curva de noche.",
    },
    "sobreconsumo": {
        "name": "Sobreconsumo",
        "service": "Los tres",
        "symptom": "Todo encendido a la vez. Se ve en la punta, no en el balance.",
    },
    "frenado": {
        "name": "Medidor frenado",
        "service": "El del medidor",
        "symptom": "Cuenta de menos. Real por encima de medido: sale en el balance.",
    },
    "directa": {
        "name": "Conexion directa",
        "service": "Los tres",
        "symptom": "Consumo antes del medidor. El medidor marca su vida normal "
                   "y el balance se abre igual.",
    },
    "mudo": {
        "name": "Medidor mudo",
        "service": "Comunicaciones",
        "symptom": "Deja de publicar. No es perdida: es una lectura que falta, "
                   "y confundirlas es el error clasico.",
    },
}


# --------------------------------------------------------------------------
# Una acometida viva
# --------------------------------------------------------------------------


@dataclass(slots=True)
class Home:
    """Un usuario del servicio, con su medidor y sus averias."""

    niu: str
    name: str
    premises: str
    is_bot: bool
    seed: int

    on: set[str] = field(default_factory=set)
    # clave de averia -> magnitud. La magnitud significa una cosa distinta
    # en cada una y se documenta en `draw`.
    faults: dict[str, float] = field(default_factory=dict)

    # Acumulados del medidor y de la realidad. El primero es lo que se
    # factura; el segundo, lo que la planta tuvo que producir.
    measured: dict[Domain, float] = field(default_factory=dict)
    real: dict[Domain, float] = field(default_factory=dict)

    # Minimo sostenido por servicio, cerrado por ventanas. Es el detector de
    # fugas: un consumo de verdad baja a cero alguna vez; una fuga, no.
    base: dict[Domain, float] = field(default_factory=dict)
    _bucket: dict[Domain, float] = field(default_factory=dict)
    _bucket_age: float = 0.0

    # Ultimo instantaneo, para publicarlo sin recalcular.
    last_real: dict[Domain, float] = field(default_factory=dict)
    last_measured: dict[Domain, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for domain in (Domain.water, Domain.gas, Domain.energy):
            self.measured.setdefault(domain, 0.0)
            self.real.setdefault(domain, 0.0)
            self.base.setdefault(domain, 0.0)
            self._bucket.setdefault(domain, math.inf)
            self.last_real.setdefault(domain, 0.0)
            self.last_measured.setdefault(domain, 0.0)
        for use in self.uses():
            if use.always:
                self.on.add(use.key)

    # --- Catalogo propio ---------------------------------------------------

    @property
    def spec(self) -> PremisesSpec:
        return PREMISES[self.premises]

    def uses(self) -> tuple[Use, ...]:
        """Los usos que existen en este tipo de predio."""
        return tuple(use for use in USES if self.premises in use.premises)

    def can_switch(self, key: str) -> bool:
        use = USE_BY_KEY.get(key)
        return use is not None and not use.always and self.premises in use.premises

    def switch(self, key: str, on: bool) -> str | None:
        """Enciende o apaga un uso. Devuelve el motivo si no se puede."""
        use = USE_BY_KEY.get(key)
        if use is None:
            return f"Aqui no hay ningun «{key}»"
        if self.premises not in use.premises:
            return f"{use.label} no existe en {self.spec.label.lower()}"
        if use.always:
            return f"{use.label} no se apaga: es el consumo de base del predio"
        if on:
            self.on.add(key)
        else:
            self.on.discard(key)
        return None

    # --- Lo que se lleva ---------------------------------------------------

    def draw(self, domain: Domain) -> tuple[float, float]:
        """
        Lo que esta acometida se lleva ahora mismo de un servicio.

        Devuelve **(real, medido)** en unidades de servicio: kW para
        energia, m³/h para agua y gas. Que sean dos numeros es todo el
        modulo; lo demas es contarlos.
        """
        factor = self.spec.factors[domain]
        unit = sum(
            use.draws.get(domain, 0.0)
            for key in self.on
            if (use := USE_BY_KEY.get(key)) is not None
        )

        # Sobreconsumo: no es un uso nuevo, es todos a la vez. La magnitud
        # multiplica lo que ya hay, asi que en una casa dormida no hace
        # nada — que es justo como se comporta.
        if excess := self.faults.get("sobreconsumo", 0.0):
            unit *= 1.0 + excess

        real = unit * factor

        # Fuga: caudal que se va sin que nadie lo use. Solo tiene sentido en
        # los servicios que se conducen; una fuga electrica no es una fuga,
        # es un defecto a tierra y se llama de otra manera.
        if domain in (Domain.water, Domain.gas):
            if leak := self.faults.get("fuga", 0.0):
                real += leak * factor

        # El medidor cuenta lo que pasa POR EL. La fuga esta despues, asi
        # que la cuenta; la conexion directa esta antes, asi que no.
        measured = real
        if bypass := self.faults.get("directa", 0.0):
            measured = max(0.0, real - bypass * factor)
        if slow := self.faults.get("frenado", 0.0):
            measured *= max(0.0, 1.0 - slow)

        return real, measured

    # --- Integracion --------------------------------------------------------

    def advance(self, dt: float) -> None:
        """Acumula el registro del medidor y cierra la ventana del minimo."""
        for domain in (Domain.water, Domain.gas, Domain.energy):
            real, measured = self.draw(domain)
            self.last_real[domain] = real
            self.last_measured[domain] = measured
            # kW·h y m³: los dos son «magnitud por hora», asi que el paso es
            # el mismo dividido por 3600.
            self.real[domain] += real * dt / 3600.0
            self.measured[domain] += measured * dt / 3600.0
            self._bucket[domain] = min(self._bucket[domain], measured)

        self._bucket_age += dt
        if self._bucket_age >= BASE_WINDOW:
            for domain, value in self._bucket.items():
                self.base[domain] = 0.0 if math.isinf(value) else value
                self._bucket[domain] = math.inf
            self._bucket_age = 0.0

    # --- Rutina de los automatas -------------------------------------------

    def hour(self, elapsed: float) -> float:
        """Hora del dia comprimido, con el desfase propio de esta casa."""
        offset = random.Random(f"fase:{self.niu}").uniform(0.0, 1.2)
        return ((elapsed / DAY_SECONDS) * 24.0 + offset) % 24.0

    def run_routine(self, elapsed: float) -> None:
        """
        Vive el dia. Solo los automatas: a un jugador no se le tocan los usos.

        La rutina es una tabla de horas, no una cadena de Markov. Un barrio
        de verdad tiene forma —madrugada plana, punta de manana, valle de
        oficina, punta de tarde— y esa forma es lo que el centro de control
        tiene que aprender a reconocer para que una anomalia le llame la
        atencion. Con ruido no se aprende nada.
        """
        if not self.is_bot:
            return

        hour = self.hour(elapsed)
        rng = random.Random(f"{self.seed}:{self.niu}:{int(elapsed // 30.0)}")
        wanted: set[str] = set()

        if self.premises in ("comercio", "industria"):
            trabajando = 6.0 <= hour < 20.0
            if trabajando:
                wanted |= {"motores", "horno", "aire", "iluminacion", "calentador"}
            elif rng.random() < 0.25:
                wanted.add("iluminacion")
        else:
            if 5.0 <= hour < 8.0:                       # punta de la manana
                wanted |= {"ducha", "estufa", "iluminacion"}
                if rng.random() < 0.4:
                    wanted.add("calentador")
            elif 8.0 <= hour < 12.0:
                if rng.random() < 0.5:
                    wanted.add("lavadora")
                if rng.random() < 0.3:
                    wanted.add("riego")
            elif 12.0 <= hour < 14.0:                   # almuerzo
                wanted |= {"estufa"}
                if rng.random() < 0.4:
                    wanted.add("aire")
            elif 14.0 <= hour < 17.0:
                if rng.random() < 0.6:
                    wanted.add("aire")
            elif 17.0 <= hour < 21.0:                   # la punta de verdad
                wanted |= {"ducha", "estufa", "iluminacion", "aire"}
                if rng.random() < 0.5:
                    wanted.add("lavadora")
            elif 21.0 <= hour < 23.0:
                wanted |= {"iluminacion"}
                if rng.random() < 0.5:
                    wanted.add("aire")

        available = {use.key for use in self.uses() if not use.always}
        self.on = {key for key in self.on if USE_BY_KEY[key].always} | (wanted & available)

    def maybe_break(self, elapsed: float) -> str | None:
        """
        Una averia que aparece sola, una vez al dia como mucho.

        Sale sembrada de (semilla, NIU, dia): repetir la partida devuelve el
        mismo barrio con las mismas averias en los mismos dias. Un barrio
        aleatorio de verdad seria injusto de analizar.
        """
        if not self.is_bot:
            return None
        day = int(elapsed // DAY_SECONDS)
        if day <= 0:
            return None
        rng = random.Random(f"averia:{self.seed}:{self.niu}:{day}")
        if rng.random() >= 0.22:
            return None

        kind = rng.choice(["fuga", "fuga", "sobreconsumo", "frenado", "directa"])
        if kind in self.faults:
            return None
        self.faults[kind] = {
            # m³/h por unidad equivalente: un goteo que no se oye.
            "fuga": rng.uniform(0.05, 0.16),
            # Multiplicador sobre lo que ya hay encendido.
            "sobreconsumo": rng.uniform(0.6, 1.4),
            # Fraccion que el medidor deja de contar.
            "frenado": rng.uniform(0.25, 0.55),
            # Consumo por unidad que entra antes del medidor.
            "directa": rng.uniform(0.4, 1.1),
        }[kind]
        return kind


# --------------------------------------------------------------------------
# El barrio entero
# --------------------------------------------------------------------------


@dataclass(slots=True)
class Neighbourhood:
    """
    Las acometidas de una partida y el reloj que las mueve.

    No es un `ProcessModel`: no tiene alarmas ni actuadores propios y su
    salida no es una foto sino dos numeros por servicio. Entra en la fisica
    por la puerta de las entradas del modelo —`inputs["homes"]`— igual que
    entraria una demanda externa de verdad.
    """

    seed: int
    homes: dict[str, Home] = field(default_factory=dict)
    elapsed: float = 0.0
    _day: int = 0

    def add(self, home: Home) -> Home:
        self.homes[home.niu] = home
        return home

    def remove(self, niu: str) -> Home | None:
        return self.homes.pop(niu, None)

    def get(self, niu: str) -> Home | None:
        return self.homes.get(niu)

    def step(self, dt: float) -> list[tuple[Home, str]]:
        """
        Avanza el barrio. Devuelve las averias que han aparecido solas.

        Se llama desde el mismo bucle que la fisica y con el mismo paso: el
        barrio y la planta comparten reloj, que es lo que hace que una punta
        de las seis de la tarde caiga sobre el alimentador en el mismo
        instante en las dos pantallas.
        """
        self.elapsed += dt
        broken: list[tuple[Home, str]] = []

        day = int(self.elapsed // DAY_SECONDS)
        crossed = day != self._day
        self._day = day

        for home in self.homes.values():
            home.run_routine(self.elapsed)
            if crossed and (kind := home.maybe_break(self.elapsed)):
                broken.append((home, kind))
            home.advance(dt)

        return broken

    # --- Lo que ve la planta ------------------------------------------------

    def demand(self, domain: Domain) -> tuple[float, float]:
        """(real, medido) del barrio entero, en unidades de servicio."""
        real = measured = 0.0
        for home in self.homes.values():
            real += home.last_real[domain]
            measured += home.last_measured[domain]
        return real, measured

    def load_mva(self) -> float:
        """La demanda electrica REAL del barrio, en MVA sobre el alimentador."""
        real, _ = self.demand(Domain.energy)
        return real / 1000.0 / POWER_FACTOR

    def inputs(self) -> dict[Domain, float]:
        """
        Lo que se inyecta en cada modelo, en las unidades de cada modelo.

        La planta recibe **lo real**, siempre. Que el medidor cuente de
        menos no le ahorra un metro cubico a nadie: esa es toda la
        diferencia entre una perdida tecnica y una no tecnica.
        """
        return {
            Domain.energy: self.load_mva(),
            Domain.gas: self.demand(Domain.gas)[0],
            Domain.water: self.demand(Domain.water)[0],
        }


UNITS: dict[Domain, tuple[str, str]] = {
    # (instantaneo, acumulado)
    Domain.energy: ("kW", "kWh"),
    Domain.gas: ("m³/h", "m³"),
    Domain.water: ("m³/h", "m³"),
}
