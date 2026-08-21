"""
Vuelca el esquema JSON del protocolo por stdout.

Es el paso intermedio entre los modelos de Pydantic y los tipos de
TypeScript:

    contracts.py  ->  export_schema.py  ->  json-schema-to-typescript
                                            -> frontend/src/contracts/generated.ts

    make contracts      # regenera los tipos
    make check          # falla si los tipos generados no estan al dia
"""

from __future__ import annotations

import json
import sys
from typing import Any

from contracts import ApiSurface

# Los discriminadores de las dos uniones del protocolo.
DISCRIMINATORS = ("type", "action")


def _strip_property_titles(definition: dict[str, Any]) -> None:
    """
    Quita el `title` de cada propiedad.

    Pydantic titula todos los campos, y json-schema-to-typescript convierte
    cada titulo en un alias exportado: `Pressure`, `Type1`, `Message1`… Sin
    titulos genera los tipos en linea, que es lo que queremos leer.
    """
    for prop in definition.get("properties", {}).values():
        if isinstance(prop, dict):
            prop.pop("title", None)


def _require_discriminator(definition: dict[str, Any]) -> None:
    """
    Marca el discriminador como obligatorio.

    Tiene valor por defecto en Python, asi que Pydantic lo declara opcional.
    Pero el servidor siempre lo emite, y si en TypeScript llega opcional el
    `switch` no puede estrechar la union: cada rama seguiria admitiendo
    `undefined`. Aqui se corrige el desajuste entre "tiene default" y
    "siempre viaja".
    """
    props = definition.get("properties", {})
    required = definition.setdefault("required", [])
    for name in DISCRIMINATORS:
        if name in props and name not in required:
            required.append(name)


def _apply_emitted(definition: dict[str, Any]) -> None:
    """
    Declara obligatorias todas las propiedades de un modelo emitido.

    Los modelos que hereden de `Emitted` llevan la marca `x-emitted`. Al
    serializar, Pydantic escribe todos sus campos, tengan o no valor por
    defecto, asi que declararlos opcionales en TypeScript obligaria al
    frontend a comprobar `undefined` en campos que nunca faltan.

    La marca se retira del esquema: es una instruccion para el generador,
    no parte del contrato.
    """
    if not definition.pop("x-emitted", False):
        return
    props = definition.get("properties", {})
    definition["required"] = list(props)


def main() -> int:
    schema = ApiSurface.model_json_schema(
        ref_template="#/definitions/{model}",
        mode="serialization",
    )

    # json-schema-to-typescript espera draft-07: 'definitions', no '$defs'.
    definitions: dict[str, Any] = schema.pop("$defs", {})
    for definition in definitions.values():
        _strip_property_titles(definition)
        _require_discriminator(definition)
        _apply_emitted(definition)

    _strip_property_titles(schema)

    schema["$schema"] = "http://json-schema.org/draft-07/schema#"
    schema["title"] = "ApiSurface"
    schema["definitions"] = definitions

    json.dump(schema, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
