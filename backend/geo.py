"""
Donde cae cada acometida: el valle de Aburra.

Un indice de perdidas es un numero. Una fuga tiene una direccion. Todo lo
que hace este modulo es dar la segunda, porque el centro de control no
decide con el numero: decide a donde manda la cuadrilla, y para eso hay
que saber si el 32 % de Castilla esta repartido por todo el barrio o
apretado en cuatro manzanas.

Lo que estas coordenadas son, y lo que no
----------------------------------------
Los barrios son reales y estan donde estan: Castilla al noroccidente,
Guayabal en el corredor industrial de la margen izquierda, El Poblado al
sur. Un punto concreto dentro de uno **esta inventado**, y las tres
plantas estan puestas donde iria una planta asi, no donde estan las de
la empresa de servicios de Medellin.

Se dice aqui y se repite en la pantalla a proposito. Este repositorio
tiene la costumbre de que el plano no miente —`layout_test.py` existe
para eso— y un mapa que aparenta ser catastral cuando no lo es la
incumpliria en el sitio mas caro: alguien acabaria leyendo una posicion
como si fuera un dato de campo.

Por que va sembrado
-------------------
La posicion sale de `(semilla, NIU)`, igual que el propio NIU sale de la
semilla en `AmiRegistry.next_niu`. Repetir una partida tiene que devolver
el mismo mapa: si las acometidas saltaran de barrio entre dos ejecuciones
de la misma semilla, el debriefing no podria comentar nada de lo que se
vio, y la unica pantalla que dice **donde** seria la unica que no se
puede revisar.

El dibujo del valle
-------------------
El valle es una banda alrededor del rio, mas ancha donde la ciudad se
abre. Por eso el contorno no es una lista de vertices sueltos sino un
ancho a cada lado de cada punto del rio: la unica linea que importa es el
rio, y todo lo demas se mide contra ella. Es esquematico, no cartografico
—no hay curvas de nivel ni manzanas— y a la escala a la que se mira, que
es «a que barrio voy», es exactamente lo que hace falta.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from contracts import Domain, GeoPoint, MapBarrio, MapSite, ValleyMap

# Un grado de latitud en kilometros. La longitud se corrige por el coseno
# de la latitud, que a 6 grados apenas la encoge un 0,6 % — pero se hace
# igual, porque el dia que alguien mueva esto a otra ciudad la correccion
# ya esta puesta.
KM_PER_DEGREE = 110.57


@dataclass(frozen=True, slots=True)
class Point:
    lat: float
    lon: float


@dataclass(frozen=True, slots=True)
class Barrio:
    """
    Un barrio del valle y los predios que caben en el.

    `premises` no es un adorno: reparte las acometidas donde de verdad
    estarian. Una industria en el corredor del rio, un conjunto en el sur,
    una vivienda en cualquier parte. Repartirlas al azar por los diecisiete
    barrios daria un mapa igual de bonito y no ensenaria nada, porque la
    forma de las perdidas dejaria de tener que ver con la forma de la
    ciudad.
    """

    key: str
    label: str
    lat: float
    lon: float
    # Radio en kilometros dentro del cual se reparten sus acometidas.
    radius: float
    premises: tuple[str, ...]


BARRIOS: tuple[Barrio, ...] = (
    Barrio("castilla", "Castilla", 6.2925, -75.5700, 1.1, ("vivienda", "comercio")),
    Barrio("robledo", "Robledo", 6.2820, -75.5960, 1.3, ("vivienda", "comercio")),
    Barrio("aranjuez", "Aranjuez", 6.2790, -75.5620, 1.0, ("vivienda", "comercio")),
    Barrio("manrique", "Manrique", 6.2750, -75.5500, 1.0, ("vivienda",)),
    Barrio("villahermosa", "Villa Hermosa", 6.2560, -75.5450, 1.0, ("vivienda",)),
    Barrio("candelaria", "La Candelaria", 6.2480, -75.5680, 0.8, ("comercio",)),
    Barrio("buenosaires", "Buenos Aires", 6.2380, -75.5500, 1.0, ("vivienda", "comercio")),
    Barrio("laureles", "Laureles", 6.2450, -75.5930, 1.0, ("vivienda", "conjunto", "comercio")),
    Barrio("america", "La America", 6.2470, -75.6050, 0.9, ("vivienda", "conjunto")),
    Barrio("sanjavier", "San Javier", 6.2530, -75.6180, 1.1, ("vivienda",)),
    Barrio("belen", "Belen", 6.2270, -75.6000, 1.2, ("vivienda", "conjunto", "comercio")),
    Barrio("guayabal", "Guayabal", 6.2100, -75.5860, 1.1, ("industria", "comercio")),
    Barrio("poblado", "El Poblado", 6.2090, -75.5670, 1.3, ("conjunto", "comercio")),
    Barrio("bello", "Bello", 6.3370, -75.5560, 1.4, ("vivienda", "industria")),
    Barrio("itagui", "Itagui", 6.1720, -75.6110, 1.2, ("industria", "vivienda")),
    Barrio("envigado", "Envigado", 6.1700, -75.5830, 1.1, ("conjunto", "vivienda")),
    Barrio("sabaneta", "Sabaneta", 6.1510, -75.6160, 1.0, ("conjunto", "vivienda")),
)

BY_KEY: dict[str, Barrio] = {b.key: b for b in BARRIOS}


@dataclass(frozen=True, slots=True)
class Site:
    """La planta de un servicio, con el motivo de estar donde esta."""

    key: str
    domain: Domain
    label: str
    # El mismo sitio en una palabra, para cuando el plano se dibuja pequeno.
    short: str
    note: str
    lat: float
    lon: float


# Una planta por servicio, en el sitio por el que ese servicio entra al
# valle: el agua baja de la ladera oriental por gravedad, el gas llega por
# el gasoducto del norte y la energia se reparte desde el corredor
# industrial. La geografia de las tres es correcta; la posicion, aproximada.
SITES: tuple[Site, ...] = (
    Site(
        "piedrasblancas",
        Domain.water,
        "Potabilizadora Piedras Blancas",
        "Piedras Blancas",
        "Sobre la ladera oriental. Entra al valle por gravedad, sin bombeo.",
        6.3020,
        -75.5000,
    ),
    Site(
        "copacabana",
        Domain.gas,
        "Estacion de regulacion Copacabana",
        "Copacabana",
        "Puerta de entrada del gasoducto por el norte del valle.",
        6.3480,
        -75.5090,
    ),
    Site(
        "guayabal",
        Domain.energy,
        "Subestacion Guayabal",
        "Guayabal",
        "En el corredor industrial de la margen occidental.",
        6.2064,
        -75.5930,
    ),
)

SITE_BY_DOMAIN: dict[Domain, Site] = {s.domain: s for s in SITES}


# El rio, de sur a norte, con el ancho del valle a cada lado en grados de
# longitud. Es asimetrico porque el valle lo es: la margen occidental
# —Belen, Laureles, Robledo— se abre mas que la oriental.
#
#            latitud    longitud   oeste   este
_SPINE: tuple[tuple[float, float, float, float], ...] = (
    (6.130, -75.6400, 0.016, 0.014),
    (6.155, -75.6220, 0.020, 0.018),
    (6.180, -75.6050, 0.026, 0.022),
    (6.205, -75.5920, 0.034, 0.026),
    (6.230, -75.5800, 0.040, 0.030),
    (6.255, -75.5700, 0.044, 0.032),
    (6.285, -75.5630, 0.040, 0.030),
    (6.315, -75.5560, 0.032, 0.026),
    (6.340, -75.5350, 0.026, 0.022),
    (6.360, -75.5100, 0.022, 0.020),
    (6.375, -75.4950, 0.018, 0.016),
)

# Cuanto sube la ladera antes de salirse del encuadre. No es una cota: es
# la banda de color que separa el fondo del valle del monte, que a esta
# escala es toda la orografia que hace falta. Corta: el valle mide unos
# ocho kilometros de fondo en su parte ancha y el encuadre veinticuatro, asi
# que una ladera generosa deja de leerse como ladera y pasa a ser un
# rectangulo cruzando la pantalla.
RIDGE_FACTOR = 1.45

# El encuadre. Deja fuera lo que no juega —Girardota al norte, Caldas al
# sur— porque un mapa con margen de sobra hace pequeno lo que hay que
# mirar.
SOUTH, NORTH = 6.110, 6.395
WEST, EAST = -75.680, -75.460


def river() -> list[Point]:
    return [Point(lat, lon) for lat, lon, _, _ in _SPINE]


def _band(factor: float) -> list[Point]:
    """El contorno cerrado de una banda alrededor del rio."""
    west = [Point(lat, lon - w * factor) for lat, lon, w, _ in _SPINE]
    east = [Point(lat, lon + e * factor) for lat, lon, _, e in _SPINE]
    return west + list(reversed(east))


def floor() -> list[Point]:
    return _band(1.0)


def ridge() -> list[Point]:
    return _band(RIDGE_FACTOR)


def locate(niu: str, premises: str, seed: int) -> tuple[Barrio, Point]:
    """
    Coloca una acometida nueva. Mismo NIU y misma semilla, mismo punto.

    Elige barrio entre los que admiten ese predio y reparte dentro de un
    disco. El radio va por la raiz para que el reparto sea uniforme sobre
    el area y no se apelotone en el centro — un barrio con todas las casas
    en el centroide se lee como un punto gordo, no como un barrio.
    """
    candidatos = [b for b in BARRIOS if premises in b.premises] or list(BARRIOS)
    rng = random.Random(f"geo:{seed}:{niu}")
    barrio = candidatos[rng.randrange(len(candidatos))]

    radio = barrio.radius * math.sqrt(rng.random())
    angulo = rng.random() * math.tau
    dlat = (radio * math.sin(angulo)) / KM_PER_DEGREE
    dlon = (radio * math.cos(angulo)) / (KM_PER_DEGREE * math.cos(math.radians(barrio.lat)))
    return barrio, Point(round(barrio.lat + dlat, 5), round(barrio.lon + dlon, 5))


def inside_frame(p: Point) -> bool:
    return SOUTH <= p.lat <= NORTH and WEST <= p.lon <= EAST


def _pt(p: Point) -> GeoPoint:
    return GeoPoint(lat=p.lat, lon=p.lon)


def map_view() -> ValleyMap:
    """El plano del valle. Es estatico: se sirve una vez y no viaja en cada trama."""
    return ValleyMap(
        label="Valle de Aburra",
        note=(
            "Los barrios son reales; la posicion exacta de cada acometida y de "
            "cada planta es verosimil, no un levantamiento."
        ),
        south=SOUTH,
        north=NORTH,
        west=WEST,
        east=EAST,
        ridge=[_pt(p) for p in ridge()],
        floor=[_pt(p) for p in floor()],
        river=[_pt(p) for p in river()],
        river_label="rio Medellin",
        barrios=[
            MapBarrio(key=b.key, label=b.label, location=GeoPoint(lat=b.lat, lon=b.lon))
            for b in BARRIOS
        ],
        sites=[
            MapSite(
                key=s.key,
                domain=s.domain,
                label=s.label,
                short=s.short,
                note=s.note,
                location=GeoPoint(lat=s.lat, lon=s.lon),
            )
            for s in SITES
        ],
    )


__all__ = [
    "BARRIOS",
    "BY_KEY",
    "SITES",
    "SITE_BY_DOMAIN",
    "Barrio",
    "Point",
    "Site",
    "floor",
    "inside_frame",
    "locate",
    "map_view",
    "ridge",
    "river",
]
