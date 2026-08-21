"""
Industrial RPG System - Backend
================================
FastAPI + WebSockets.

Simula una planta industrial:
  - Sensor de presion    (0 - 100 PSI)
  - Sensor de temperatura (20 - 100 C)
  - Estado de valvula / actuador (bool)

Emite un frame de telemetria cada 1 segundo por /ws/sensors e incluye la
representacion binaria de la temperatura (8 bits, MSB primero).

Ejecutar:
    uvicorn main:app --reload --port 8000
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import sys
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, AsyncIterator

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import TypeAdapter, ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

from auth import router as auth_router
from db import create_schema
from gio import router as gio_router
from hardening import SecurityHeaders
from sessions import resolve_ws_user
from sessions import router as sessions_router
from sessions import ws_router as ws_ticket_router
from settings import DEV_ORIGIN_REGEX, settings

from contracts import (
    AckMessage,
    Alarms,
    ClientCommand,
    ErrorMessage,
    Limits,
    PingCommand,
    PongMessage,
    ServerMessage,
    SetValveCommand,
    TelemetryFrame,
    ToggleValveCommand,
)

# Un unico validador para todos los mandos entrantes. El discriminador
# `action` decide que modelo aplica.
COMMAND_ADAPTER: TypeAdapter[ClientCommand] = TypeAdapter(ClientCommand)

# --------------------------------------------------------------------------
# Configuracion
# --------------------------------------------------------------------------

TICK_SECONDS = 1.0

PRESSURE_MIN, PRESSURE_MAX = 0.0, 100.0
TEMP_MIN, TEMP_MAX = 20.0, 100.0

# Umbrales de alarma usados por el dashboard para el color condicional.
PRESSURE_ALARM = 85.0
TEMP_ALARM = 80.0


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Arranca el bucle de simulacion junto con el servidor y lo detiene al salir."""
    await create_schema()
    task = asyncio.create_task(simulation_loop())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    title="Industrial RPG System API",
    version="1.0.0",
    description="Telemetria simulada de planta industrial sobre WebSockets.",
    lifespan=lifespan,
)

# Cabeceras de seguridad en toda respuesta. HSTS solo con TLS: por http el
# navegador la ignora y ademas seria una promesa falsa.
app.add_middleware(SecurityHeaders, https=settings.is_production)

# CORS.
#
# Desde que existe la cookie de refresco hace falta allow_credentials=True, y
# el navegador prohibe combinarlo con el comodin '*'. Hay que nombrar los
# origenes.
#
#   - Produccion: la SPA compilada se sirve desde este mismo backend, asi que
#     las peticiones son del mismo origen y CORS ni entra en juego. Solo se
#     configura si CORS_ORIGINS declara un frontend alojado aparte.
#   - Desarrollo: Vite corre en otro puerto y, al abrir la interfaz desde el
#     movil, el origen es la IP de red de la maquina. El patron cubre
#     localhost y los rangos privados en cualquier puerto.
#
# El handshake del WebSocket no pasa por CORS; esto cubre solo el REST.
if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
elif not settings.is_production:
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=DEV_ORIGIN_REGEX,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(auth_router)
app.include_router(sessions_router)
app.include_router(gio_router)
app.include_router(ws_ticket_router)


# --------------------------------------------------------------------------
# Estado de la planta (modelo de simulacion)
# --------------------------------------------------------------------------


class PlantState:
    """
    Modelo minimo de proceso.

    La valvula es la variable manipulada: abierta purga presion y enfria,
    cerrada acumula presion y calienta. Asi el boton del dashboard produce
    un efecto observable en la telemetria en lugar de ser decorativo.
    """

    def __init__(self) -> None:
        self.pressure: float = 42.0
        self.temperature: float = 55.0
        self.valve_open: bool = False
        self.cycle: int = 0

    def step(self) -> None:
        """Avanza un tick de simulacion."""
        self.cycle += 1

        if self.valve_open:
            # Purga: cae la presion, el fluido disipa calor.
            self.pressure += random.uniform(-6.0, -1.5)
            self.temperature += random.uniform(-3.0, -0.5)
        else:
            # Linea cerrada: se acumula presion y sube la temperatura.
            self.pressure += random.uniform(1.0, 5.0)
            self.temperature += random.uniform(0.4, 2.5)

        # Ruido de sensor + saturacion a rango fisico.
        self.pressure = _clamp(
            self.pressure + random.uniform(-0.8, 0.8), PRESSURE_MIN, PRESSURE_MAX
        )
        self.temperature = _clamp(
            self.temperature + random.uniform(-0.5, 0.5), TEMP_MIN, TEMP_MAX
        )

    def toggle_valve(self) -> bool:
        self.valve_open = not self.valve_open
        return self.valve_open

    def set_valve(self, value: bool) -> bool:
        self.valve_open = bool(value)
        return self.valve_open

    def frame_model(self) -> TelemetryFrame:
        """Construye el frame de telemetria como modelo tipado."""
        temp_int = int(round(self.temperature))
        pressure_int = int(round(self.pressure))

        return TelemetryFrame(
            cycle=self.cycle,
            timestamp=datetime.now(timezone.utc).isoformat(),
            pressure=round(self.pressure, 2),
            temperature=round(self.temperature, 2),
            valve_open=self.valve_open,
            # --- Conversion a binario -------------------------------------
            temperature_binary=to_binary(temp_int),
            pressure_binary=to_binary(pressure_int),
            valve_binary="1" if self.valve_open else "0",
            # --- Flags de alarma para el color condicional del dashboard ---
            alarms=Alarms(
                pressure=self.pressure >= PRESSURE_ALARM,
                temperature=self.temperature >= TEMP_ALARM,
            ),
            limits=Limits(
                pressure_min=PRESSURE_MIN,
                pressure_max=PRESSURE_MAX,
                pressure_alarm=PRESSURE_ALARM,
                temperature_min=TEMP_MIN,
                temperature_max=TEMP_MAX,
                temperature_alarm=TEMP_ALARM,
            ),
        )

    def frame(self) -> dict[str, Any]:
        """El mismo frame ya serializado, que es lo que consume el frontend."""
        return self.frame_model().model_dump(mode="json")


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def to_binary(value: int, bits: int = 8) -> str:
    """
    Entero -> cadena binaria de ancho fijo.

        to_binary(75) -> '01001011'
    """
    return format(int(value) & ((1 << bits) - 1), f"0{bits}b")


