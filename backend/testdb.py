"""
Base de datos efimera para las pruebas end-to-end.

Cada ejecucion crea su propia base dentro de la instancia del proyecto y la
destruye al terminar. Asi las pruebas no se pisan entre si, no ensucian la
base de desarrollo, y —sobre todo— no tocan ninguna otra instancia de
PostgreSQL que haya en la maquina.

Se usa antes de importar `main`, porque la configuracion se lee al importar:

    from testdb import ephemeral_database
    os.environ["DATABASE_URL"] = ephemeral_database()
    import main
"""

from __future__ import annotations

import asyncio
import atexit
import os
import uuid
from urllib.parse import urlsplit, urlunsplit

# Instancia del proyecto (docker-compose.yml). Se conecta a la base de
# mantenimiento solo para crear y borrar las efimeras.
ADMIN_URL = os.environ.get(
    "TEST_ADMIN_URL", "postgresql://industrial:industrial@127.0.0.1:5442/industrial_rpg"
)

_created: list[str] = []


def _with_database(url: str, name: str, *, driver: str | None = None) -> str:
    parts = urlsplit(url)
    scheme = driver or parts.scheme
    return urlunsplit((scheme, parts.netloc, f"/{name}", parts.query, parts.fragment))


async def _run(sql: str) -> None:
    import asyncpg

    connection = await asyncpg.connect(ADMIN_URL)
    try:
        await connection.execute(sql)
    finally:
        await connection.close()


def ephemeral_database() -> str:
    """
    Crea una base con nombre unico y devuelve su URL de SQLAlchemy.

    Queda registrada para borrarse al salir del proceso, incluso si la
    prueba falla a mitad.
    """
    name = f"irs_test_{uuid.uuid4().hex[:12]}"
    asyncio.run(_run(f'CREATE DATABASE "{name}"'))
    _created.append(name)
    return _with_database(ADMIN_URL, name, driver="postgresql+asyncpg")


@atexit.register
def _cleanup() -> None:
    for name in _created:
        try:
            # WITH (FORCE) cierra las conexiones que queden abiertas: el
            # servidor de pruebas puede no haber soltado su pool todavia.
            asyncio.run(_run(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        except Exception as exc:  # pragma: no cover - limpieza best-effort
            print(f"  aviso: no se pudo borrar la base {name}: {exc}")
    _created.clear()
