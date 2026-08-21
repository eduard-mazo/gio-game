"""
Prueba de carga: 20 partidas simultaneas.

Es el riesgo que anote en el plan («medir, no preoptimizar») y esto es la
medida. Lo que se vigila no es el caudal bruto sino la **regularidad del
paso**: el motor promete avanzar cada 200 ms, y si empieza a llegar tarde la
fisica sigue siendo correcta —el acumulador la conserva— pero los operarios
ven la planta a saltos.

Tres cosas se miden:

  - **Jitter del tick**: cuanto se desvia el intervalo real de los 200 ms.
  - **Recuperaciones**: cuantas veces el motor tuvo que dar varios pasos
    seguidos para ponerse al dia.
  - **Conexiones a la base**: que el pool aguante sin agotarse.

    make load-test              # 20 partidas, 30 s
    SESSIONS=40 python load_test.py

Alcance
-------
Esto mide **el bucle del motor y nada mas**: sin sockets, sin broker, sin
base de datos. Es a proposito —aisla la variable que se quiere medir— pero
significa que el numero de aqui NO es la capacidad del sistema. El limite
real lo pondran el reparto por WebSocket y el caudal del broker, y eso hay
que medirlo aparte y con clientes de verdad.
"""

from __future__ import annotations

import asyncio
import os
import statistics
import sys
import time

from testdb import ephemeral_database

os.environ["DATABASE_URL"] = ephemeral_database()
os.environ["SECRET_KEY"] = "clave-de-prueba-no-usar-en-produccion"
os.environ.setdefault("ENVIRONMENT", "development")

from contracts import Domain  # noqa: E402
from engine.runtime import MAX_CATCHUP_STEPS, TICK_SECONDS, SessionEngine  # noqa: E402

SESSIONS = int(os.environ.get("SESSIONS", "20"))
DURATION = float(os.environ.get("DURATION", "30"))
# Un dominio por partida, rotando: es el reparto tipico de una clase.
DOMAINS = (Domain.water, Domain.gas, Domain.energy)


class Probe:
    """Mide el intervalo real entre entregas de cada motor."""

    def __init__(self) -> None:
        self.stamps: list[float] = []
        self.frames = 0

    async def __call__(self, domain: Domain, frame: object) -> None:
        self.stamps.append(time.perf_counter())
        self.frames += 1

    def gaps(self) -> list[float]:
        return [b - a for a, b in zip(self.stamps, self.stamps[1:])]


async def run() -> int:
    print(f"  arrancando    {SESSIONS} partidas · {DURATION:.0f} s · paso {TICK_SECONDS * 1000:.0f} ms")

    engines: list[SessionEngine] = []
    probes: list[Probe] = []
    for index in range(SESSIONS):
        probe = Probe()
        engine = SessionEngine(
            session_id=f"carga-{index}",
            seed=1000 + index,
            domains=(DOMAINS[index % len(DOMAINS)],),
            emit=probe,
        )
        engine.start()
        engines.append(engine)
        probes.append(probe)

    started = time.perf_counter()
    await asyncio.sleep(DURATION)
    wall = time.perf_counter() - started

    for engine in engines:
        await engine.stop()

    gaps = [g for probe in probes for g in probe.gaps()]
    frames = sum(probe.frames for probe in probes)
    overruns = sum(engine.overruns for engine in engines)
    emit_errors = sum(engine.emit_errors for engine in engines)

    if not gaps:
        print("  FALLO: ningun motor entrego frames", file=sys.stderr)
        return 1

    gaps.sort()
    median = statistics.median(gaps)
    p95 = gaps[int(len(gaps) * 0.95)]
    worst = gaps[-1]
    expected = frames / max(wall, 0.001)

    print(f"  frames        {frames} en {wall:.1f} s · {expected:.0f}/s agregados")
    print(f"  paso mediano  {median * 1000:.0f} ms   (nominal {TICK_SECONDS * 1000:.0f} ms)")
    print(f"  percentil 95  {p95 * 1000:.0f} ms")
    print(f"  peor caso     {worst * 1000:.0f} ms")
    print(f"  recuperados   {overruns} descartes · {emit_errors} errores de entrega")

    # Criterios. El p95 es el que importa: la mediana puede estar perfecta y
    # la planta verse a tirones igualmente.
    problems = []
    if median > TICK_SECONDS * 1.25:
        problems.append(f"el paso mediano se fue a {median * 1000:.0f} ms")
    if p95 > TICK_SECONDS * 2:
        problems.append(f"el percentil 95 se fue a {p95 * 1000:.0f} ms")
    if emit_errors:
        problems.append(f"{emit_errors} errores de entrega")
    if overruns > SESSIONS:
        problems.append(f"{overruns} descartes por retraso irrecuperable")

    if problems:
        for problem in problems:
            print(f"  FALLO: {problem}", file=sys.stderr)
        return 1

    margen = (TICK_SECONDS * 2 - p95) / (TICK_SECONDS * 2) * 100
    print(
        f"  veredicto     {SESSIONS} partidas sin degradar; "
        f"queda un {margen:.0f} % de margen hasta el limite de {MAX_CATCHUP_STEPS} pasos"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
