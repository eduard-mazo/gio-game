"""
GIO — Gestor de Informacion Operativa.

Tres cosas, en este orden:

  1. **Archivar.** Lo que pasa por el motor se guarda decimado a 1 Hz en un
     historiador de dos tablas (`gio_senales`, `gio_valores`).
  2. **Consultar.** Rango de fechas, seleccion de senales y agregacion por
     cubos de tiempo, que es lo que hace usable una serie larga.
  3. **Exponer.** Una consulta guardada se publica como API con direccion
     propia y llave, en JSON o CSV.

Por que el historiador no es la cinta de sucesos
------------------------------------------------
Ya hay una cinta (`session_events`, `session_commands`): lo que **hizo** la
gente y lo que **salto**. Es el material del debriefing y esta ordenada por
tick, no por reloj.

Esto es otra cosa. Un historiador guarda lo que **valia** cada senal en cada
instante de reloj, y se consulta por rango de fechas. Son preguntas
distintas: la cinta contesta «¿por que abrio el interruptor?»; el
historiador, «¿como iba la temperatura del aceite las dos horas de antes?».
Meterlas en la misma tabla obligaria a que una de las dos preguntas se
conteste mal.

El doble sello de tiempo
------------------------
`fecha` es cuando el proceso valia eso. `synced_at`, cuando el historiador
se entero. Con un solo sello no se puede distinguir «no paso nada» de «no me
llego nada», y esa es exactamente la duda que aparece cuando una tendencia
tiene un hueco. Aqui, ademas, el hueco es alcanzable: basta con retardar el
enlace desde el puesto de instructor.
"""

from __future__ import annotations

import asyncio
import csv
import io
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Iterable

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser, DbSession
from contracts import (
    Domain,
    GioApi,
    GioApiSpec,
    GioPoint,
    GioQuery,
    GioQueryResult,
    GioSeries,
    GioSignal,
    GioStats,
    ProcessFrame,
)
from db import SessionFactory
from models import GioApiEndpoint, GioSenal, GioValor, as_utc, utcnow
from settings import settings

router = APIRouter(prefix="/api/gio", tags=["gio"])

# Nombre de la instalacion por dominio. Es el primer nivel de la jerarquia y
# lo que ve alguien que abre el catalogo sin saber nada de la partida.
INSTALACION: dict[Domain, str] = {
    Domain.water: "AGUA",
    Domain.gas: "GAS",
    Domain.energy: "ENERGIA",
}

AGREGADOS = {"avg": func.avg, "min": func.min, "max": func.max}


def _iso(value: datetime | None) -> str | None:
    return as_utc(value).isoformat() if value else None


# ---------------------------------------------------------------------------
# Archivado
# ---------------------------------------------------------------------------