plant = PlantState()


# --------------------------------------------------------------------------
# Gestor de conexiones
# --------------------------------------------------------------------------


class ConnectionManager:
    """Registro de clientes WebSocket con broadcast tolerante a fallos."""

    def __init__(self) -> None:
        self.active: list[WebSocket] = []
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self.active.append(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            if websocket in self.active:
                self.active.remove(websocket)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        message = json.dumps(payload)
        async with self._lock:
            targets = list(self.active)

        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)

        if dead:
            async with self._lock:
                for ws in dead:
                    if ws in self.active:
                        self.active.remove(ws)


manager = ConnectionManager()


# --------------------------------------------------------------------------
# Bucle de simulacion (una sola tarea para todos los clientes)
# --------------------------------------------------------------------------


async def simulation_loop() -> None:
    while True:
        await asyncio.sleep(TICK_SECONDS)
        plant.step()
        await manager.broadcast(plant.frame())


# --------------------------------------------------------------------------
# Endpoints
# --------------------------------------------------------------------------


@app.get("/api/info")
async def info() -> dict[str, Any]:
    return {
        "service": "Industrial RPG System",
        "websocket": "/ws/sensors",
        "tick_seconds": TICK_SECONDS,
        "clients": len(manager.active),
        "frontend_embedded": STATIC_DIR is not None,
    }


@app.get("/api/state")
async def get_state() -> dict[str, Any]:
    """Snapshot puntual, util para depurar sin abrir un WebSocket."""
    return plant.frame()


@app.websocket("/ws/sensors")
async def sensors_ws(
    websocket: WebSocket,
    ticket: Annotated[str | None, Query()] = None,
    token: Annotated[str | None, Query()] = None,
) -> None:
    """
    Canal bidireccional.

    Servidor -> cliente:  frame de telemetria cada TICK_SECONDS.
    Cliente  -> servidor:  comandos JSON.

        {"action": "toggle_valve"}
        {"action": "set_valve", "value": true}
        {"action": "ping"}

    Exige identificacion desde la Fase 2: el navegador pide un vale de un
    solo uso a /api/ws-ticket y lo presenta aqui. Todavia no esta acotado a
    una partida porque la simulacion sigue siendo unica y global; en la
    Fase 3, cuando cada partida tenga la suya, lo estara.
    """
    if resolve_ws_user(token, ticket) is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Vale invalido")
        return

    await manager.connect(websocket)

    # Frame inicial inmediato: el dashboard no espera 1s en blanco.
    await _send(websocket, plant.frame_model())

    try:
        while True:
            raw = await websocket.receive_text()
            await _handle_command(websocket, raw)
    except WebSocketDisconnect:
        await manager.disconnect(websocket)
    except Exception:
        await manager.disconnect(websocket)
        with suppress(Exception):
            await websocket.close()


async def _send(websocket: WebSocket, message: ServerMessage) -> None:
    """Serializa un modelo del contrato y lo envia a un unico cliente."""
    await websocket.send_text(message.model_dump_json())


def _parse_command(raw: str) -> ClientCommand | ErrorMessage:
    """
    Valida un mando entrante contra el contrato.

    Devuelve el mando tipado, o el ErrorMessage que hay que responder. El
    texto de los errores se mantiene en claro porque el terminal retro del
    dashboard lo muestra tal cual al operario.
    """
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return ErrorMessage(message="JSON invalido")

    if not isinstance(payload, dict):
        return ErrorMessage(message="Se esperaba un objeto JSON")

    try:
        return COMMAND_ADAPTER.validate_python(payload)
    except ValidationError as exc:
        # Pydantic marca el fallo del discriminador con estos dos tipos, y con
        # `loc` vacio: la accion no existe o no viene. Cualquier otro fallo es
        # un mando conocido con datos invalidos.
        action = payload.get("action")
        tag_errors = {"union_tag_invalid", "union_tag_not_found"}
        if any(err["type"] in tag_errors for err in exc.errors()):
            return ErrorMessage(message=f"Accion desconocida: {action}")
        detail = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        return ErrorMessage(message=f"Mando invalido ({action}) — {detail}")


