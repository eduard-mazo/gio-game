"""
Prueba end-to-end de identidad.

Arranca uvicorn contra una base de datos temporal y ejerce el ciclo
completo por HTTP real: alta, acceso, ruta protegida, refresco rotatorio y
—lo que de verdad importa— la deteccion de reutilizacion del token.

Solo biblioteca estandar: las cookies se manejan a mano a proposito, porque
la prueba necesita reenviar un token concreto ya gastado, que es justo lo
que un gestor de cookies impediria.

    make auth-test          # o bien:  python auth_test.py
"""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request

# La configuracion se lee al importar, asi que hay que fijarla antes.
from testdb import ephemeral_database

os.environ["DATABASE_URL"] = ephemeral_database()
os.environ["SECRET_KEY"] = "clave-de-prueba-no-usar-en-produccion"
os.environ.setdefault("ENVIRONMENT", "development")

import uvicorn  # noqa: E402

import main  # noqa: E402

COOKIE = "irs_refresh"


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


class Reply:
    def __init__(self, status: int, body: dict, headers: list[tuple[str, str]]) -> None:
        self.status = status
        self.body = body
        self.headers = headers

    @property
    def set_cookie(self) -> str | None:
        for name, value in self.headers:
            if name.lower() == "set-cookie" and value.startswith(f"{COOKIE}="):
                return value
        return None

    @property
    def refresh_token(self) -> str | None:
        raw = self.set_cookie
        if raw is None:
            return None
        token = raw.split(";", 1)[0].split("=", 1)[1]
        return token or None


def call(
    base: str, method: str, path: str, payload: dict | None = None, *,
    token: str | None = None, cookie: str | None = None,
) -> Reply:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(f"{base}{path}", data=data, method=method)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    if cookie:
        request.add_header("Cookie", f"{COOKIE}={cookie}")

    try:
        with urllib.request.urlopen(request) as response:
            raw = response.read()
            return Reply(response.status, json.loads(raw) if raw else {}, response.getheaders())
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        return Reply(exc.code, json.loads(raw) if raw else {}, list(exc.headers.items()))


