"""
Escenarios: guiones de partida.

Un escenario es un fichero YAML en `scenarios/`. Se lee al arrancar y se
puede editar sin desplegar nada — anadir un ejercicio no deberia exigir
tocar codigo, porque quien escribe ejercicios suele no ser quien programa.

Un escenario declara dos cosas:

  - **Condiciones iniciales**: de donde arranca cada proceso.
  - **Guion de fallos**: que se averia y cuando, medido en segundos desde el
    arranque de la partida.

Los fallos del guion entran por el mismo sitio que los del instructor
(`FaultBook.inject`), asi que para quien los sufre son indistinguibles. Esa
es la gracia: no se puede saber si algo estaba escrito o si lo acaba de
hacer alguien.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import ValidationError

from contracts import ScenarioFault, ScenarioInfo

SCENARIOS_DIR = Path(__file__).resolve().parent / "scenarios"

_catalogue: dict[str, ScenarioInfo] = {}


def load() -> dict[str, ScenarioInfo]:
    """
    Relee los escenarios del disco.

    Un fichero mal escrito no tumba el arranque: se avisa y se sigue con los
    demas. Un ejercicio roto no debe impedir dar la clase.
    """
    found: dict[str, ScenarioInfo] = {}
    if not SCENARIOS_DIR.is_dir():
        return found

    for path in sorted(SCENARIOS_DIR.glob("*.yaml")):
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            info = ScenarioInfo.model_validate(raw)
        except (yaml.YAMLError, ValidationError) as exc:
            print(f"  aviso: escenario {path.name} ignorado — {exc}")
            continue
        found[info.key] = info

    return found


def catalogue() -> list[ScenarioInfo]:
    if not _catalogue:
        _catalogue.update(load())
    return list(_catalogue.values())


def get(key: str) -> ScenarioInfo | None:
    if not _catalogue:
        _catalogue.update(load())
    return _catalogue.get(key)


def due(scenario: ScenarioInfo, before: float, now: float) -> list[ScenarioFault]:
    """Fallos del guion que caen en el intervalo (antes, ahora]."""
    return [f for f in scenario.faults if before < f.at <= now]
