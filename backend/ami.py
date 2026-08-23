"""
AMI: la red de medida avanzada de la partida.

Un medidor inteligente no es un contador con radio. Es un equipo que se
**anuncia**, al que alguien tiene que **enrutar** hasta la cabecera, y que
la cabecera tiene que **dar de alta** antes de que sus lecturas cuenten
para algo. Los tres pasos son de tres personas distintas, y ese reparto es
lo que este modulo pone en juego:

    el usuario        se conecta. Su medidor empieza a publicar en su tema
                      desde el primer segundo, lo escuche alguien o no.
    comunicaciones    ve el anuncio en la cola de altas y lo enruta: ata el
                      tema del medidor a la cabecera del centro de control.
    centro de control lo descubre ya enrutado, y decide. Autorizar o no.

Lo que NO pasa al rechazar
--------------------------
No se corta el agua. El predio sigue consumiendo exactamente igual, porque
la valvula esta en la calle y no en esta pantalla. Lo unico que cambia es
que su consumo deja de estar medido — y aparece, entero, en la perdida no
tecnica del balance.

Es la leccion central del modulo y por eso esta escrita aqui y no en la
interfaz: un medidor sin autorizar no es un usuario que no consume, es un
consumo que no se ve. En una empresa de servicios de verdad esa es la
diferencia entre el indice de perdidas de un circuito bueno y el de uno
malo, y no se arregla desde el escritorio.

El balance
----------
Por servicio y a cada momento:

    entregado   lo que la planta tuvo que producir para el barrio (real)
    medido      la suma de los medidores AUTORIZADOS
    perdida     entregado − medido
    indice      perdida / entregado, en tanto por ciento

Un medidor mudo NO es una perdida: es una lectura que falta. Se cuenta
aparte a proposito, porque confundir las dos cosas es el error clasico de
quien lee un balance por primera vez — y lleva a buscar un ladron donde
solo hay una antena rota.
"""

from __future__ import annotations

import json
import random
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone

import geo
from contracts import (
    ApplianceView,
    BarrioBalance,
    Domain,
    FrameLogEntry,
    GeoPoint,
    HomeReading,
    MeterDemand,
    MeterState,
    MeterView,
    ServiceBalance,
)
from engine.homes import (
    DAY_SECONDS,
    HOME_FAULTS,
    PREMISES,
    UNITS,
    USE_BY_KEY,
    Home,
    Neighbourhood,
)

SERVICES = (Domain.energy, Domain.water, Domain.gas)

# Tramas de la red de medida que se conservan para el monitor. Es la misma
# cifra que usa un enlace: cabe una pantalla y no crece sin control.
JOURNAL_SIZE = 60

# Cada cuanto se conecta una acometida nueva, en segundos de TIEMPO DEL
# MODELO. Como el guion de escenarios, y por el mismo motivo: si la partida
# se pausa el barrio deja de crecer, y al repetirla las altas caen donde
# cayeron.
#
# Cinco minutos son medio dia comprimido. La cifra importa mas de lo que
# parece: el alta no es un tramite del arranque, es un goteo. Si la cola se
# vacia y no vuelve a llenarse, el puesto de comunicaciones se queda mirando
# una lista quieta y el centro de control cree que ya cuadro el balance para
# el resto del turno. Con un usuario nuevo cada cinco minutos, no cuadrarlo
# se paga: cada uno que se queda sin autorizar entra entero en la perdida.
GROWTH_PERIOD = 300.0

# Techo del barrio. No es una limitacion tecnica: veinticuatro acometidas ya
# no caben de un vistazo en el balance ni en el mapa, y un barrio que sigue
# creciendo sin fin acaba tapando lo que la partida vino a ensenar.
MAX_HOMES = 24

# Como crece un barrio de verdad: casi todo vivienda, algo de comercio, algun
# conjunto y una industria de vez en cuando. Repartirlo por igual daria un
# poligono industrial, y entonces el balance lo moverian los automatas en vez
# de los jugadores.
GROWTH_MIX: tuple[tuple[str, int], ...] = (
    ("vivienda", 6),
    ("comercio", 3),
    ("conjunto", 2),
    ("industria", 1),
)