class Historian:
    """
    Escribe en el historiador desde el bucle del motor.

    Dos decisiones que se pagan y por que:

    **Decimacion.** El motor va a 5 Hz. Se archiva uno de cada cinco ticks,
    es decir a 1 Hz, que es la resolucion de un historiador de proceso al
    uso. Guardar los cinco no anadiria informacion —la constante de tiempo
    mas rapida del modelo es de decimas— y multiplicaria por cinco la tabla
    que mas crece.

    **Cache del catalogo en memoria.** Resolver la senal por su camino
    (b1/b2/b3/element) en cada muestra seria una consulta por punto y
    segundo. El catalogo cambia una vez por partida y despues nunca, asi que
    se resuelve la primera vez y se recuerda. Si el proceso se reinicia, se
    vuelve a resolver contra el UNIQUE de la tabla y sale el mismo id.
    """

    def __init__(self) -> None:
        # camino -> senal_id
        self._ids: dict[tuple[str, str, str, str], int] = {}
        self._lock = asyncio.Lock()

    def forget(self) -> None:
        """Olvida el catalogo cacheado. Solo lo usan las pruebas."""
        self._ids.clear()

    async def _resolve(
        self, db: AsyncSession, caminos: list[tuple[tuple[str, str, str, str], str]]
    ) -> None:
        """Da de alta las senales que aun no estan y cachea sus identificadores."""
        faltan = [(c, u) for c, u in caminos if c not in self._ids]
        if not faltan:
            return

        async with self._lock:
            faltan = [(c, u) for c, u in faltan if c not in self._ids]
            if not faltan:
                return

            # ON CONFLICT DO NOTHING y luego un SELECT: si dos partidas dan de
            # alta el mismo catalogo a la vez, la segunda no revienta, se
            # encuentra la fila de la primera. Es el UNIQUE quien decide.
            await db.execute(
                pg_insert(GioSenal)
                .values([
                    {"b1": b1, "b2": b2, "b3": b3, "element": el, "unidades": unidad,
                     "created": utcnow(), "activo": "S"}
                    for (b1, b2, b3, el), unidad in faltan
                ])
                .on_conflict_do_nothing(constraint="uq_gio_senal"),
            )
            await db.commit()

            b1s = {c[0] for c, _ in faltan}
            b2s = {c[1] for c, _ in faltan}
            filas = await db.execute(
                select(
                    GioSenal.senal_id, GioSenal.b1, GioSenal.b2, GioSenal.b3, GioSenal.element
                ).where(GioSenal.b1.in_(b1s), GioSenal.b2.in_(b2s))
            )
            for senal_id, b1, b2, b3, element in filas:
                self._ids[(b1, b2, b3, element)] = senal_id

    async def record(
        self, code: str, domain: Domain, frame: ProcessFrame, now: datetime
    ) -> int:
        """
        Archiva una foto del proceso. Devuelve cuantas muestras entraron.

        La jerarquia es instalacion / partida / instrumento, y el elemento es
        la magnitud. Que la partida sea el segundo nivel no es capricho: sin
        el, dos ejecuciones de la misma planta se mezclarian en la misma
        serie y la tendencia saldria con dientes de sierra sin que nada
        estuviera mal.
        """
        b1 = INSTALACION.get(domain, domain.value.upper())
        b2 = code or "SIN-CODIGO"

        caminos = [
            ((b1, b2, v.tag, v.key), v.unit)
            for v in frame.variables
        ]
        async with SessionFactory() as db:
            await self._resolve(db, caminos)

            filas = [
                {
                    "senal_id": self._ids[camino],
                    # La fecha del dato es la del muestreo, no la de la
                    # escritura: es lo que permite medir el retraso restando.
                    "fecha": now,
                    "synced_at": utcnow(),
                    "valor": float(valor),
                }
                for (camino, _), valor in zip(
                    caminos, (v.value for v in frame.variables), strict=True
                )
                if camino in self._ids
            ]
            if not filas:
                return 0

            await db.execute(
                pg_insert(GioValor).values(filas).on_conflict_do_nothing(
                    index_elements=["senal_id", "fecha"]
                )
            )
            await db.commit()
            return len(filas)

    async def purge(self, days: int | None = None) -> int:
        """Borra lo que pasa de la ventana de conservacion."""
        limite = utcnow() - timedelta(days=days or settings.gio_retention_days)
        async with SessionFactory() as db:
            result = await db.execute(delete(GioValor).where(GioValor.fecha < limite))
            await db.commit()
            return result.rowcount or 0


historian = Historian()


# ---------------------------------------------------------------------------
# Consulta
# ---------------------------------------------------------------------------


def _etiqueta(senal: GioSenal) -> str:
    return f"{senal.b1}/{senal.b2}/{senal.b3} · {senal.element}"


