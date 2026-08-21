"""
Coherencia entre la disposicion de la planta y el modelo que la mueve.

La vista de campo dibuja cada equipo a partir de una tabla del frontend
(`frontend/src/lib/plantLayouts.ts`) que nombra actuadores por su clave y
lecturas por su etiqueta ISA. Nada comprueba esas cadenas en tiempo de
compilacion: son texto suelto a un lado de la frontera.

El fallo que esto atrapa no se ve. Un rotulo mal escrito no rompe nada —el
equipo aparece, se puede andar hasta el, el mando responde— y simplemente
no se pinta el valor. En una planta de verdad eso es un instrumento sin
lectura, y es exactamente lo que un operario tardaria mas en notar.

    make layout-test        # o bien:  python layout_test.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from contracts import Domain
from engine.runtime import MODELS

FRONT = Path(__file__).resolve().parent.parent / "frontend" / "src" / "lib"
LAYOUTS = FRONT / "plantLayouts.ts"
DIAGRAMS = FRONT / "plantDiagrams.ts"

# Nombre de la constante TypeScript por dominio.
BLOCKS = {Domain.water: "WATER", Domain.gas: "GAS", Domain.energy: "ENERGY"}


class Fallo(AssertionError):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise Fallo(message)


def block_of(source: str, name: str, kind: str = "PlantLayout") -> str:
    """Recorta el bloque de una declaracion, del `const` a su llave de cierre."""
    start = source.index(f"const {name}: {kind}")
    return source[start : source.index("\n}\n", start)]


def test_layouts_match_the_models() -> None:
    check(LAYOUTS.is_file(), f"no existe {LAYOUTS}")
    source = LAYOUTS.read_text(encoding="utf-8")

    for domain, name in BLOCKS.items():
        block = block_of(source, name)
        model = MODELS[domain]()

        tags = {v.tag for v in model.variables}
        keys = {a.key for a in model.actuators}

        groups = re.findall(r"readouts: \[([^\]]*)\]", block)
        rotulos = {
            item.strip().strip("'") for group in groups for item in group.split(",") if item.strip()
        }
        mandos = set(re.findall(r"actuator: '([^']+)'", block))

        ghosts = sorted(rotulos - tags)
        check(not ghosts, f"{domain.value}: rotula etiquetas que el modelo no tiene: {ghosts}")

        unknown = sorted(mandos - keys)
        check(not unknown, f"{domain.value}: acciona claves que el modelo no tiene: {unknown}")

        # Un mando sin equipo en la nave es inalcanzable: existe en el panel
        # pero el operario no puede llegar a el andando, y la vista de planta
        # deja de ser una alternativa completa al panel.
        orphan = sorted(keys - mandos)
        check(not orphan, f"{domain.value}: mandos sin equipo donde accionarlos: {orphan}")

        # Toda variable tiene que verse en algun sitio de la nave. Si no, la
        # unica forma de leerla es el panel, y la planta miente por omision.
        hidden = sorted(tags - rotulos)
        check(not hidden, f"{domain.value}: variables que no se rotulan en ningun equipo: {hidden}")

        print(
            f"  {domain.value:7} {len(rotulos)} rotulos · "
            f"{len(mandos)} mandos alcanzables a pie · sin huecos"
        )


def test_spawn_is_inside_the_building() -> None:
    """El relevo dentro del cerramiento, o el operario nace en un muro."""
    source = LAYOUTS.read_text(encoding="utf-8")

    for domain, name in BLOCKS.items():
        block = block_of(source, name)
        width = int(re.search(r"width: (\d+)", block).group(1))
        height = int(re.search(r"height: (\d+)", block).group(1))
        sx, sy = (int(n) for n in re.search(r"spawn: \[(\d+), (\d+)\]", block).groups())

        check(0 < sx < width - 1, f"{domain.value}: el relevo cae fuera en X ({sx}/{width})")
        check(0 < sy < height - 1, f"{domain.value}: el relevo cae fuera en Y ({sy}/{height})")

        # Ni encima de un equipo: se quedaria encajado desde el primer paso.
        for ex, ey in re.findall(r"x: (\d+),\n\s+y: (\d+),", block):
            far = abs(int(ex) - sx) > 2 or abs(int(ey) - sy) > 2
            check(far, f"{domain.value}: el relevo nace pegado al equipo de ({ex},{ey})")

    print("  relevo  las tres plantas dejan al operario en suelo libre")


def test_diagrams_match_the_models() -> None:
    """
    El sinoptico rotula lo que el modelo mide, y lo rotula todo.

    Es la misma comprobacion que la de la nave y por el mismo motivo, pero
    el fallo aqui es peor. Un instrumento dibujado con una etiqueta que el
    modelo no tiene aparece en el plano, con su globo y su caja, y la caja
    sale vacia para siempre. En una sala de control eso es un instrumento
    sin lectura, y es de las cosas que mas tardan en notarse: el ojo lo lee
    como «todavia no ha llegado».
    """
    check(DIAGRAMS.is_file(), f"no existe {DIAGRAMS}")
    source = DIAGRAMS.read_text(encoding="utf-8")

    for domain, name in BLOCKS.items():
        block = block_of(source, name, "ProcessDiagram")
        model = MODELS[domain]()
        tags = {v.tag for v in model.variables}

        # El P&ID rotula con globos (`tag:`); el unifilar, con la tension de
        # cada barra (`meter:`) y con la columna de lecturas de cada celda
        # (`tags: [...]`). Son dos idiomas y hay que leer los dos, porque el
        # fallo que esto caza —un instrumento dibujado con una etiqueta que
        # el modelo no tiene— es el mismo en los dos.
        rotulados = set(re.findall(r"(?:tag|meter): '([^']+)'", block))
        for group in re.findall(r"tags: \[([^\]]*)\]", block):
            rotulados |= {
                item.strip().strip("'") for item in group.split(",") if item.strip()
            }
        ghosts = sorted(rotulados - tags)
        check(not ghosts, f"{domain.value}: el sinoptico mide etiquetas que no existen: {ghosts}")

        # El estado de la maquinaria discreta tambien sale del modelo: un
        # simbolo que se rellena con una senal inventada se queda siempre
        # apagado, y el operario lee «parado» donde no lo hay.
        estados = set(re.findall(r"(?:state|trip|interlock): '([^']+)'", block))
        unknown = sorted(estados - tags)
        check(not unknown, f"{domain.value}: el sinoptico anima senales que no existen: {unknown}")

        # Y no puede faltar ninguna: el sinoptico es la vista completa del
        # proceso, no un resumen. Lo que no esta en el plano no se vigila.
        hidden = sorted(tags - rotulados - estados)
        check(not hidden, f"{domain.value}: variables fuera del sinoptico: {hidden}")

        print(
            f"  {domain.value:7} {len(rotulados)} lecturas rotuladas · "
            f"{len(estados)} equipos animados · sin huecos"
        )


TESTS = [
    test_layouts_match_the_models,
    test_spawn_is_inside_the_building,
    test_diagrams_match_the_models,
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