def run(port: int) -> None:
    base = f"http://127.0.0.1:{port}"
    email = "operario@planta-a.com"
    password = "turbina-caliente-42"

    # --- 1. Alta ----------------------------------------------------------
    r = call(base, "POST", "/api/auth/register", {
        "email": email, "display_name": "Operario A", "password": password,
    })
    check(r.status == 201, f"el alta devolvio {r.status}: {r.body}")
    check("access_token" in r.body, "el alta no devolvio token de acceso")
    cookie_header = r.set_cookie or ""
    lowered = cookie_header.lower()
    check("httponly" in lowered, f"la cookie de refresco no es HttpOnly: {cookie_header}")
    check("samesite=strict" in lowered, f"la cookie no es SameSite=Strict: {cookie_header}")
    check("path=/api/auth" in lowered, f"la cookie no limita su ruta: {cookie_header}")
    print("  alta          201  cookie httpOnly+strict, ruta /api/auth")

    access = r.body["access_token"]
    refresh_1 = r.refresh_token
    check(refresh_1 is not None, "el alta no dejo token de refresco")

    # --- 2. La contrasena no vuelve nunca ---------------------------------
    check("password" not in json.dumps(r.body), "la respuesta incluye la contrasena")
    check("password_hash" not in json.dumps(r.body), "la respuesta incluye el hash")
    print("  perfil        sin contrasena ni hash en la respuesta")

    # --- 3. Ruta protegida ------------------------------------------------
    r = call(base, "GET", "/api/auth/me", token=access)
    check(r.status == 200 and r.body["email"] == email, f"/me fallo: {r.status} {r.body}")

    r = call(base, "GET", "/api/auth/me")
    check(r.status == 401, f"/me sin token devolvio {r.status}, se esperaba 401")

    r = call(base, "GET", "/api/auth/me", token=access[:-4] + "xxxx")
    check(r.status == 401, f"/me con token manipulado devolvio {r.status}")
    print("  proteccion    con token 200 · sin token 401 · manipulado 401")

    # --- 4. Alta duplicada ------------------------------------------------
    r = call(base, "POST", "/api/auth/register", {
        "email": email.upper(), "display_name": "Impostor", "password": "otra-clave-larga",
    })
    check(r.status == 409, f"el alta duplicada devolvio {r.status}, se esperaba 409")
    print("  duplicado     409 (y el correo se normaliza a minusculas)")

    # --- 5. Acceso con credenciales malas ---------------------------------
    r = call(base, "POST", "/api/auth/login", {"email": email, "password": "incorrecta-xx"})
    check(r.status == 401, f"el acceso con clave mala devolvio {r.status}")
    mensaje_clave_mala = r.body["detail"]

    r = call(base, "POST", "/api/auth/login", {"email": "nadie@ninguna-cuenta.com", "password": "incorrecta-xx"})
    check(r.status == 401, f"el acceso de un usuario inexistente devolvio {r.status}")
    check(
        r.body["detail"] == mensaje_clave_mala,
        "el mensaje distingue 'no existe' de 'clave incorrecta' y delata cuentas",
    )
    print("  credenciales  401 con el mismo mensaje exista o no la cuenta")

    # --- 6. Acceso correcto -----------------------------------------------
    r = call(base, "POST", "/api/auth/login", {"email": email, "password": password})
    check(r.status == 200, f"el acceso correcto devolvio {r.status}: {r.body}")
    refresh_2 = r.refresh_token
    check(refresh_2 is not None and refresh_2 != refresh_1, "el acceso no emitio refresco nuevo")
    print("  acceso        200  token de refresco nuevo")

    # --- 7. Rotacion ------------------------------------------------------
    r = call(base, "POST", "/api/auth/refresh", cookie=refresh_2)
    check(r.status == 200, f"el refresco devolvio {r.status}: {r.body}")
    refresh_3 = r.refresh_token
    check(refresh_3 is not None and refresh_3 != refresh_2, "el refresco no roto el token")
    print("  rotacion      200  el token gastado se sustituye por otro")

    # --- 8. Reutilizacion: el corazon del asunto --------------------------
    r = call(base, "POST", "/api/auth/refresh", cookie=refresh_2)
    check(r.status == 401, f"el token reutilizado devolvio {r.status}, se esperaba 401")
    check("duplicado" in r.body["detail"].lower(), f"mensaje inesperado: {r.body['detail']}")
    print(f"  reutilizacion 401  {r.body['detail']}")

    # El token bueno tambien cae: no se sabe quien es el legitimo.
    r = call(base, "POST", "/api/auth/refresh", cookie=refresh_3)
    check(r.status == 401, "la familia no se revoco: el token vigente sigue sirviendo")
    print("  familia       401  tambien cae el token vigente de esa cadena")

    # --- 9. Cierre de sesion ----------------------------------------------
    r = call(base, "POST", "/api/auth/login", {"email": email, "password": password})
    refresh_4 = r.refresh_token
    r = call(base, "POST", "/api/auth/logout", cookie=refresh_4)
    check(r.status == 204, f"el cierre de sesion devolvio {r.status}")

    r = call(base, "POST", "/api/auth/refresh", cookie=refresh_4)
    check(r.status == 401, "el token sigue sirviendo tras cerrar sesion")

    r = call(base, "POST", "/api/auth/logout")
    check(r.status == 204, "cerrar sesion sin cookie deberia responder 204 igualmente")
    print("  cierre        204  el token deja de servir; sin cookie tambien 204")

    # --- 10. Validacion de entrada ----------------------------------------
    r = call(base, "POST", "/api/auth/register", {
        "email": "no-es-un-correo", "display_name": "X", "password": "corta",
    })
    check(r.status == 422, f"la entrada invalida devolvio {r.status}, se esperaba 422")
    print("  validacion    422  correo mal formado y contrasena corta rechazados")


def main_() -> int:
    port = free_port()
    server = start_server(port)
    try:
        run(port)
    except Fallo as exc:
        print(f"  FALLO: {exc}", file=sys.stderr)
        return 1
    finally:
        server.should_exit = True
    return 0


if __name__ == "__main__":
    raise SystemExit(main_())