async def _handle_command(websocket: WebSocket, raw: str) -> None:
    """Procesa un comando entrante y confirma el resultado a todos."""
    command = _parse_command(raw)

    if isinstance(command, ErrorMessage):
        await _send(websocket, command)
        return

    if isinstance(command, PingCommand):
        await _send(websocket, PongMessage())
        return

    if isinstance(command, ToggleValveCommand):
        state = plant.toggle_valve()
    elif isinstance(command, SetValveCommand):
        state = plant.set_valve(command.value)
    else:  # pragma: no cover — la union esta cerrada por el discriminador
        await _send(websocket, ErrorMessage(message="Mando no implementado"))
        return

    # Acuse de recibo al emisor + telemetria fresca a todos los clientes,
    # para que el cambio de estado se vea sin esperar al siguiente tick.
    await _send(
        websocket,
        AckMessage(
            action=command.action,
            valve_open=state,
            message=f"VALVULA {'ABIERTA' if state else 'CERRADA'}",
        ),
    )
    await manager.broadcast(plant.frame())


# --------------------------------------------------------------------------
# Frontend embebido
#
# Si existe ./static (lo genera `make embed`, o lo empaqueta PyInstaller en
# sys._MEIPASS), el backend sirve la SPA compilada y todo el sistema queda en
# un unico proceso y un unico puerto. Sin ese directorio, el backend funciona
# como API pura y el frontend corre aparte con `pnpm run dev`.
#
# El montaje va al final, despues de /api y /ws: Starlette resuelve las rutas
# en orden de registro, asi que la API siempre gana sobre el catch-all.
# --------------------------------------------------------------------------


def _find_static() -> Path | None:
    """Localiza el frontend compilado, tanto en desarrollo como congelado."""
    candidates = []

    if bundle := getattr(sys, "_MEIPASS", None):  # binario PyInstaller
        candidates.append(Path(bundle) / "static")
    if override := os.environ.get("FRONTEND_DIST"):
        candidates.append(Path(override))

    here = Path(__file__).resolve().parent
    candidates.append(here / "static")
    candidates.append(here.parent / "frontend" / "dist")

    for path in candidates:
        if (path / "index.html").is_file():
            return path
    return None


def _cache_policy(path: str) -> str:
    """
    Cuanto puede guardarse cada cosa.

    Vite pone una huella del contenido en el nombre de todo lo que deja en
    `assets/`: si cambia el fichero, cambia el nombre. Eso se puede cachear
    un ano sin riesgo, y ademas conviene —es donde estan los megabytes—.

    Lo demas, `no-cache`: no significa «no lo guardes», significa «pregunta
    antes de usarlo». Con el ETag que ya manda Starlette la comprobacion
    cuesta un 304 vacio.
    """
    if path.startswith("assets/"):
        return "public, max-age=31536000, immutable"
    return "no-cache"


class SPAStaticFiles(StaticFiles):
    """
    Ficheros estaticos con reserva a index.html.

    El router de Vue usa el historial del navegador, asi que `/login` y
    `/register` son rutas del cliente sin ningun fichero detras. Sin esta
    reserva, entrar directamente por una de ellas —o simplemente recargar—
    devuelve 404.

    La reserva se limita a rutas *sin extension*: si falta `app-abc123.js`
    conviene que salga un 404 honesto y no un index.html con estado 200,
    que convertiria un despliegue incompleto en un error de JavaScript
    incomprensible.

    Las rutas de la API no llegan aqui: se registran antes, y Starlette
    resuelve en orden de registro.

    Tambien fija la politica de cache, que por defecto no existe. Sin ella
    el navegador aplica su propia heuristica y puede quedarse con un
    `index.html` viejo: como es el unico fichero sin huella en el nombre, y
    es justo el que dice que ficheros pedir, un despliegue nuevo se queda
    sin llegar. El sintoma no parece de cache —la aplicacion carga y
    funciona, simplemente es la de antes—, que es lo que lo hace dificil de
    reconocer desde el otro lado del teclado.
    """

    async def get_response(self, path: str, scope: Any) -> Response:
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404 and "." not in Path(path).name:
                response = await super().get_response("index.html", scope)
            else:
                raise

        response.headers["cache-control"] = _cache_policy(path)
        return response


STATIC_DIR = _find_static()

if STATIC_DIR is not None:
    app.mount("/", SPAStaticFiles(directory=str(STATIC_DIR), html=True), name="frontend")
else:

    @app.get("/")
    async def root() -> dict[str, Any]:
        return {
            "service": "Industrial RPG System",
            "mode": "solo API — compila el frontend con `make embed` para servirlo aqui",
            "websocket": "/ws/sensors",
        }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
    )