async def run_query(db: AsyncSession, query: GioQuery) -> GioQueryResult:
    """
    Resuelve una consulta historica.

    Sin `intervalo` devuelve las muestras tal cual. Con el, agrupa en cubos
    de N segundos y aplica el agregado. La agrupacion se hace **en la base**
    y no trayendo las filas y reduciendolas en Python: una hora a 1 Hz por
    diez senales son 36 000 filas, y cruzarlas por el socket para tirar el
    99 % es el error clasico del que escribe su primer historiador.
    """
    arranque = time.perf_counter()

    if not query.senales:
        return GioQueryResult(
            series=[], filas=0, truncado=False, desde=None, hasta=None, ms=0.0
        )

    hasta = _parse_fecha(query.hasta) or utcnow()
    desde = _parse_fecha(query.desde) or hasta - timedelta(hours=1)
    if desde >= hasta:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El rango empieza despues de acabar")

    catalogo = {
        s.senal_id: s
        for s in (
            await db.scalars(select(GioSenal).where(GioSenal.senal_id.in_(query.senales)))
        ).all()
    }
    faltan = [i for i in query.senales if i not in catalogo]
    if faltan:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Senales desconocidas: {faltan}")

    if query.intervalo and query.agregado != "raw":
        # Cubo por division entera del epoch. Se prefiere a date_bin porque
        # no exige PostgreSQL 14, y el resultado es el mismo.
        cubo = func.to_timestamp(
            func.floor(func.extract("epoch", GioValor.fecha) / query.intervalo)
            * query.intervalo
        ).label("cubo")
        agregado = AGREGADOS[query.agregado](GioValor.valor).label("valor")
        stmt = (
            select(GioValor.senal_id, cubo, agregado)
            .where(
                GioValor.senal_id.in_(query.senales),
                GioValor.fecha >= desde,
                GioValor.fecha < hasta,
            )
            .group_by(GioValor.senal_id, cubo)
            .order_by(GioValor.senal_id, cubo)
            .limit(query.limite + 1)
        )
    else:
        stmt = (
            select(GioValor.senal_id, GioValor.fecha, GioValor.valor)
            .where(
                GioValor.senal_id.in_(query.senales),
                GioValor.fecha >= desde,
                GioValor.fecha < hasta,
            )
            .order_by(GioValor.senal_id, GioValor.fecha)
            .limit(query.limite + 1)
        )

    filas = (await db.execute(stmt)).all()
    # Se pide una fila de mas para poder DECIR que se corto. Devolver el tope
    # sin avisar es como se construye una grafica que miente por el final.
    truncado = len(filas) > query.limite
    filas = filas[: query.limite]

    puntos: dict[int, list[GioPoint]] = {i: [] for i in query.senales}
    for senal_id, fecha, valor in filas:
        puntos[senal_id].append(
            GioPoint(fecha=as_utc(fecha).isoformat(), valor=round(float(valor), 4))
        )

    return GioQueryResult(
        series=[
            GioSeries(
                senal_id=i,
                etiqueta=_etiqueta(catalogo[i]),
                unidades=catalogo[i].unidades,
                puntos=puntos[i],
            )
            for i in query.senales
        ],
        filas=len(filas),
        truncado=truncado,
        desde=desde.isoformat(),
        hasta=hasta.isoformat(),
        ms=round((time.perf_counter() - arranque) * 1000, 1),
    )


