"""
Repeticion y debriefing.

Con la **semilla** de la partida y la **cinta de mandos** se vuelve a correr
la ejecucion entera y salen exactamente las mismas lecturas. Eso es lo que
convierte el registro en un artefacto util: un incidente no se analiza por lo
que uno recuerda, sino por lo que quedo escrito.

Por que funciona
----------------
Tres decisiones tomadas fases atras, y las tres eran necesarias:

  - la semilla se guarda desde que existe la tabla de partidas;
  - el paso del motor es **fijo**, no un `dt` que dependa de la carga;
  - el ruido de medida va sembrado con `(semilla, tick, variable)`, asi que
    no depende del orden de evaluacion ni de cuantos clientes miraban.

Lo que NO se reproduce solo es el trafico real del broker MQTT: para eso
haria falta grabar la entrada y la salida en la frontera. Queda anotado como
pendiente y no afecta a la fisica, que es lo que se repite aqui.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from contracts import Domain
from engine.runtime import MODELS, TICK_SECONDS, ProcessInstance


def replay(
    seed: int,
    domains: Sequence[Domain],
    commands: Sequence[Any],
    ticks: int,
) -> dict[Domain, list[dict[str, float]]]:
    """
    Vuelve a correr la partida y devuelve la traza de cada proceso.

    Los mandos se aplican en su **tick**, no en su hora: es la unica forma de
    que caigan donde cayeron aunque el motor original fuera con retraso.
    """
    processes = {
        domain: ProcessInstance(model=MODELS[domain](), seed=seed)
        for domain in domains
        if domain in MODELS
    }

    by_tick: dict[int, list[Any]] = {}
    for entry in commands:
        if getattr(entry, "accepted", True):
            by_tick.setdefault(entry.tick, []).append(entry)

    trace: dict[Domain, list[dict[str, float]]] = {d: [] for d in processes}

    for tick in range(1, ticks + 1):
        for entry in by_tick.get(tick, ()):
            process = processes.get(entry.domain)
            if process is not None:
                process.actuate(entry.actuator, entry.value)

        for domain, process in processes.items():
            process.advance(TICK_SECONDS)
            trace[domain].append(dict(process.state))

    return trace


def matches(a: Sequence[dict[str, float]], b: Sequence[dict[str, float]]) -> bool:
    """Compara dos trazas. Exacto: si no es exacto, no es repetible."""
    if len(a) != len(b):
        return False
    return all(x == y for x, y in zip(a, b))
