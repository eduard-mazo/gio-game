"""
Una mesa completa para probar con un solo navegador.

El sistema son cuatro puestos que se necesitan entre si: sin operario de
campo no hay proceso que supervisar, sin comunicaciones el centro de
control mira una pantalla en blanco y sin usuarios no hay a quien perderle
el agua. Probar cualquier cosa exigia cuatro navegadores, cuatro cuentas y
cuatro sesiones abiertas, y eso convierte «voy a mirar una pantalla» en
diez minutos de montaje.

Esto sienta a los demas por ti. Da de alta unas cuentas de desarrollo,
ocupa las butacas que queden libres, las marca listas y **se queda
conectado** hasta que pulses Ctrl-C. Tu abres el navegador, entras con la
cuenta que sale impresa y le das a Empezar.

    make mesa                       partida nueva, tu de anfitrion
    make mesa CODE=ABC234           llena una que ya tengas abierta
    make mesa SEAT=comms_operator   elige tu butaca (con DOMAIN si aplica)
    make mesa COMMS=off             deja comunicaciones libre (nadie enruta)

Por que tu eres el anfitrion
----------------------------
Porque el panel del instructor —inyectar averias, romper una acometida,
meter mas automatas— es del anfitrion, y es justo lo que hace falta para
probar algo. Si el guion creara la partida y te dejara de invitado,
tendrias una mesa llena y ningun mando.

Esto NO es una prueba: no comprueba nada ni falla si algo va mal. Es un
atajo de escritorio, y por eso vive fuera de `make test`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any

import websockets

# Cuentas de desarrollo. Fijas a proposito: repetir `make mesa` reutiliza
# las mismas en vez de llenar la base de gente nueva cada vez.
PASSWORD = "mesa-de-pruebas-42"
# `.local` y `.test` los rechaza el validador de correo por ser dominios
# reservados, asi que se usa uno con TLD de verdad. Nadie va a escribir a
# estas direcciones: solo tienen que ser sintacticamente validas y obvias.
DOMAIN_SUFFIX = "@mesa.dev"

# La mesa que se monta. No estan los tres puestos del centro de control:
# uno lo ocupas tu y los otros dos se dejan libres a proposito, para poder
# cambiarse a ellos desde la sala de espera y ver el mismo proceso desde
# otro dominio.
TABLE: tuple[dict[str, Any], ...] = (
    {"name": "Bruno Campo", "role": "process_operator", "domain": "water"},
    {"name": "Beatriz Campo", "role": "process_operator", "domain": "gas"},
    {"name": "Benito Campo", "role": "process_operator", "domain": "energy"},
    {"name": "Rosa Rincon", "role": "consumer", "premises": "vivienda"},
    {"name": "Taller Elias", "role": "consumer", "premises": "comercio"},
)

# Comunicaciones es la butaca que mas cambia la partida, y por eso su
# figurante es el unico que TRABAJA en vez de solo ocupar sitio.
#
# En cuanto hay alguien sentado ahi —conectado o no— el enlace deja de ser
# directo y pasa a MQTT de verdad, que empieza sin configurar: no llega un
# solo dato al centro de control hasta que alguien pone el tema base. Y solo
# desde esa butaca se enrutan los medidores, asi que sin ella el centro de
# control no ve NUNCA una acometida, por muchos usuarios que haya.
#
# Las dos mitades se sostienen: dejarla vacia mata la medida avanzada,
# sentar a un pasmarote mata el enlace. Asi que Dora monta el enlace y
# enruta las altas, que es exactamente lo que hace el puesto — y lo hace
# leyendo la pantalla, no por la puerta de atras: el tema base sale de la
# lista de puntos que el centro de control espera recibir, que es la misma
# que mira un jugador.
#
# Con `COMMS=off` se deja libre, para hacer tu ese trabajo desde otra
# butaca o para ver que pasa cuando nadie lo hace.
COMMS_SEAT: dict[str, Any] = {"name": "Dora Enlace", "role": "comms_operator"}


class Aviso(RuntimeError):
    """Algo que el usuario tiene que arreglar, no una traza."""


def muerto(base: str) -> str:
    """
    El puerto acepta la conexion y nadie contesta.

    Casi siempre es el mismo caso, y no se adivina mirando: un `uvicorn
    --reload` de un `make dev` anterior se quedo huerfano. El supervisor
    conserva el socket y su worker ya no existe, asi que el puerto sigue
    aceptando conexiones y detras no hay nadie. Desde fuera se parece a un
    servidor lento, y por eso conviene decir en voz alta que no lo es.

    Y se manda a `make free-ports` en vez de a un `kill`, porque un `kill` a
    secas NO lo mata: el supervisor captura SIGTERM, marca que hay que salir
    y se queda esperando a que termine un worker que ya esta muerto. Hace
    falta SIGKILL, que no se puede capturar.
    """
    port = base.rsplit(":", 1)[-1].rstrip("/")
    return (
        f"{base} acepta la conexion pero no contesta.\n"
        f"  Suele ser un uvicorn huerfano de un `make dev` anterior: el\n"
        f"  supervisor conserva el puerto y su worker ya no existe.\n\n"
        f"  Liberarlo:  make free-ports   (un `kill` a secas no lo mata: el\n"
        f"              supervisor espera a un worker que ya murio, y para eso\n"
        f"              hace falta SIGKILL)\n"
        f"  Quien es:   ss -ltnp 'sport = :{port}'"
    )


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------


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
        with urllib.request.urlopen(request, timeout=10) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        return exc.code, json.loads(raw) if raw else {}
    except TimeoutError as exc:
        raise Aviso(muerto(base)) from exc
    except urllib.error.URLError as exc:
        # Un URLError envuelve dos cosas muy distintas: que no haya nadie
        # detras del puerto y que haya alguien que no conteste. Se separan
        # porque se arreglan de forma distinta.
        if isinstance(exc.reason, TimeoutError):
            raise Aviso(muerto(base)) from exc
        raise Aviso(
            f"No hay nadie escuchando en {base} ({exc.reason}).\n"
            f"  Levanta el servidor primero:  make dev"
        ) from exc


def account(base: str, name: str) -> tuple[str, str]:
    """
    Da de alta la cuenta, o entra con ella si ya existia.

    Devuelve (token, correo). El correo se imprime para la unica cuenta que
    alguien va a teclear: la tuya.
    """
    email = name.lower().replace(" ", ".") + DOMAIN_SUFFIX
    status, body = call(
        base, "POST", "/api/auth/register",
        {"email": email, "display_name": name, "password": PASSWORD},
    )
    if status == 409:
        status, body = call(base, "POST", "/api/auth/login", {"email": email, "password": PASSWORD})
    if status not in (200, 201):
        raise Aviso(f"no se pudo preparar la cuenta de {name}: {status} {body}")
    return str(body["access_token"]), email


# --------------------------------------------------------------------------
# Butacas
# --------------------------------------------------------------------------


def join(base: str, code: str, token: str, seat: dict[str, Any]) -> bool:
    """
    Ocupa la butaca por HTTP. Devuelve si ha quedado sentado.

    Hay que pasar por aqui antes del socket: el vale de admision solo se
    emite a quien ya tiene butaca, y quien no juega la partida recibe un 404
    —no un 403— porque no tiene por que enterarse de que existe.
    """
    status, body = call(
        base, "POST", "/api/sessions/join",
        {
            "join_code": code,
            "role": seat["role"],
            "domain": seat.get("domain"),
            "premises": seat.get("premises"),
        },
        token=token,
    )
    if status == 409:
        return False
    if status != 200:
        raise Aviso(f"no se pudo ocupar {seat['role']}: {status} {body}")
    return True


async def sit(base: str, base_ws: str, code: str, token: str, seat: dict[str, Any]) -> Any:
    """
    Abre el canal de quien ya tiene butaca, la ajusta y la da por lista.

    El `set_seat` no sobra aunque el alta por HTTP ya trajera el puesto: en
    la sala de espera el predio de un usuario **no se guarda al entrar** —se
    elige despues— y sin esto todas las acometidas serian viviendas.

    El socket se queda abierto. Una butaca sobrevive a la desconexion, pero
    se marca «sin conexion», y una sala llena de gente desconectada se lee
    como una sala rota.
    """
    status, body = call(base, "POST", f"/api/sessions/{code}/ticket", {}, token=token)
    if status != 200:
        raise Aviso(f"no se emitio vale para {code}: {status} {body}")

    ws = await websockets.connect(f"{base_ws}/api/sessions/{code}/ws?ticket={body['ticket']}")
    await ws.send(json.dumps({
        "action": "set_seat",
        "role": seat["role"],
        "domain": seat.get("domain"),
        "premises": seat.get("premises"),
    }))
    await ws.send(json.dumps({"action": "set_ready", "ready": True}))
    return ws


async def keep(ws: Any) -> None:
    """Escucha y tira. Solo existe para que el socket siga vivo."""
    try:
        async for _ in ws:
            pass
    except Exception:
        pass


async def operate_comms(ws: Any, report: list[str]) -> None:
    """
    Hace el trabajo del puesto de comunicaciones: monta el enlace y enruta.

    Monta el enlace leyendo la consola, igual que un jugador. Cada punto que
    el centro de control espera viene con su direccion completa —
    `irs/<codigo>/<dominio>/<sufijo>`— y el tema base es esa direccion sin el
    ultimo tramo. Los sufijos ya vienen bien por defecto, asi que con el tema
    base puesto el enlace entrega.

    Y enruta cada medidor anunciado. Enrutar es suscribir la cabecera a su
    tema: hasta que pasa, el equipo publica al vacio y el centro de control
    no puede ni descubrirlo. Sin esto la consola de medida avanzada se queda
    vacia toda la partida por muchos usuarios que haya en la mesa.

    Lo que NO hace es dar de alta a nadie. Esa decision es del centro de
    control, o sea tuya, y es la que el ejercicio viene a plantear.
    """
    montados: set[str] = set()
    enrutados: set[str] = set()
    try:
        async for raw in ws:
            message = json.loads(raw)
            kind = message.get("type")

            if kind == "session.comms" and message["domain"] not in montados:
                expected = message.get("expected") or []
                if not expected:
                    continue
                base = expected[0]["address"].rsplit("/", 1)[0]
                await ws.send(json.dumps({
                    "action": "configure_link",
                    "domain": message["domain"],
                    "settings": {"base_topic": base},
                    "bindings": {},
                }))
                montados.add(message["domain"])
                report.append(f"enlace {message['domain']} sobre {base}")

            elif kind == "session.enrolment":
                for meter in message.get("announced", []):
                    if meter["niu"] in enrutados:
                        continue
                    enrutados.add(meter["niu"])
                    await ws.send(json.dumps({
                        "action": "route_meter", "niu": meter["niu"],
                    }))
                    report.append(f"enrutado NIU {meter['niu']} · {meter['display_name']}")
    except Exception:
        pass


# --------------------------------------------------------------------------


def wait_for(base: str, seconds: float = 25.0) -> None:
    """
    Espera a que la API conteste, sin dar la lata mientras.

    Lanzar `make dev` en una terminal y `make mesa` en la otra a los dos
    segundos es lo normal, y el servidor tarda un poco mas que eso en
    arrancar. Rendirse a la primera negativa convertiria una carrera en un
    error, asi que se insiste un rato — pero solo ante «no hay nadie»: si
    hay alguien que no contesta, el problema no lo arregla esperar.
    """
    deadline = time.monotonic() + seconds
    avisado = False
    while True:
        try:
            urllib.request.urlopen(f"{base}/api/sessions/catalogue/premises", timeout=8).close()
            return
        except urllib.error.HTTPError:
            return  # contesta, aunque sea para negarse: esta vivo
        except TimeoutError as exc:
            raise Aviso(muerto(base)) from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise Aviso(muerto(base)) from exc
            if time.monotonic() >= deadline:
                raise Aviso(
                    f"No hay nadie escuchando en {base} ({exc.reason}).\n"
                    f"  Levanta el servidor primero:  make dev"
                ) from exc
            if not avisado:
                print(f"  Esperando a que {base} arranque…")
                avisado = True
            time.sleep(1.0)


async def narrate(report: list[str]) -> None:
    """
    Va contando lo que hace comunicaciones, segun lo hace.

    Sin esto la mesa parece quieta mientras por debajo se monta el enlace y
    se enrutan las altas, y quien mira la terminal no sabe si tiene que
    esperar o si algo se ha colgado.
    """
    dicho = 0
    while True:
        await asyncio.sleep(0.5)
        while dicho < len(report):
            print(f"    comunicaciones  {report[dicho]}")
            dicho += 1


async def run(args: argparse.Namespace) -> int:
    base = args.api.rstrip("/")
    base_ws = "ws" + base[4:] if base.startswith("http") else base

    wait_for(base)
    you_token, you_email = account(base, "Tu Mismo")
    your_seat = {"role": args.seat, "domain": args.domain, "premises": args.premises}

    # --- La partida --------------------------------------------------------
    if args.code:
        # No se puede mirar una partida desde fuera, asi que no se mira: se
        # prueba a sentar a cada uno y el que rebote es que ya tenia dueno.
        code = args.code.upper().replace("-", "").replace(" ", "")
    else:
        status, session = call(
            base, "POST", "/api/sessions",
            {**your_seat, "scenario": args.scenario}, token=you_token,
        )
        if status != 201:
            raise Aviso(f"no se pudo crear la partida: {status} {session}")
        code = str(session["join_code"])

    sockets: list[Any] = []
    seated: list[str] = []
    ocupadas: list[str] = []
    try:
        # Tu butaca, confirmada por adelantado para que puedas empezar en
        # cuanto entres. El socket se cierra: el navegador va a abrir otro.
        if not args.code:
            ws = await sit(base, base_ws, code, you_token, your_seat)
            await asyncio.sleep(0.4)
            await ws.close()

        mesa = list(TABLE)
        if args.comms and args.seat != "comms_operator":
            mesa.append(COMMS_SEAT)
        comms_ws: Any = None

        for seat in mesa:
            label = seat["role"] + (f" · {seat['domain']}" if seat.get("domain") else "")
            token, _ = account(base, seat["name"])
            if not join(base, code, token, seat):
                ocupadas.append(label)
                continue
            ws = await sit(base, base_ws, code, token, seat)
            sockets.append(ws)
            if seat["role"] == "comms_operator":
                comms_ws = ws
            seated.append(f"{seat['name']:<16}{label}")
            # Un respiro entre altas: el servidor difunde el estado entero a
            # cada cambio y encadenarlos sin pausa solo produce ruido.
            await asyncio.sleep(0.2)

        pretty = f"{code[:3]} {code[3:]}" if len(code) == 6 else code
        print()
        print(f"  Partida     {pretty}")
        print(f"  Entra en    {args.web.rstrip('/')}/sessions/{code}")
        if not args.code:
            print(f"  Cuenta      {you_email}  ·  {PASSWORD}")
            print(f"  Tu butaca   {args.seat}" + (f" · {args.domain}" if args.domain else ""))
            print("              eres el anfitrion: tuyo es el panel del instructor")
        print()
        print("  Sentados")
        for line in seated:
            print(f"    {line}")
        if not seated:
            print("    nadie: la mesa ya estaba llena")
        for label in ocupadas:
            print(f"    {'—':<16}{label}  (ya ocupada)")

        if not args.comms and args.seat != "comms_operator":
            print()
            print("  Sin ocupar")
            print("    comunicaciones  libre, como pediste. El enlace se queda directo —que")
            print("                    no falla nunca— pero NADIE enruta, asi que el centro")
            print("                    de control no vera ni una acometida en toda la")
            print("                    partida. Enrutar es solo de esa butaca.")
        print()
        print("  Todos confirmados. Entra y dale a Empezar.")
        print("  Ctrl-C levanta la mesa.")
        print()

        # Dora escucha de otra forma: los demas solo mantienen el socket vivo,
        # ella lee la consola y actua sobre lo que ve.
        trabajo: list[str] = []
        tareas = [operate_comms(ws, trabajo) if ws is comms_ws else keep(ws) for ws in sockets]
        if comms_ws is not None:
            tareas.append(narrate(trabajo))
        await asyncio.gather(*tareas)
    except asyncio.CancelledError:
        pass
    finally:
        for ws in sockets:
            await ws.close()
    return 0


def main_() -> int:
    parser = argparse.ArgumentParser(description="Llena una partida para probar con un navegador")
    parser.add_argument("--code", default=os.environ.get("CODE", ""))
    parser.add_argument("--seat", default=os.environ.get("SEAT", "control_center"))
    parser.add_argument("--domain", default=os.environ.get("DOMAIN", "water") or None)
    parser.add_argument("--premises", default=os.environ.get("PREMISES") or None)
    parser.add_argument("--scenario", default=os.environ.get("SCENARIO") or None)
    # Sentada por defecto: sin ella nadie enruta y la medida avanzada se
    # queda vacia. `COMMS=off` la deja libre.
    parser.add_argument(
        "--comms",
        default=os.environ.get("COMMS", "on").lower() not in ("0", "off", "no", "false"),
        action=argparse.BooleanOptionalAction,
        help="sienta a comunicaciones, que monta el enlace y enruta las altas",
    )
    parser.add_argument("--api", default=os.environ.get("API_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--web", default=os.environ.get("WEB_URL", "http://127.0.0.1:5173"))
    args = parser.parse_args()

    # Un puesto sin proceso no lleva dominio, y mandarlo lo rechaza.
    if args.seat in ("comms_operator", "consumer"):
        args.domain = None

    try:
        return asyncio.run(run(args))
    except Aviso as aviso:
        print(f"\n  {aviso}\n", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n  Mesa levantada.\n")
        return 0


if __name__ == "__main__":
    raise SystemExit(main_())
