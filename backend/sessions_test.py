"""
Prueba end-to-end de partidas.

Levanta el servidor, da de alta tres usuarios y ejerce el ciclo completo
con WebSockets reales: creacion con codigo, ocupacion de puestos, sala de
espera, mandos reservados al anfitrion, chat, ciclo de vida y —lo que de
verdad importa— **la reconexion a la misma butaca**.

    make sessions-test      # o bien:  python sessions_test.py
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import Any

from testdb import ephemeral_database

os.environ["DATABASE_URL"] = ephemeral_database()
os.environ["SECRET_KEY"] = "clave-de-prueba-no-usar-en-produccion"
os.environ.setdefault("ENVIRONMENT", "development")

import uvicorn  # noqa: E402
import websockets  # noqa: E402

import main  # noqa: E402
from sessions import CODE_ALPHABET, CODE_LENGTH  # noqa: E402


class Fallo(AssertionError):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise Fallo(message)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def start_server(port: int) -> uvicorn.Server:
    config = uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()
    deadline = time.time() + 20
    while not server.started:
        if time.time() > deadline:
            raise TimeoutError("el servidor no arranco a tiempo")
        time.sleep(0.05)
    return server


def call(
    base: str, method: str, path: str, payload: dict | None = None, *, token: str | None = None
) -> tuple[int, Any]:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(f"{base}{path}", data=data, method=method)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        return exc.code, json.loads(raw) if raw else {}


def register(base: str, name: str, email: str) -> str:
    status, body = call(
        base, "POST", "/api/auth/register",
        {"email": email, "display_name": name, "password": "turbina-caliente-42"},
    )
    check(status == 201, f"no se pudo dar de alta a {name}: {status} {body}")
    return str(body["access_token"])


async def recv_until(ws: Any, kind: str, timeout: float = 5.0) -> dict:
    """Descarta mensajes hasta encontrar el tipo buscado."""
    deadline = asyncio.get_event_loop().time() + timeout
    while True:
        remaining = deadline - asyncio.get_event_loop().time()
        if remaining <= 0:
            raise Fallo(f"no llego ningun mensaje '{kind}' a tiempo")
        raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
        message = json.loads(raw)
        if message.get("type") == kind:
            return message


async def recv_state(ws: Any, predicate: Any, timeout: float = 6.0) -> dict:
    """
    Espera un `session.state` que cumpla la condicion.

    Hace falta porque el socket acumula los estados de cada cambio previo:
    quedarse con el primero que llegue leeria una foto vieja.
    """
    deadline = asyncio.get_event_loop().time() + timeout
    while True:
        remaining = deadline - asyncio.get_event_loop().time()
        if remaining <= 0:
            raise Fallo("no llego ningun estado que cumpliera la condicion")
        raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
        message = json.loads(raw)
        if message.get("type") == "session.state" and predicate(message["session"]):
            return message


async def drain(ws: Any, seconds: float = 0.4) -> list[dict]:
    """
    Recoge lo que haya pendiente.

    Con tope de tiempo total, no solo por mensaje: el proceso emite a 5 Hz,
    asi que una ventana de espera nunca se queda vacia y esperar «a que no
    llegue nada» no terminaria jamas.
    """
    out: list[dict] = []
    deadline = asyncio.get_event_loop().time() + seconds
    while True:
        remaining = deadline - asyncio.get_event_loop().time()
        if remaining <= 0:
            return out
        try:
            raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
        except (TimeoutError, asyncio.TimeoutError):
            return out
        out.append(json.loads(raw))


async def expect_rejected(url: str, what: str) -> int:
    """
    Comprueba que el servidor rechaza la conexion, y que lo hace *bien*.

    Starlette responde 403 cuando el endpoint cierra antes de aceptar. Un
    500 tambien impide conectar, pero es un fallo del servidor, no una
    negativa: darlo por bueno esconderia el error.
    """
    try:
        async with websockets.connect(url):
            raise Fallo(f"se acepto la conexion: {what}")
    except Fallo:
        raise
    except websockets.exceptions.InvalidStatus as exc:
        code = exc.response.status_code
        check(code != 500, f"{what}: el servidor reviento (500) en vez de rechazar")
        return code
    except Exception:
        return 0


async def recv_where(ws: Any, kind: str, predicate: Any, timeout: float = 12.0) -> dict:
    """
    Espera un mensaje de ese tipo que ademas cumpla una condicion.

    Hace falta para todo lo del barrio: sus vistas se emiten una vez por
    segundo, asi que el socket siempre tiene una foto ANTERIOR esperando y
    quedarse con la primera que llegue leeria el estado de antes del mando.
    """
    deadline = asyncio.get_event_loop().time() + timeout
    while True:
        remaining = deadline - asyncio.get_event_loop().time()
        if remaining <= 0:
            raise Fallo(f"no llego ningun '{kind}' que cumpliera la condicion")
        raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
        message = json.loads(raw)
        if message.get("type") == kind and predicate(message):
            return message


async def connect(base_ws: str, base: str, code: str, token: str) -> Any:
    """Pide un vale y abre el canal de la partida."""
    status, body = call(base, "POST", f"/api/sessions/{code}/ticket", {}, token=token)
    check(status == 200, f"no se emitio vale: {status} {body}")
    return await websockets.connect(f"{base_ws}/api/sessions/{code}/ws?ticket={body['ticket']}")


async def run(port: int) -> None:
    base = f"http://127.0.0.1:{port}"
    base_ws = f"ws://127.0.0.1:{port}"

    host_token = register(base, "Ana Anfitriona", "ana@planta-a.com")
    p2_token = register(base, "Bruno Campo", "bruno@planta-a.com")
    p3_token = register(base, "Carla Control", "carla@planta-a.com")

    # --- 1. Creacion y codigo --------------------------------------------
    status, session = call(
        base, "POST", "/api/sessions",
        {"role": "comms_operator", "domain": None}, token=host_token,
    )
    check(status == 201, f"la creacion devolvio {status}: {session}")
    code = session["join_code"]
    check(len(code) == CODE_LENGTH, f"el codigo mide {len(code)}, se esperaban {CODE_LENGTH}")
    check(
        all(c in CODE_ALPHABET for c in code),
        f"el codigo {code} usa caracteres ambiguos",
    )
    check(not set(code) & set("ILO01"), f"el codigo {code} contiene caracteres confundibles")
    print(f"  creacion      codigo {code} · {CODE_LENGTH} caracteres sin I L O 0 1")

    # --- 2. Validacion de puestos ----------------------------------------
    status, body = call(
        base, "POST", "/api/sessions",
        {"role": "process_operator", "domain": None}, token=p2_token,
    )
    check(status == 422, f"campo sin dominio devolvio {status}")
    status, body = call(
        base, "POST", "/api/sessions",
        {"role": "comms_operator", "domain": "water"}, token=p2_token,
    )
    check(status == 422, f"comunicaciones con dominio devolvio {status}")
    print("  puestos       422 si campo va sin dominio o comunicaciones con el")

    # --- 3. Union --------------------------------------------------------
    status, body = call(
        base, "POST", "/api/sessions/join",
        {"join_code": code.lower(), "role": "process_operator", "domain": "water"},
        token=p2_token,
    )
    check(status == 200, f"la union devolvio {status}: {body}")
    check(len(body["slots"]) == 2, "la partida no tiene dos butacas")
    print("  union         200 (y el codigo se acepta en minusculas)")

    status, body = call(
        base, "POST", "/api/sessions/join",
        {"join_code": code, "role": "process_operator", "domain": "water"},
        token=p3_token,
    )
    check(status == 409, f"el puesto ocupado devolvio {status}: {body}")

    status, body = call(
        base, "POST", "/api/sessions/join",
        {"join_code": code, "role": "control_center", "domain": "water"},
        token=p3_token,
    )
    check(status == 200, f"la tercera union devolvio {status}: {body}")

    # Elena supervisa gas, y nadie opera gas en campo. Ese hueco es a
    # proposito: es lo que ejercita la calidad «sin conexion».
    p4_token = register(base, "Elena Gas", "elena@planta-a.com")
    status, body = call(
        base, "POST", "/api/sessions/join",
        {"join_code": code, "role": "control_center", "domain": "gas"},
        token=p4_token,
    )
    check(status == 200, f"la cuarta union devolvio {status}: {body}")
    print("  ocupacion     409 al pedir un puesto tomado; libre 200")

    # --- 4. Aislamiento entre partidas -----------------------------------
    outsider = register(base, "Dani Fuera", "dani@planta-a.com")
    status, body = call(base, "GET", f"/api/sessions/{code}", token=outsider)
    check(status == 404, f"un ajeno vio la partida: {status} {body}")
    print("  aislamiento   404 para quien no esta sentado (no 403: ni existe)")

    # --- 5. Vales de admision --------------------------------------------
    status, body = call(base, "POST", f"/api/sessions/{code}/ticket", {}, token=host_token)
    ticket = body["ticket"]
    ws_host = await websockets.connect(f"{base_ws}/api/sessions/{code}/ws?ticket={ticket}")
    await recv_until(ws_host, "session.state")

    http = await expect_rejected(
        f"{base_ws}/api/sessions/{code}/ws?ticket={ticket}", "vale reutilizado"
    )
    print(f"  vale          de un solo uso: el segundo intento devuelve {http}")

    http = await expect_rejected(f"{base_ws}/api/sessions/{code}/ws", "conexion sin vale")
    print(f"  admision      sin vale, conexion rechazada ({http})")

    # Un vale de esta partida no debe abrir el canal de otra.
    status, other = call(
        base, "POST", "/api/sessions", {"role": "comms_operator"}, token=outsider
    )
    check(status == 201, "no se pudo crear la partida ajena")
    status, body = call(
        base, "POST", f"/api/sessions/{other['join_code']}/ticket", {}, token=outsider
    )
    await expect_rejected(
        f"{base_ws}/api/sessions/{code}/ws?ticket={body['ticket']}", "vale de otra partida"
    )
    print("  acotacion     un vale de otra partida no abre este canal")

    # --- 6. Todos dentro --------------------------------------------------
    ws_p2 = await connect(base_ws, base, code, p2_token)
    ws_p3 = await connect(base_ws, base, code, p3_token)
    ws_p4 = await connect(base_ws, base, code, p4_token)
    state = await recv_state(
        ws_p4, lambda s: len(s["slots"]) == 4 and all(x["connected"] for x in s["slots"])
    )
    slots = state["session"]["slots"]
    check(len(slots) == 4, f"se esperaban 4 butacas, hay {len(slots)}")
    check(all(s["connected"] for s in slots), "alguna butaca figura desconectada")
    host_slots = [s for s in slots if s["is_host"]]
    check(len(host_slots) == 1, "deberia haber exactamente un anfitrion")
    print(f"  sala          4 butacas, todas en linea, anfitrion {host_slots[0]['display_name']}")

    # --- 7. Mandos reservados al anfitrion --------------------------------
    await ws_p2.send(json.dumps({"action": "start"}))
    error = await recv_until(ws_p2, "session.error")
    check("anfitrion" in error["message"], f"mensaje inesperado: {error['message']}")
    print(f"  autoridad     «{error['message']}»")

    await ws_host.send(json.dumps({"action": "start"}))
    error = await recv_until(ws_host, "session.error")
    check("Faltan por confirmar" in error["message"], f"mensaje inesperado: {error['message']}")
    print(f"  preparacion   «{error['message']}»")

    # --- 8. Confirmar y arrancar ------------------------------------------
    for ws in (ws_host, ws_p2, ws_p3, ws_p4):
        await ws.send(json.dumps({"action": "set_ready", "ready": True}))
    await asyncio.sleep(0.5)
    await drain(ws_host)

    await ws_host.send(json.dumps({"action": "start"}))
    state = await recv_state(ws_p3, lambda s: s["status"] == "running")
    check(state["session"]["started_at"] is not None, "no se registro el arranque")
    print("  arranque      todos confirmados -> running")

    # --- 8b. El proceso simulado llega a su operario ----------------------
    frame = await recv_until(ws_p2, "session.process", timeout=8.0)
    check(frame["domain"] == "water", f"llego el dominio {frame['domain']}")
    variables = {v["key"]: v for v in frame["variables"]}
    check("pressure" in variables and "flow" in variables, "faltan variables del proceso")
    check(
        variables["pressure"]["tag"] == "PT-102",
        f"etiqueta ISA inesperada: {variables['pressure']['tag']}",
    )
    print(
        f"  proceso       {frame['name']}: P={variables['pressure']['value']} bar "
        f"Q={variables['flow']['value']} m³/h ({len(frame['alarms'])} alarmas)"
    )

    # --- 8c. El centro de control NO ve el proceso en crudo ---------------
    # No es un filtro del cliente: el servidor no se lo envia. Lo suyo viene
    # por la barra de senales, con calidad y sello de origen.
    carla = await drain(ws_p3, seconds=1.5)
    leaked = [m for m in carla if m.get("type") == "session.process"]
    check(not leaked, f"el centro de control recibio {len(leaked)} fotos del proceso")
    print("  proyeccion    el centro de control no recibe la foto cruda del campo")

    # --- 8c-bis. El enlace arranca SIN configurar --------------------------
    # Con operario de comunicaciones, el enlace pasa a ser MQTT de verdad y
    # nace vacio: no llega nada hasta que alguien lo monta. Ese hueco es el
    # trabajo del puesto, y por eso el centro de control empieza a ciegas.
    blank = await recv_until(ws_p3, "session.control", timeout=8.0)
    check(blank["domain"] == "water", f"a Carla le llego {blank['domain']}")
    check(blank["link"]["protocol"] == "mqtt", f"protocolo {blank['link']['protocol']}")
    check(blank["link"]["state"] == "down", f"enlace en {blank['link']['state']} sin configurar")
    check(
        {tag["quality"] for tag in blank["tags"]} == {"not_connected"},
        "el centro de control ve datos con el enlace sin montar",
    )
    print("  enlace nuevo  MQTT sin configurar: el centro de control no ve nada")

    # La consola de comunicaciones llega a Ana, con la lista de puntos del
    # centro de control como documentacion.
    console = await recv_until(ws_host, "session.comms", timeout=8.0)
    check(console["domain"] == "water", f"consola de {console['domain']}")
    check(console["protocol"] == "mqtt", f"protocolo por defecto {console['protocol']}")
    check(len(console["available"]) == 4, f"{len(console['available'])} protocolos ofrecidos")
    # Ojo con el nombre: `base` ya es la URL del servidor en esta funcion.
    base_field = next(f for f in console["settings"] if f["key"] == "base_topic")
    check(base_field["value"] == "", "el enlace no nacio sin tema")
    check(len(console["expected"]) > 0, "no llego la lista de puntos del centro de control")
    correct_topic = console["expected"][0]["address"].rsplit("/", 1)[0]
    print(
        f"  consola       Ana recibe {len(console['available'])} protocolos y la lista "
        f"de puntos ({correct_topic}/…)"
    )

    # --- 8c-bis-2. Un tema equivocado: silencio, no error ------------------
    await ws_host.send(json.dumps({
        "action": "configure_link", "domain": "water",
        "settings": {"base_topic": "plant/water"}, "bindings": {},
    }))

    async def comms_where(predicate: Any, timeout: float = 15.0) -> dict:
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            msg = await recv_until(ws_host, "session.comms", timeout=10.0)
            if predicate(msg):
                return msg
        raise Fallo("la consola nunca llego al estado esperado")

    wrong = await comms_where(lambda m: m["counters"]["published"] > 20)
    check(wrong["counters"]["received"] == 0, f"recibio {wrong['counters']['received']} con tema malo")
    check(wrong["counters"]["errors"] == 0, "un tema equivocado genero errores; debe ser silencioso")
    check(wrong["health"]["state"] == "down", "el enlace figura arriba sin entregar nada")
    print(
        f"  tema erroneo  {wrong['counters']['published']} publicadas, "
        f"{wrong['counters']['received']} recibidas, {wrong['counters']['errors']} errores "
        "— sin aviso en ninguna parte"
    )

    # --- 8c-bis-3. El tema correcto: fluye ---------------------------------
    await ws_host.send(json.dumps({
        "action": "configure_link", "domain": "water",
        "settings": {"base_topic": correct_topic}, "bindings": {},
    }))

    async def control_where(predicate: Any, timeout: float = 20.0) -> dict:
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            msg = await recv_until(ws_p3, "session.control", timeout=10.0)
            if predicate(msg):
                return msg
        raise Fallo("el centro de control nunca recibio datos buenos")

    flowing = await control_where(lambda m: m["link"]["state"] == "established")
    good = [tag for tag in flowing["tags"] if tag["quality"] == "good"]
    check(len(good) > 0, "el enlace figura establecido pero sin puntos buenos")
    sample = next(tag for tag in flowing["tags"] if tag["tag"] == "PT-102")
    check(sample["source_ts"] is not None, "el dato llego sin sello de origen")
    print(
        f"  tema correcto {len(good)} puntos cruzan Mosquitto y llegan «good» "
        f"({sample['tag']}={sample['value']})"
    )

    # --- 8c-bis-4. Cortar el enlace ----------------------------------------
    await ws_host.send(json.dumps({
        "action": "link_action", "domain": "water", "operation": "disconnect",
    }))
    cut = await control_where(lambda m: m["link"]["state"] == "down")
    check(
        {tag["quality"] for tag in cut["tags"]} == {"not_connected"},
        "tras cortar siguen entregandose datos",
    )
    print("  corte         el centro de control se queda sin datos, no con los viejos")

    # Se restablece para que el resto de la prueba siga con planta viva.
    await ws_host.send(json.dumps({
        "action": "link_action", "domain": "water", "operation": "connect",
    }))
    await control_where(lambda m: m["link"]["state"] == "established")
    print("  reparacion    restablecido: los datos vuelven a fluir")

    # --- 8c-bis-5. Cambiar de protocolo ------------------------------------
    # Modbus tiene otro direccionamiento por completo: el enlace se rehace y
    # el centro de control vuelve a quedarse a ciegas hasta que se mapee.
    await ws_host.send(json.dumps({
        "action": "select_protocol", "domain": "water", "protocol": "modbus",
    }))
    modbus = await comms_where(lambda m: m["protocol"] == "modbus")
    columns = {f["key"] for f in modbus["bindings"][0]["fields"]}
    check(columns == {"register"}, f"columnas de Modbus inesperadas: {columns}")
    settings_keys = {f["key"] for f in modbus["settings"]}
    check(
        {"unit_id", "word_order"} <= settings_keys,
        f"ajustes de Modbus inesperados: {settings_keys}",
    )
    default_register = modbus["bindings"][0]["fields"][0]["value"]
    check(
        default_register.startswith("40"),
        f"el defecto no usa la numeracion de la documentacion: {default_register}",
    )
    print(
        f"  protocolo     cambiado a Modbus: la consola pasa a pedir «registro» "
        f"(defecto {default_register}, el de la documentacion)"
    )

    # Se vuelve a MQTT bien configurado para el resto de la prueba.
    await ws_host.send(json.dumps({
        "action": "select_protocol", "domain": "water", "protocol": "mqtt",
    }))
    await comms_where(lambda m: m["protocol"] == "mqtt")
    await ws_host.send(json.dumps({
        "action": "configure_link", "domain": "water",
        "settings": {"base_topic": correct_topic}, "bindings": {},
    }))
    await control_where(lambda m: m["link"]["state"] == "established")

    # --- 8c-ter. Un dominio con modelo pero sin nadie en campo ------------
    # Gas ya tiene fisica, pero nadie lo opera. Elena debe ver la lista
    # COMPLETA de puntos marcada sin conexion: una pantalla vacia no
    # distinguiria «no llega nada» de «no hay pantalla».
    offline = await recv_until(ws_p4, "session.control", timeout=8.0)
    check(offline["domain"] == "gas", f"a Elena le llego {offline['domain']}")
    check(offline["link"]["state"] == "down", f"enlace de gas en {offline['link']['state']}")
    check(len(offline["tags"]) > 0, "gas llego sin lista de puntos")
    qualities = {tag["quality"] for tag in offline["tags"]}
    check(qualities == {"not_connected"}, f"se esperaba todo sin conexion, llego {qualities}")
    check(
        all(tag["value"] is None for tag in offline["tags"]),
        "un punto sin conexion trae valor: nunca debe dar un numero creible",
    )
    tags = {tag["tag"] for tag in offline["tags"]}
    check("PT-201" in tags, f"faltan etiquetas de la ERM: {sorted(tags)}")
    print(
        f"  gas sin campo {len(offline['tags'])} puntos de la ERM listados, "
        "todos «not_connected» y sin valor"
    )

    # --- 8d. Accionar la planta -------------------------------------------
    def pressure_of(msg: dict) -> float:
        return next(v["value"] for v in msg["variables"] if v["key"] == "pressure")

    def flow_of(msg: dict) -> float:
        return next(v["value"] for v in msg["variables"] if v["key"] == "flow")

    before_frame = await recv_until(ws_p2, "session.process", timeout=8.0)
    p_before, q_before = pressure_of(before_frame), flow_of(before_frame)

    await ws_p2.send(json.dumps({"action": "actuate", "actuator": "valve_position", "value": 25}))

    deadline = asyncio.get_event_loop().time() + 20
    after_frame = before_frame
    while asyncio.get_event_loop().time() < deadline:
        after_frame = await recv_until(ws_p2, "session.process", timeout=8.0)
        if flow_of(after_frame) < q_before * 0.8:
            break

    p_after, q_after = pressure_of(after_frame), flow_of(after_frame)
    check(p_after > p_before, f"estrangular no subio la presion: {p_before} -> {p_after}")
    check(q_after < q_before, f"estrangular no bajo el caudal: {q_before} -> {q_after}")
    print(
        f"  acoplamiento  valvula a 25%:  P {p_before}→{p_after} bar  Q {q_before}→{q_after} m³/h"
    )

    # --- 8d-bis. Del campo al centro de control, alarma incluida ----------
    # Bruno para la bomba; la presion se hunde y la alarma salta tras su
    # retardo. Carla, que supervisa agua, la ve sin reconocer y la reconoce.
    await ws_p2.send(json.dumps({"action": "actuate", "actuator": "pump_run", "value": 0}))

    async def wait_alarm(state: str, timeout: float = 40.0) -> dict:
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            msg = await recv_until(ws_p3, "session.control", timeout=10.0)
            record = next(a for a in msg["alarms"] if a["key"] == "pressure_low")
            if record["state"] == state:
                return record
        raise Fallo(f"la alarma nunca llego al estado «{state}»")

    unack = await wait_alarm("unack")
    check(unack["active"], "la alarma figura inactiva estando en unack")
    check(unack["raised_at"] is not None, "no se registro cuando salto")
    print(
        f"  alarma        campo para la bomba → centro de control ve "
        f"«{unack['tag']} · {unack['label']}» sin reconocer"
    )

    # Reconocer es de quien supervisa: el campo no puede hacerlo por el.
    await ws_p2.send(json.dumps({"action": "ack_alarm", "domain": "water", "alarm": "pressure_low"}))
    denial = await recv_until(ws_p2, "session.error")
    check("centro de control" in denial["message"], f"mensaje inesperado: {denial['message']}")
    print(f"  autoridad     «{denial['message']}»")

    await ws_p3.send(json.dumps({"action": "ack_alarm", "domain": "water", "alarm": "pressure_low"}))
    acked = await wait_alarm("acked")
    check(acked["acked_by"] == "Carla Control", f"la reconocio {acked['acked_by']}")
    print(f"  reconocer     {acked['acked_by']} reconoce la alarma → estado «acked»")

    # --- 8d-quater. Reajuste de limites: quien supervisa, ajusta ---------
    # Mover un punto de consigna es maniobra de sala. Se comprueban las tres
    # cosas que la hacen honesta: que solo la sala puede, que un limite
    # imposible se rechaza, y que el CAMPO ve el limite nuevo — dos
    # pantallas con dos limites distintos para la misma alarma es la
    # discusion que nadie quiere tener por radio.
    await ws_p2.send(
        json.dumps({"action": "retune_alarm", "domain": "water", "alarm": "pressure_low",
                    "setpoint": 2.0})
    )
    denial = await recv_until(ws_p2, "session.error")
    check("centro de control" in denial["message"], f"mensaje inesperado: {denial['message']}")
    print(f"  ajuste        el campo no ajusta sus propios limites: «{denial['message']}»")

    await ws_p3.send(
        json.dumps({"action": "retune_alarm", "domain": "water", "alarm": "pressure_low",
                    "setpoint": 99.0})
    )
    denial = await recv_until(ws_p3, "session.error")
    check("escala" in denial["message"], f"no se rechazo por escala: {denial['message']}")
    print(f"  ajuste        fuera de escala rechazado: «{denial['message']}»")

    await ws_p3.send(
        json.dumps({"action": "retune_alarm", "domain": "water", "alarm": "pressure_low",
                    "setpoint": 2.0})
    )

    async def alarm_setpoint(ws: object, kind: str, timeout: float = 15.0) -> float:
        """El punto que ve una pantalla, sea la de sala o la del campo."""
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            msg = await recv_until(ws, kind, timeout=10.0)
            record = next((a for a in msg["alarms"] if a["key"] == "pressure_low"), None)
            if record is not None and record["setpoint"] == 2.0:
                return record["setpoint"]
        raise Fallo(f"el limite nuevo no llego a «{kind}»")

    await alarm_setpoint(ws_p3, "session.control")
    await alarm_setpoint(ws_p2, "session.process")
    print("  ajuste        Carla mueve el limite a 2.0 bar y lo ven las dos pantallas")

    # Y se puede deshacer sin recordar el numero de fabrica.
    await ws_p3.send(
        json.dumps({"action": "retune_alarm", "domain": "water", "alarm": "pressure_low",
                    "setpoint": None})
    )
    deadline = asyncio.get_event_loop().time() + 15
    restored = None
    while asyncio.get_event_loop().time() < deadline:
        msg = await recv_until(ws_p3, "session.control", timeout=10.0)
        record = next(a for a in msg["alarms"] if a["key"] == "pressure_low")
        if record["setpoint"] == record["default_setpoint"]:
            restored = record
            break
    check(restored is not None, "el limite no volvio al de fabrica")
    print(f"  ajuste        repuesto al de fabrica ({restored['default_setpoint']} bar)")

    # Bruno arranca de nuevo para dejar la planta en marcha.
    await ws_p2.send(json.dumps({"action": "actuate", "actuator": "pump_run", "value": 1}))

    # --- 8d-ter. Mandos supervisores: la via de vuelta ---------------------
    # Carla, desde el centro de control, manda sobre la planta de Bruno. La
    # orden recorre el MISMO enlace que los datos, en sentido contrario.
    control = await control_where(lambda m: m["link"]["state"] == "established")
    check(len(control["commands"]) > 0, "el centro de control no recibio puntos de mando")
    pump = next((c for c in control["commands"] if c["key"] == "pump_run"), None)
    check(pump is not None, "no llego el punto de mando de la bomba")
    print(f"  mandos        el centro recibe {len(control['commands'])} puntos mandables por el enlace")

    async def command_result(timeout: float = 15.0) -> dict:
        msg = await recv_until(ws_p3, "session.command_result", timeout=timeout)
        return msg["result"]

    # Con el enlace bueno, el mando llega y mueve la planta.
    await ws_p3.send(json.dumps({
        "action": "supervisory", "domain": "water", "actuator": "pump_run", "value": 0,
    }))
    ok = await command_result()
    check(ok["outcome"] == "delivered", f"el mando salio {ok['outcome']}: {ok['detail']}")
    check(ok["protocol"] == "mqtt", f"protocolo {ok['protocol']}")
    print(f"  mando ok      {ok['tag']}={ok['value']:g} → «{ok['detail'][:56]}»")

    # Y el campo lo nota: la bomba se para de verdad.
    feedback = {"value": 1.0}
    deadline = asyncio.get_event_loop().time() + 15
    while asyncio.get_event_loop().time() < deadline:
        frame = await recv_until(ws_p2, "session.process", timeout=10.0)
        feedback = next(v for v in frame["variables"] if v["key"] == "pump_feedback")
        if feedback["value"] < 0.5:
            break
    check(feedback["value"] < 0.5, "el mando no paro la bomba en el campo")
    print("  efecto        el campo ve la bomba parada: el mando movio la planta")

    await ws_p3.send(json.dumps({
        "action": "supervisory", "domain": "water", "actuator": "pump_run", "value": 1,
    }))
    await command_result()

    # --- 8d-quater. Sin enlace, el mando NO se pierde en silencio ---------
    # Es la asimetria de la fase: una lectura que falta se nota mirando la
    # antiguedad; un mando que no se ejecuta y nadie lo dice deja al centro
    # creyendo que el equipo esta donde no esta.
    await ws_host.send(json.dumps({
        "action": "link_action", "domain": "water", "operation": "disconnect",
    }))
    await control_where(lambda m: m["link"]["state"] == "down")

    await ws_p3.send(json.dumps({
        "action": "supervisory", "domain": "water", "actuator": "pump_run", "value": 0,
    }))
    failed = await command_result()
    check(failed["outcome"] == "rejected", f"con el enlace cortado salio {failed['outcome']}")
    check(failed["detail"], "el rechazo llego sin motivo")
    print(f"  sin enlace    RECHAZADO y con motivo: «{failed['detail']}»")

    await ws_host.send(json.dumps({
        "action": "link_action", "domain": "water", "operation": "connect",
    }))
    await control_where(lambda m: m["link"]["state"] == "established")

    # --- 8d-quinquies. Nadie manda la planta ajena -------------------------
    await ws_p2.send(json.dumps({
        "action": "supervisory", "domain": "water", "actuator": "pump_run", "value": 0,
    }))
    denial = await recv_until(ws_p2, "session.error")
    check("centro de control" in denial["message"], f"mensaje inesperado: {denial['message']}")
    print(f"  autoridad     «{denial['message']}»")

    # --- 8e. Nadie acciona la planta ajena ---------------------------------
    await ws_p3.send(json.dumps({"action": "actuate", "actuator": "valve_position", "value": 90}))
    error = await recv_until(ws_p3, "session.error")
    check("proceso" in error["message"].lower(), f"mensaje inesperado: {error['message']}")
    print(f"  autoridad     «{error['message']}»")

    # --- 8f. El barrio: un usuario llega con la partida ya en marcha ------
    # Es el ciclo entero de la medida avanzada, y lo importante es que son
    # TRES puestos distintos: el medidor se anuncia solo, comunicaciones lo
    # enruta y el centro de control decide. Ninguno de los tres puede hacer
    # el trabajo de los otros dos.
    p5_token = register(base, "Diana Usuaria", "diana@barrio.com")

    # Un puesto industrial no entra a mitad de turno...
    status, body = call(
        base, "POST", "/api/sessions/join",
        {"join_code": code, "role": "process_operator", "domain": "gas"},
        token=p5_token,
    )
    check(status == 409, f"un operario entro con la partida en marcha: {status} {body}")

    # ...y una acometida si, porque una acometida se conecta cuando se conecta.
    status, body = call(
        base, "POST", "/api/sessions/join",
        {"join_code": code, "role": "consumer", "premises": "conjunto"},
        token=p5_token,
    )
    check(status == 200, f"el usuario no pudo entrar en marcha: {status} {body}")
    diana = next(sl for sl in body["slots"] if sl["display_name"] == "Diana Usuaria")
    niu = diana["niu"]
    check(niu, "la butaca de usuario no trae NIU")
    print(f"  barrio        el operario recibe 409 y la acometida 200 · NIU {niu}")

    ws_p5 = await connect(base_ws, base, code, p5_token)
    casa = await recv_until(ws_p5, "session.home", timeout=12.0)
    check(casa["niu"] == niu, "el recibo llego con otro NIU")
    check(casa["state"] == "announced", f"un medidor nuevo entro como {casa['state']}")
    check(casa["topic"].endswith(niu), f"tema inesperado: {casa['topic']}")
    check(
        any(a["locked"] for a in casa["appliances"]),
        "una acometida sin consumo de base no tiene suelo contra el que medir",
    )
    print(
        f"  anuncio       publica en {casa['topic']} sin que nadie lo escuche · "
        f"{len(casa['appliances'])} usos"
    )

    # La cabecera todavia NO lo ve: ese hueco es el puesto de comunicaciones.
    vista = await recv_until(ws_p3, "session.ami", timeout=12.0)
    check(
        all(m["niu"] != niu for m in vista["meters"]),
        "la cabecera descubrio un medidor que nadie habia enrutado",
    )

    # Ni el usuario se enruta a si mismo, ni comunicaciones se da de alta.
    await ws_p5.send(json.dumps({"action": "route_meter", "niu": niu}))
    denial = await recv_until(ws_p5, "session.error")
    check("comunicaciones" in denial["message"], f"mensaje inesperado: {denial['message']}")
    await ws_host.send(json.dumps({"action": "authorize_meter", "niu": niu, "allow": True}))
    denial = await recv_until(ws_host, "session.error")
    check("centro de control" in denial["message"], f"mensaje inesperado: {denial['message']}")
    print("  autoridad     ni el usuario se enruta solo ni comunicaciones da de alta")

    # Y sin enrutar no se puede resolver: no es que no se quiera, es que no llega.
    await ws_p3.send(json.dumps({"action": "authorize_meter", "niu": niu, "allow": True}))
    denial = await recv_until(ws_p3, "session.error")
    check("enrutado" in denial["message"], f"mensaje inesperado: {denial['message']}")

    # Comunicaciones lo enruta -> aparece en la cabecera, pendiente de alta.
    altas = await recv_until(ws_host, "session.enrolment", timeout=12.0)
    check(
        any(m["niu"] == niu for m in altas["announced"]),
        "el medidor nuevo no salio en la cola de altas",
    )
    await ws_host.send(json.dumps({"action": "route_meter", "niu": niu}))
    vista = await recv_where(
        ws_p3, "session.ami",
        lambda m: any(x["niu"] == niu and x["state"] == "pending" for x in m["meters"]),
    )
    print("  enrutado      la cabecera lo descubre y queda pendiente de alta")

    # El centro de control resuelve. Y el usuario se entera en su recibo.
    await ws_p3.send(json.dumps({"action": "authorize_meter", "niu": niu, "allow": True}))
    casa = await recv_where(ws_p5, "session.home", lambda m: m["state"] == "authorized")
    print(f"  alta          Carla Control autoriza el NIU {niu}; el recibo lo dice")

    # Enciende la ducha: agua y kilovatios a la vez, y la sala lo mide.
    await ws_p5.send(json.dumps({"action": "appliance", "appliance": "ducha", "on": True}))
    casa = await recv_where(
        ws_p5, "session.home",
        lambda m: any(a["key"] == "ducha" and a["on"] for a in m["appliances"]),
    )
    vista = await recv_where(
        ws_p3, "session.ami",
        lambda m: next(b for b in m["balance"] if b["domain"] == "water")["measured"] > 0,
    )
    agua = next(b for b in vista["balance"] if b["domain"] == "water")
    mio = next(m for m in vista["meters"] if m["niu"] == niu)
    consumo = next(d for d in mio["demand"] if d["domain"] == "water")
    check(consumo["instant"] > 0, "la ducha no llego al medidor")
    check(
        agua["delivered"] >= agua["measured"],
        "no se puede medir mas de lo que se entrega",
    )
    check(agua["unmetered"] > 0, "los automatas sin alta tienen que estar en la perdida")
    print(
        f"  balance       entregado {agua['delivered']:.1f} · medido {agua['measured']:.1f} · "
        f"sin medir {agua['unmetered']:.1f} m³/h ({agua['index']:.0f} % de perdida)"
    )

    # Rechazar no corta el servicio: deja el mismo consumo sin medir. Se
    # enruta primero un automata, porque solo se puede rechazar lo que la
    # cabecera ha llegado a descubrir.
    altas = await recv_until(ws_host, "session.enrolment", timeout=12.0)
    bot = next(m for m in altas["announced"] if m["is_bot"])
    await ws_host.send(json.dumps({"action": "route_meter", "niu": bot["niu"]}))
    vista = await recv_where(
        ws_p3, "session.ami",
        lambda m: any(x["niu"] == bot["niu"] and x["state"] == "pending" for x in m["meters"]),
    )
    otro = next(m for m in vista["meters"] if m["niu"] == bot["niu"])
    antes = otro["demand"][0]
    await ws_p3.send(
        json.dumps({"action": "authorize_meter", "niu": otro["niu"], "allow": False})
    )
    vista = await recv_where(
        ws_p3, "session.ami",
        lambda m: any(x["niu"] == otro["niu"] and x["state"] == "rejected" for x in m["meters"]),
    )
    rechazado = next(m for m in vista["meters"] if m["niu"] == otro["niu"])
    check(
        rechazado["demand"][0]["instant"] >= 0,
        "un medidor rechazado tiene que seguir publicando su consumo",
    )
    print(
        f"  rechazo       {rechazado['display_name']} sigue consumiendo sin medida "
        f"(antes {antes['instant']:.2f}, ahora {rechazado['demand'][0]['instant']:.2f} "
        f"{antes['unit']})"
    )

    # --- 9. Cambio de puesto con la partida en marcha ---------------------
    await ws_p2.send(json.dumps({"action": "set_seat", "role": "control_center", "domain": "gas"}))
    error = await recv_until(ws_p2, "session.error")
    check("sala de espera" in error["message"], f"mensaje inesperado: {error['message']}")
    print(f"  puestos       «{error['message']}»")

    # --- 10. Chat ---------------------------------------------------------
    await ws_p2.send(json.dumps({"action": "chat", "text": "presion subiendo en agua"}))
    chat = await recv_until(ws_p3, "session.chat")
    check(chat["text"] == "presion subiendo en agua", "el chat llego alterado")
    check(chat["display_name"] == "Bruno Campo", "el chat llego sin autor correcto")
    print(f"  chat          «{chat['display_name']}: {chat['text']}» difundido a todos")

    # --- 11. RECONEXION A LA MISMA BUTACA ---------------------------------
    before = next(s for s in state["session"]["slots"] if s["display_name"] == "Bruno Campo")

    await ws_p2.close()
    state = await recv_state(
        ws_host,
        lambda s: not next(x for x in s["slots"] if x["display_name"] == "Bruno Campo")["connected"],
    )
    dropped = next(s for s in state["session"]["slots"] if s["display_name"] == "Bruno Campo")
    check(dropped["id"] == before["id"], "la butaca desaparecio al desconectar")
    print("  caida         la butaca se conserva, marcada como desconectada")

    ws_p2 = await connect(base_ws, base, code, p2_token)
    state = await recv_until(ws_p2, "session.state")
    after = next(s for s in state["session"]["slots"] if s["display_name"] == "Bruno Campo")
    check(after["id"] == before["id"], f"butaca distinta: {before['id']} -> {after['id']}")
    check(after["role"] == before["role"], "cambio el rol al reconectar")
    check(after["domain"] == before["domain"], "cambio el dominio al reconectar")
    check(after["ready"] == before["ready"], "se perdio el estado de preparacion")
    check(after["connected"], "no figura conectado tras volver")
    check(state["session"]["status"] == "running", "la partida no seguia en marcha")
    print(f"  reconexion    misma butaca {after['id'][:8]}… con rol, dominio y estado intactos")

    # --- 12. Pausa y reanudacion ------------------------------------------
    await ws_host.send(json.dumps({"action": "pause"}))
    await recv_state(ws_p3, lambda s: s["status"] == "paused")
    await ws_host.send(json.dumps({"action": "resume"}))
    await recv_state(ws_p3, lambda s: s["status"] == "running")
    print("  ciclo         running -> paused -> running")

    # --- 13. Cierre -------------------------------------------------------
    await ws_host.send(json.dumps({"action": "end"}))
    closed = await recv_until(ws_p3, "session.closed")
    check("anfitrion" in closed["reason"], f"motivo inesperado: {closed['reason']}")

    status, body = call(base, "GET", f"/api/sessions/{code}", token=host_token)
    check(status == 404, f"el codigo sigue vivo tras cerrar: {status}")
    print(f"  cierre        «{closed['reason']}» y el codigo {code} queda liberado")

    for ws in (ws_host, ws_p2, ws_p3, ws_p4):
        await ws.close()

    # --- 13-bis. Mesa completa: tres procesos a la vez --------------------
    await full_table(base, base_ws)

    # --- 14. El canal de telemetria ya no esta abierto --------------------
    await expect_rejected(f"{base_ws}/ws/sensors", "telemetria sin vale")

    status, body = call(base, "POST", "/api/ws-ticket", None, token=host_token)
    check(status == 200, f"no se emitio vale de telemetria: {status}")
    async with websockets.connect(f"{base_ws}/ws/sensors?ticket={body['ticket']}") as ws:
        frame = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        check(frame["type"] == "telemetry", f"llego {frame['type']}")
    print("  telemetria    sin vale rechazada; con vale, frames como siempre")


async def full_table(base: str, base_ws: str) -> None:
    """
    Una partida con los tres dominios de campo a la vez.

    Es el entregable de la Fase 7: tres fisicas distintas corriendo en el
    mismo bucle, cada operario viendo la suya y solo la suya.
    """
    tokens = {
        name: register(base, name, f"{name.split()[0].lower()}-mesa@planta-a.com")
        for name in ("Fede Agua", "Gema Gas", "Hugo Energia")
    }

    status, session = call(
        base, "POST", "/api/sessions",
        {"role": "process_operator", "domain": "water"}, token=tokens["Fede Agua"],
    )
    check(status == 201, f"no se creo la partida de mesa completa: {status}")
    code = session["join_code"]

    for name, domain in (("Gema Gas", "gas"), ("Hugo Energia", "energy")):
        status, body = call(
            base, "POST", "/api/sessions/join",
            {"join_code": code, "role": "process_operator", "domain": domain},
            token=tokens[name],
        )
        check(status == 200, f"{name} no pudo sentarse en {domain}: {status} {body}")

    sockets = {}
    for name in tokens:
        sockets[name] = await connect(base_ws, base, code, tokens[name])
    for ws in sockets.values():
        await ws.send(json.dumps({"action": "set_ready", "ready": True}))
    await asyncio.sleep(0.6)
    await sockets["Fede Agua"].send(json.dumps({"action": "start"}))

    # Cada operario recibe su proceso, y solo el suyo.
    seen = {}
    for name, expected_domain in (
        ("Fede Agua", "water"), ("Gema Gas", "gas"), ("Hugo Energia", "energy")
    ):
        frame = await recv_until(sockets[name], "session.process", timeout=15.0)
        check(
            frame["domain"] == expected_domain,
            f"{name} recibio {frame['domain']} en vez de {expected_domain}",
        )
        seen[expected_domain] = frame

        others = await drain(sockets[name], seconds=1.2)
        intrusos = {
            m["domain"] for m in others
            if m.get("type") == "session.process" and m["domain"] != expected_domain
        }
        check(not intrusos, f"{name} recibio tambien {intrusos}")

    check(len(seen) == 3, f"solo arrancaron {len(seen)} procesos")
    resumen = " · ".join(
        f"{d}: {len(f['variables'])} var/{len(f['alarms'])} alarmas" for d, f in sorted(seen.items())
    )
    print(f"  mesa completa 3 procesos simultaneos — {resumen}")

    await sockets["Fede Agua"].send(json.dumps({"action": "end"}))
    for ws in sockets.values():
        await ws.close()


def main_() -> int:
    port = free_port()
    server = start_server(port)
    try:
        asyncio.run(run(port))
    except Fallo as exc:
        print(f"  FALLO: {exc}", file=sys.stderr)
        return 1
    finally:
        server.should_exit = True
    return 0


if __name__ == "__main__":
    raise SystemExit(main_())
