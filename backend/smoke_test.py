"""
Prueba de humo end-to-end del backend.

Arranca uvicorn en un puerto libre, abre un WebSocket real contra
/ws/sensors y comprueba el contrato completo: telemetria periodica,
coherencia de la conversion binaria y acuse de recibo de los mandos.

    make smoke          # o bien:  python smoke_test.py
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
import threading
import time
import urllib.request

# El canal exige identificacion desde la Fase 2, asi que la prueba necesita
# una cuenta y, por tanto, una base de datos propia.
from testdb import ephemeral_database

os.environ["DATABASE_URL"] = ephemeral_database()
os.environ["SECRET_KEY"] = "clave-de-prueba-no-usar-en-produccion"
os.environ.setdefault("ENVIRONMENT", "development")

import uvicorn  # noqa: E402
import websockets  # noqa: E402

import main  # noqa: E402


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(port: int) -> uvicorn.Server:
    config = uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()

    deadline = time.time() + 15
    while not server.started:
        if time.time() > deadline:
            raise TimeoutError("el servidor no arranco a tiempo")
        time.sleep(0.05)
    return server


def access_token(port: int) -> str:
    """Da de alta un operario y devuelve su token de acceso."""
    payload = json.dumps(
        {
            "email": "humo@planta-a.com",
            "display_name": "Prueba de humo",
            "password": "turbina-caliente-42",
        }
    ).encode()
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/auth/register", data=payload, method="POST"
    )
    request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request) as response:
        return str(json.loads(response.read())["access_token"])


async def probe(port: int) -> None:
    # El navegador usa un vale de un solo uso; aqui vale el token de acceso
    # directo, que ahorra una peticion y ejerce el mismo control.
    uri = f"ws://127.0.0.1:{port}/ws/sensors?token={access_token(port)}"
    async with websockets.connect(uri) as ws:
        # --- 1. Telemetria ------------------------------------------------
        frame = json.loads(await ws.recv())
        assert frame["type"] == "telemetry", frame
        for key in ("pressure", "temperature", "valve_open", "temperature_binary"):
            assert key in frame, f"falta el campo {key}"
        print(f"  telemetria    T={frame['temperature']:.1f}C  P={frame['pressure']:.1f}PSI")

        # --- 2. Conversion binaria ---------------------------------------
        binary = frame["temperature_binary"]
        assert len(binary) == 8, f"se esperaban 8 bits, llegaron {len(binary)}"
        assert int(binary, 2) == round(frame["temperature"]), (
            f"{binary} no representa a {frame['temperature']}"
        )
        print(f"  binario       {round(frame['temperature'])} → {binary}")

        # --- 3. Mando de la valvula ---------------------------------------
        before = frame["valve_open"]
        await ws.send(json.dumps({"action": "toggle_valve"}))
        ack = json.loads(await ws.recv())
        assert ack["type"] == "ack", ack
        assert ack["valve_open"] is not before, "la valvula no cambio de estado"
        print(f"  mando         {ack['message']}")

        # --- 4. Rechazo de acciones desconocidas --------------------------
        await ws.send(json.dumps({"action": "no_existe"}))
        while True:
            reply = json.loads(await ws.recv())
            if reply["type"] != "telemetry":
                break
        assert reply["type"] == "error", reply
        print(f"  validacion    {reply['message']}")


def main_() -> int:
    port = free_port()
    server = start_server(port)
    try:
        asyncio.run(probe(port))
    except AssertionError as exc:
        print(f"  FALLO: {exc}", file=sys.stderr)
        return 1
    finally:
        server.should_exit = True
    return 0


if __name__ == "__main__":
    raise SystemExit(main_())
