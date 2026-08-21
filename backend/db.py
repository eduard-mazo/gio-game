"""
Acceso a base de datos: PostgreSQL.

La eleccion se paga con un servicio mas que levantar (`make db-up`), y a
cambio evita la lista de salvedades que arrastraba SQLite:

  - Escrituras concurrentes de verdad, sin WAL ni `busy_timeout` ni
    «database is locked». Importa a partir de la Fase 9, cuando el registro
    de eventos escriba a 5 Hz por partida.
  - Claves foraneas aplicadas siempre, sin tener que activarlas en cada
    conexion. Un `ondelete=CASCADE` significa lo que dice.
  - `ALTER TABLE` de verdad, asi que las migraciones no necesitan el modo
    por lotes de Alembic (recrear la tabla entera y copiar los datos).
  - `timestamptz` conserva la zona horaria, en lugar de devolver fechas
    ingenuas que revientan al compararlas.
  - Tipos enumerados nativos, en vez de texto con una restriccion.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from models import Base
from settings import settings

engine: AsyncEngine = create_async_engine(
    settings.database_url,
    echo=False,
    # Cada partida abre conexiones para sus mandos y su registro; el pool
    # por defecto (5) se queda corto en cuanto hay varias a la vez.
    pool_size=10,
    max_overflow=20,
    # Recicla antes de que un cortafuegos o el propio servidor cierren una
    # conexion inactiva por su cuenta.
    pool_pre_ping=True,
    pool_recycle=1800,
)

SessionFactory = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """Dependencia de FastAPI: una sesion por peticion, cerrada al terminar."""
    async with SessionFactory() as session:
        yield session


async def create_schema() -> None:
    """
    Crea las tablas que falten.

    Alembic es la via oficial para los cambios de esquema (`make migrate`).
    Esto existe para que arrancar por primera vez, y para que las pruebas
    contra una base vacia, funcionen sin ceremonia.
    """
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