# Nombres de los automatas. Un barrio con «Bot 3» y «Bot 4» no se recuerda;
# uno con la senora Rincon y el taller de don Elias, si — y acordarse de
# quien es cada acometida es media investigacion de perdidas.
BOT_NAMES: dict[str, tuple[str, ...]] = {
    "vivienda": (
        "Casa Rincon", "Casa Bermudez", "Casa Ovalle", "Casa Pineda",
        "Casa Zambrano", "Casa Quiroga", "Casa Alzate", "Casa Nieto",
    ),
    "conjunto": (
        "Conjunto La Ceiba", "Conjunto Portal del Rio", "Conjunto Los Almendros",
        "Conjunto Villa Paula", "Conjunto San Telmo",
    ),
    "comercio": (
        "Panaderia El Trigal", "Taller de don Elias", "Lavanderia Aurora",
        "Supermercado La Esquina",
    ),
    "industria": (
        "Trilladora del Valle", "Ladrillera Santa Ana", "Planta de hielo Nortec",
    ),
}


def now() -> datetime:
    return datetime.now(timezone.utc)




# --------------------------------------------------------------------------
# Un medidor
# --------------------------------------------------------------------------


@dataclass(slots=True)
class Meter:
    """
    El medidor de una acometida, con su expediente de alta.

    `slot_id` es la butaca del jugador que vive ahi, o `None` si es un
    automata. El medidor no depende de que ese jugador este conectado: sigue
    publicando con el navegador cerrado, igual que el de verdad sigue
    contando con la casa vacia.
    """

    niu: str
    home: Home
    slot_id: str | None
    # Donde esta la acometida. Se decide al darla de entrada y no cambia:
    # una casa no se muda a mitad de partida. Vive aqui y no en `Home`
    # porque el barrio de la ciudad es asunto de la red de medida — al
    # modelo fisico le da igual desde donde le llega el caudal.
    barrio: str
    point: geo.Point
    state: MeterState = MeterState.announced
    announced_at: datetime = field(default_factory=now)
    routed_at: datetime | None = None
    decided_at: datetime | None = None
    decided_by: str | None = None
    last_publish: datetime | None = None
    published: int = 0

    @property
    def is_bot(self) -> bool:
        return self.slot_id is None

    @property
    def silent(self) -> bool:
        """Medidor mudo: el equipo esta, la lectura no llega."""
        return "mudo" in self.home.faults

    def topic(self, base: str) -> str:
        """Tema propio del medidor bajo la cabecera de la partida."""
        return f"{base}/{self.niu}"

    @property
    def barrio_label(self) -> str:
        return geo.BY_KEY[self.barrio].label


# --------------------------------------------------------------------------
# El registro de la partida
# --------------------------------------------------------------------------