def _parse_fecha(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Fecha invalida: {value}") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Catalogo
# ---------------------------------------------------------------------------


@router.get("/senales", response_model=list[GioSignal])
async def list_signals(
    _: CurrentUser,
    db: DbSession,
    b1: Annotated[str | None, Query(max_length=50)] = None,
    b2: Annotated[str | None, Query(max_length=50)] = None,
    buscar: Annotated[str | None, Query(max_length=50)] = None,
    solo_activas: bool = True,
    limite: Annotated[int, Query(ge=1, le=1000)] = 300,
) -> list[GioSignal]:
    """
    El catalogo, con el resumen de cada senal.

    El resumen (cuantas muestras, la ultima y cuando) sale de una consulta
    agrupada aparte, no de un subselect por fila: con mil senales, un
    subselect correlacionado por cada una es lo que convierte un catalogo en
    una pantalla que tarda diez segundos.
    """
    stmt = select(GioSenal)
    if b1:
        stmt = stmt.where(GioSenal.b1 == b1)
    if b2:
        stmt = stmt.where(GioSenal.b2 == b2)
    if solo_activas:
        stmt = stmt.where(GioSenal.activo == "S")
    if buscar:
        patron = f"%{buscar.upper()}%"
        stmt = stmt.where(
            func.upper(GioSenal.b3).like(patron) | func.upper(GioSenal.element).like(patron)
        )
    senales = (
        await db.scalars(stmt.order_by(GioSenal.b1, GioSenal.b2, GioSenal.b3).limit(limite))
    ).all()
    if not senales:
        return []

    ids = [s.senal_id for s in senales]
    resumen = {
        row.senal_id: row
        for row in (
            await db.execute(
                select(
                    GioValor.senal_id,
                    func.count().label("muestras"),
                    func.max(GioValor.fecha).label("ultima"),
                )
                .where(GioValor.senal_id.in_(ids))
                .group_by(GioValor.senal_id)
            )
        ).all()
    }
    # El ultimo valor de cada una, en una sola pasada con DISTINCT ON — que
    # es la forma que tiene PostgreSQL de decir «la primera fila de cada
    # grupo» sin ventana ni subconsulta por senal.
    ultimos = {
        row.senal_id: row.valor
        for row in (
            await db.execute(
                select(GioValor.senal_id, GioValor.valor)
                .where(GioValor.senal_id.in_(ids))
                .distinct(GioValor.senal_id)
                .order_by(GioValor.senal_id, GioValor.fecha.desc())
            )
        ).all()
    }

    return [
        GioSignal(
            senal_id=s.senal_id,
            b1=s.b1,
            b2=s.b2,
            b3=s.b3,
            element=s.element,
            unidades=s.unidades,
            created=_iso(s.created) or "",
            activo=s.activo == "S",
            muestras=int(getattr(resumen.get(s.senal_id), "muestras", 0) or 0),
            ultimo_valor=(
                round(float(ultimos[s.senal_id]), 4) if s.senal_id in ultimos else None
            ),
            ultima_fecha=_iso(getattr(resumen.get(s.senal_id), "ultima", None)),
        )
        for s in senales
    ]


@router.get("/estado", response_model=GioStats)
async def stats(_: CurrentUser, db: DbSession) -> GioStats:
    """Salud del historiador, incluido el retraso de la ingesta."""
    senales = await db.scalar(select(func.count()).select_from(GioSenal)) or 0
    apis = await db.scalar(select(func.count()).select_from(GioApiEndpoint)) or 0
    fila = (
        await db.execute(
            select(
                func.count().label("filas"),
                func.min(GioValor.fecha).label("desde"),
                func.max(GioValor.fecha).label("hasta"),
                # Retraso medio de ingesta. Un historiador con retraso
                # creciente entrega tendencias que van por detras del
                # proceso, y eso no se ve mirando los numeros.
                func.avg(
                    func.extract("epoch", GioValor.synced_at - GioValor.fecha)
                ).label("retraso"),
            )
        )
    ).one()

    return GioStats(
        senales=int(senales),
        filas=int(fila.filas or 0),
        desde=_iso(fila.desde),
        hasta=_iso(fila.hasta),
        retraso=round(float(fila.retraso or 0.0), 3),
        apis=int(apis),
    )


@router.post("/consulta", response_model=GioQueryResult)
async def query_history(_: CurrentUser, db: DbSession, query: GioQuery) -> GioQueryResult:
    """Consulta historica. Es POST porque la seleccion de senales es una lista."""
    return await run_query(db, query)


# ---------------------------------------------------------------------------
# Exposicion: publicar una consulta como API
# ---------------------------------------------------------------------------


def _api_view(row: GioApiEndpoint, base: str) -> GioApi:
    return GioApi(
        id=row.id,
        slug=row.slug,
        nombre=row.nombre,
        descripcion=row.descripcion,
        senales=list(row.senales or []),
        ventana=row.ventana,
        agregado=row.agregado,
        intervalo=row.intervalo,
        limite=row.limite,
        formato=row.formato,
        publico=row.publico,
        token=row.token,
        url=f"{base}/api/gio/v1/{row.slug}",
        activo=row.activo,
        creado=_iso(row.created) or "",
        peticiones=row.peticiones,
        ultima=_iso(row.ultima),
    )


def _base_url(request: Request) -> str:
    return str(request.base_url).rstrip("/")


@router.get("/apis", response_model=list[GioApi])
async def list_apis(user: CurrentUser, db: DbSession, request: Request) -> list[GioApi]:
    """Las APIs que ha publicado quien pregunta. Las de otros no se listan."""
    filas = (
        await db.scalars(
            select(GioApiEndpoint)
            .where(GioApiEndpoint.created_by == user.id)
            .order_by(GioApiEndpoint.created.desc())
        )
    ).all()
    return [_api_view(f, _base_url(request)) for f in filas]


@router.post("/apis", response_model=GioApi, status_code=status.HTTP_201_CREATED)
async def create_api(
    user: CurrentUser, db: DbSession, request: Request, spec: GioApiSpec
) -> GioApi:
    """
    Publica una consulta como punto de exposicion.

    Se valida que las senales existan **antes** de publicar: una API que
    devuelve 404 en su primera llamada es peor que no haberla creado, porque
    quien la consume ya se la ha apuntado.
    """
    if not spec.senales:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Una API sin senales no expone nada")

    existen = set(
        (
            await db.scalars(
                select(GioSenal.senal_id).where(GioSenal.senal_id.in_(spec.senales))
            )
        ).all()
    )
    if faltan := [i for i in spec.senales if i not in existen]:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Senales desconocidas: {faltan}")

    if await db.scalar(select(GioApiEndpoint).where(GioApiEndpoint.slug == spec.slug)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Ya hay una API en /{spec.slug}")

    row = GioApiEndpoint(
        slug=spec.slug,
        nombre=spec.nombre,
        descripcion=spec.descripcion,
        senales=list(spec.senales),
        ventana=spec.ventana,
        agregado=spec.agregado,
        intervalo=spec.intervalo,
        limite=spec.limite,
        formato=spec.formato,
        publico=spec.publico,
        token=secrets.token_urlsafe(24),
        created_by=user.id,
    )
    db.add(row)
    await db.commit()
    return _api_view(row, _base_url(request))


@router.delete("/apis/{slug}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_api(user: CurrentUser, db: DbSession, slug: str) -> Response:
    """Revocar es borrar la fila: el token deja de valer en el acto."""
    row = await db.scalar(
        select(GioApiEndpoint).where(
            GioApiEndpoint.slug == slug, GioApiEndpoint.created_by == user.id
        )
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No hay ninguna API tuya con ese nombre")
    await db.delete(row)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# El punto de exposicion
# ---------------------------------------------------------------------------


@router.get("/v1/{slug}")
async def serve_api(
    db: DbSession,
    request: Request,
    slug: str,
    token: Annotated[str | None, Query(max_length=64)] = None,
) -> Any:
    """
    Sirve una API publicada. **Sin sesion**: se identifica con su token.

    Es el punto entero del componente: lo que se publica aqui tiene que
    poder consumirlo un tercero con `curl`, sin navegador, sin cookie y sin
    saber nada del juego.

    La ventana es relativa a *ahora*, asi que la misma direccion devuelve
    datos frescos cada vez que se llama. Una API con fechas fijas seria un
    fichero, no una API.
    """
    row = await db.scalar(select(GioApiEndpoint).where(GioApiEndpoint.slug == slug))
    if row is None or not row.activo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No hay ninguna API en esa direccion")

    if not row.publico:
        # Tambien por cabecera: es lo que espera cualquier cliente HTTP, y
        # un token en la barra de direcciones acaba en los registros del
        # proxy de alguien.
        cabecera = request.headers.get("authorization", "")
        presentado = token or (
            cabecera.removeprefix("Bearer ").strip() if cabecera.startswith("Bearer ") else ""
        )
        # Comparacion en tiempo constante: comparar tokens con == filtra su
        # longitud y su prefijo por el tiempo de respuesta.
        if not presentado or not secrets.compare_digest(presentado, row.token):
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                "Esta API pide token",
                headers={"WWW-Authenticate": "Bearer"},
            )

    hasta = utcnow()
    resultado = await run_query(
        db,
        GioQuery(
            senales=list(row.senales or []),
            desde=(hasta - timedelta(seconds=row.ventana)).isoformat(),
            hasta=hasta.isoformat(),
            agregado=row.agregado,  # type: ignore[arg-type]
            intervalo=row.intervalo,
            limite=row.limite,
        ),
    )

    row.peticiones += 1
    row.ultima = hasta
    await db.commit()

    if row.formato == "csv":
        return PlainTextResponse(_as_csv(resultado.series), media_type="text/csv")

    return {
        "api": row.slug,
        "nombre": row.nombre,
        "desde": resultado.desde,
        "hasta": resultado.hasta,
        "filas": resultado.filas,
        "truncado": resultado.truncado,
        "series": [s.model_dump() for s in resultado.series],
    }


def _as_csv(series: Iterable[GioSeries]) -> str:
    """
    Una fila por muestra, con la senal en columna.

    Formato largo y no ancho a proposito: el ancho obliga a que todas las
    senales tengan muestra en el mismo instante, y en un historiador no la
    tienen. Un CSV ancho con huecos es un CSV que hay que arreglar a mano.
    """
    buffer = io.StringIO()
    escritor = csv.writer(buffer)
    escritor.writerow(["senal_id", "etiqueta", "unidades", "fecha", "valor"])
    for serie in series:
        for punto in serie.puntos:
            escritor.writerow(
                [serie.senal_id, serie.etiqueta, serie.unidades, punto.fecha, punto.valor]
            )
    return buffer.getvalue()