@dataclass(slots=True)
class AmiRegistry:
    """
    Los medidores de una partida, su barrio y el balance de cada servicio.

    Vive en la sala, junto al enlace y al libro de alarmas: es estado de la
    partida en marcha y no sobrevive a ella, igual que ellos.
    """

    session_code: str
    seed: int
    barrio: Neighbourhood
    meters: dict[str, Meter] = field(default_factory=dict)
    journal: deque[FrameLogEntry] = field(default_factory=lambda: deque(maxlen=JOURNAL_SIZE))
    # Publicador real, si la partida tiene enlace MQTT. Sin el, la red de
    # medida se comporta igual pero no sale de este proceso — que es lo
    # honesto de decir, y se dice en el monitor.
    publisher: object | None = None
    _bot_count: int = 0
    _issued: int = 0
    # Cuantas acometidas ha traido ya el crecimiento del barrio. Se cuenta y
    # no se guarda el instante: asi el reparto depende del numero de alta y
    # no de en que tick se miro el reloj.
    _grown: int = 0

    # --- Identidad ----------------------------------------------------------

    def next_niu(self) -> str:
        """
        Numero unico de identificacion del usuario.

        Diez cifras, como el de una empresa de servicios de verdad. Es la
        unica cadena que comparten el usuario, comunicaciones y el centro de
        control: cuando alguien pregunta por radio «¿que pasa con el
        4471…?», esto es lo que esta leyendo.

        Sale de la semilla de la partida y no de `secrets`, y no es un
        detalle: el NIU siembra la rutina y las averias de esa acometida.
        Con un numero al azar, repetir una partida daria otro barrio, y
        entonces el debriefing no podria comprobar nada.
        """
        self._issued += 1
        rng = random.Random(f"niu:{self.seed}:{self._issued}")
        return f"{rng.randrange(1_000_000_000, 9_999_999_999)}"

    # --- Temas --------------------------------------------------------------

    @property
    def base_topic(self) -> str:
        """Cabecera de medida de la partida. Bajo ella cuelga cada NIU."""
        return f"irs/{self.session_code.lower()}/ami"

    @property
    def discovery_topic(self) -> str:
        """Donde se anuncia un medidor nuevo. Es lo que vigila comunicaciones."""
        return f"{self.base_topic}/altas"

    # --- Altas ---------------------------------------------------------------

    def enrol(
        self, *, name: str, premises: str, slot_id: str | None, niu: str | None = None
    ) -> Meter:
        """
        Da entrada a una acometida nueva. Empieza anunciada y sin enrutar.

        El medidor publica su anuncio en el acto. Que nadie lo escuche
        todavia no lo detiene: un equipo que espera permiso para hablar no
        se podria descubrir nunca.
        """
        niu = niu or self.next_niu()
        home = self.barrio.add(
            Home(niu=niu, name=name, premises=premises, is_bot=slot_id is None, seed=self.seed)
        )
        # Sembrada con la semilla y el NIU, como el propio NIU: repetir la
        # partida tiene que devolver el mismo mapa o el debriefing no puede
        # comentar nada de lo que se vio en el.
        zona, punto = geo.locate(niu, premises, self.seed)
        meter = Meter(niu=niu, home=home, slot_id=slot_id, barrio=zona.key, point=punto)
        self.meters[niu] = meter

        self.publish(
            self.discovery_topic,
            {
                "niu": niu,
                "nombre": name,
                "predio": premises,
                "barrio": zona.label,
                "tema": meter.topic(self.base_topic),
                "servicios": [d.value for d in SERVICES],
                "anuncio": meter.announced_at.isoformat(),
            },
            summary=f"ANUNCIO {self.discovery_topic}",
            detail=f"NIU {niu} · {name} · {PREMISES[premises].label}",
        )
        return meter

    def route(self, niu: str) -> str | None:
        """
        Comunicaciones ata el medidor a la cabecera. Devuelve el motivo si no.

        Enrutar es suscribir la cabecera al tema del medidor. Antes de esto
        el equipo publica al vacio: el centro de control no puede descubrir
        lo que no le llega, y ahi esta el puesto de comunicaciones.
        """
        meter = self.meters.get(niu)
        if meter is None:
            return f"No hay ningun medidor con NIU {niu}"
        if meter.state != MeterState.announced:
            return f"El {niu} ya paso de anunciado: esta {STATE_WORD[meter.state]}"

        meter.state = MeterState.pending
        meter.routed_at = now()
        self.log(
            "receive",
            f"SUBSCRIBE {meter.topic(self.base_topic)}",
            f"Enrutado a la cabecera · NIU {niu} · queda pendiente de alta",
        )
        return None

    def decide(self, niu: str, allow: bool, by: str) -> str | None:
        """El centro de control autoriza o rechaza el alta."""
        meter = self.meters.get(niu)
        if meter is None:
            return f"No hay ningun medidor con NIU {niu}"
        if meter.state == MeterState.announced:
            return f"El {niu} todavia no esta enrutado: no le llega a la cabecera"

        meter.state = MeterState.authorized if allow else MeterState.rejected
        meter.decided_at = now()
        meter.decided_by = by
        self.log(
            "receive",
            f"ALTA {'AUTORIZADA' if allow else 'RECHAZADA'} · NIU {niu}",
            (
                f"{by} · {meter.home.name}. "
                + (
                    "Sus lecturas ya cuentan en el balance."
                    if allow
                    else "Sigue consumiendo igual; su consumo pasa entero a perdida."
                )
            ),
            ok=allow,
        )
        return None

    def drop(self, niu: str) -> Meter | None:
        meter = self.meters.pop(niu, None)
        if meter is not None:
            self.barrio.remove(niu)
        return meter

    def by_slot(self, slot_id: str) -> Meter | None:
        return next((m for m in self.meters.values() if m.slot_id == slot_id), None)

    # --- Automatas -----------------------------------------------------------

    def add_bot(self, premises: str) -> Meter:
        """
        Mete un automata en el barrio, ya enrutado y anunciado como los demas.

        Se anuncia igual que un jugador: si los automatas entraran ya
        autorizados, la cola de altas nunca tendria trabajo y el puesto de
        comunicaciones se quedaria mirando una lista vacia.
        """
        pool = BOT_NAMES[premises]
        self._bot_count += 1
        used = {m.home.name for m in self.meters.values()}
        name = next((n for n in pool if n not in used), f"{pool[0]} {self._bot_count}")
        return self.enrol(name=name, premises=premises, slot_id=None)

    def seed_bots(self, count: int = 5) -> list[Meter]:
        """
        El barrio con el que arranca una partida.

        La mezcla no es aleatoria: un conjunto y una industria son los que
        de verdad mueven el alimentador, y las viviendas son las que ensenan
        que un usuario suelto no se nota. Sembrada con la semilla de la
        partida para que repetirla devuelva el mismo barrio.
        """
        rng = random.Random(f"barrio:{self.seed}")
        mezcla = ["conjunto", "vivienda", "industria", "vivienda", "comercio",
                  "conjunto", "vivienda", "comercio"]
        rng.shuffle(mezcla)
        return [self.add_bot(kind) for kind in mezcla[:count]]

    def grow(self, elapsed: float) -> Meter | None:
        """
        Conecta la acometida que toque, si ya le ha llegado el turno.

        Se llama a ritmo de partida y casi siempre devuelve `None`. El barrio
        crece como crece un barrio: alguien se muda, pide servicio y su
        medidor se anuncia — anunciado y sin enrutar, como todos, porque el
        que llega nuevo tampoco entra dado de alta.

        Va contra el tiempo del modelo y no contra el reloj de pared, y el
        predio sale sembrado del numero de alta. Las dos cosas por lo mismo:
        repetir una partida con la misma semilla tiene que devolver el mismo
        barrio a la misma hora, o el debriefing no puede comentar por que a
        los veinte minutos el indice se disparo.
        """
        if len(self.meters) >= MAX_HOMES:
            return None
        if elapsed < (self._grown + 1) * GROWTH_PERIOD:
            return None

        self._grown += 1
        rng = random.Random(f"crecimiento:{self.seed}:{self._grown}")
        kinds = [kind for kind, _ in GROWTH_MIX]
        weights = [peso for _, peso in GROWTH_MIX]
        return self.add_bot(rng.choices(kinds, weights=weights, k=1)[0])

    # --- Publicacion ---------------------------------------------------------

    def publish(
        self, topic: str, payload: dict[str, object], *, summary: str, detail: str
    ) -> None:
        """Saca un mensaje por la red de medida y lo anota en el monitor."""
        raw = json.dumps(payload, ensure_ascii=False).encode()
        sent = False
        publisher = self.publisher
        if publisher is not None and hasattr(publisher, "publish_raw"):
            sent = bool(publisher.publish_raw(topic, raw, qos=1, retain=False))  # type: ignore[attr-defined]
        self.log(
            "publish",
            summary,
            detail + ("" if sent else " · sin broker: la red de medida corre en proceso"),
        )

    def publish_readings(self) -> None:
        """
        Publica la lectura de cada medidor. Se llama a ritmo de red de medida.

        Un medidor mudo no publica y **no se sustituye por un cero**: la
        cabecera se queda con la ultima lectura y su antiguedad, que es como
        se ve de verdad. Un cero inventado seria peor que el hueco — se lee
        como una casa vacia.
        """
        stamp = now()
        for meter in self.meters.values():
            if meter.silent:
                continue
            home = meter.home
            self.publish(
                meter.topic(self.base_topic),
                {
                    "niu": meter.niu,
                    "ts": stamp.isoformat(),
                    "lecturas": {
                        domain.value: {
                            "instantaneo": round(home.last_measured[domain], 3),
                            "registro": round(home.measured[domain], 3),
                            "unidad": UNITS[domain][0],
                        }
                        for domain in SERVICES
                    },
                },
                summary=f"PUBLISH {meter.topic(self.base_topic)}",
                detail=(
                    f"{home.name} · "
                    + " · ".join(
                        f"{home.last_measured[d]:.2f} {UNITS[d][0]}" for d in SERVICES
                    )
                ),
            )
            meter.last_publish = stamp
            meter.published += 1

    def log(self, direction: str, summary: str, detail: str, ok: bool = True) -> None:
        self.journal.appendleft(
            FrameLogEntry(
                id=uuid.uuid4().hex[:10],
                at=now().isoformat(),
                direction=direction,  # type: ignore[arg-type]
                summary=summary,
                detail=detail,
                ok=ok,
            )
        )

    # --- Proyecciones ---------------------------------------------------------

    def meter_view(self, meter: Meter) -> MeterView:
        home = meter.home
        return MeterView(
            niu=meter.niu,
            display_name=home.name,
            premises=home.premises,
            premises_label=PREMISES[home.premises].label,
            is_bot=meter.is_bot,
            state=meter.state,
            topic=meter.topic(self.base_topic),
            announced_at=meter.announced_at.isoformat(),
            routed_at=meter.routed_at.isoformat() if meter.routed_at else None,
            decided_at=meter.decided_at.isoformat() if meter.decided_at else None,
            decided_by=meter.decided_by,
            last_publish=meter.last_publish.isoformat() if meter.last_publish else None,
            silent=meter.silent,
            barrio=meter.barrio,
            barrio_label=meter.barrio_label,
            location=GeoPoint(lat=meter.point.lat, lon=meter.point.lon),
            demand=[
                MeterDemand(
                    domain=domain,
                    unit=UNITS[domain][0],
                    total_unit=UNITS[domain][1],
                    instant=round(home.last_measured[domain], 3),
                    total=round(home.measured[domain], 3),
                    # El minimo sostenido de la ventana anterior. Es el unico
                    # numero de esta vista que delata una fuga, porque un
                    # consumo de verdad baja a cero alguna vez.
                    baseline=round(home.base[domain], 3),
                )
                for domain in SERVICES
            ],
        )

    def balance(self) -> list[ServiceBalance]:
        """
        El balance de los tres servicios, ahora mismo.

        `delivered` sale del barrio y no del instrumento de cabecera a
        proposito: es lo que las acometidas se llevaron de verdad. Comparar
        eso con la suma de lo medido aisla la perdida NO TECNICA, que es la
        que tiene dueno. La tecnica —lo que se pierde en el propio
        conductor o en la tuberia— es otra conversacion y no se arregla
        llamando a nadie.
        """
        out: list[ServiceBalance] = []
        for domain in SERVICES:
            delivered = sum(m.home.last_real[domain] for m in self.meters.values())
            measured = sum(
                m.home.last_measured[domain]
                for m in self.meters.values()
                if m.state == MeterState.authorized and not m.silent
            )
            unmetered = sum(
                m.home.last_real[domain]
                for m in self.meters.values()
                if m.state != MeterState.authorized
            )
            silent = sum(
                m.home.last_real[domain]
                for m in self.meters.values()
                if m.state == MeterState.authorized and m.silent
            )
            losses = max(0.0, delivered - measured)
            out.append(
                ServiceBalance(
                    domain=domain,
                    unit=UNITS[domain][0],
                    delivered=round(delivered, 3),
                    measured=round(measured, 3),
                    losses=round(losses, 3),
                    index=round(100.0 * losses / delivered, 1) if delivered > 0.01 else 0.0,
                    unmetered=round(unmetered, 3),
                    silent=round(silent, 3),
                    meters=len(self.meters),
                    authorized=sum(
                        1 for m in self.meters.values() if m.state == MeterState.authorized
                    ),
                )
            )
        return out

    def barrio_balance(self) -> list[BarrioBalance]:
        """
        El mismo balance, repartido por el valle.

        Es la vista que convierte un indice en una direccion. Un 18 % de
        perdida en el circuito no dice nada por si solo: puede ser medio
        punto repartido por diecisiete barrios —que es perdida tecnica y no
        tiene dueno— o puede estar entero en cuatro manzanas de Castilla,
        que es una visita.

        Los tres tramos suman lo entregado, con el mismo reparto y las
        mismas palabras que la barra del panel. Que las dos pantallas digan
        lo mismo con los mismos nombres no es cosmetico: si el mapa contara
        distinto que la tabla, ninguna de las dos se podria creer.
        """
        out: list[BarrioBalance] = []
        for domain in SERVICES:
            por_barrio: dict[str, list[Meter]] = {}
            for meter in self.meters.values():
                por_barrio.setdefault(meter.barrio, []).append(meter)

            filas: list[BarrioBalance] = []
            for key, medidores in por_barrio.items():
                delivered = sum(m.home.last_real[domain] for m in medidores)
                measured = sum(
                    m.home.last_measured[domain]
                    for m in medidores
                    if m.state == MeterState.authorized and not m.silent
                )
                unread = sum(
                    m.home.last_real[domain]
                    for m in medidores
                    if m.state == MeterState.authorized and m.silent
                )
                # Lo que queda. Se calcula por resta y no sumando causas
                # para que los tres tramos cierren exactamente contra lo
                # entregado, que es la unica propiedad que hace legible una
                # barra de proporcion.
                missing = max(0.0, delivered - measured - unread)
                zona = geo.BY_KEY[key]
                filas.append(
                    BarrioBalance(
                        barrio=key,
                        label=zona.label,
                        location=GeoPoint(lat=zona.lat, lon=zona.lon),
                        domain=domain,
                        unit=UNITS[domain][0],
                        delivered=round(delivered, 3),
                        measured=round(measured, 3),
                        missing=round(missing, 3),
                        unread=round(unread, 3),
                        index=(
                            round(100.0 * (missing + unread) / delivered, 1)
                            if delivered > 0.01
                            else 0.0
                        ),
                        meters=len(medidores),
                        authorized=sum(
                            1 for m in medidores if m.state == MeterState.authorized
                        ),
                    )
                )
            # Peor primero: es el orden en que se recorre una hoja de ruta.
            filas.sort(key=lambda f: (-f.index, f.barrio))
            out.extend(filas)
        return out

    def appliance_views(self, meter: Meter) -> list[ApplianceView]:
        home = meter.home
        return [
            ApplianceView(
                key=use.key,
                label=use.label,
                hint=use.hint,
                services=[d for d in SERVICES if d in use.draws],
                draw=" · ".join(
                    f"{use.draws[d]:g} {UNITS[d][0]}" for d in SERVICES if d in use.draws
                ),
                on=use.key in home.on,
                locked=use.always,
            )
            for use in home.uses()
        ]

    def home_readings(self, meter: Meter) -> list[HomeReading]:
        home = meter.home
        return [
            HomeReading(
                domain=domain,
                unit=UNITS[domain][0],
                total_unit=UNITS[domain][1],
                instant=round(home.last_measured[domain], 3),
                total=round(home.measured[domain], 3),
            )
            for domain in SERVICES
        ]

    def day_hour(self, meter: Meter) -> float:
        return meter.home.hour(self.barrio.elapsed)


STATE_WORD: dict[MeterState, str] = {
    MeterState.announced: "anunciado",
    MeterState.pending: "pendiente de alta",
    MeterState.authorized: "autorizado",
    MeterState.rejected: "rechazado",
}

__all__ = [
    "AmiRegistry",
    "Meter",
    "SERVICES",
    "STATE_WORD",
    "DAY_SECONDS",
    "HOME_FAULTS",
]
