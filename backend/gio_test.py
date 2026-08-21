"""
Prueba end-to-end de GIO — Gestor de Informacion Operativa.

Levanta el servidor de verdad contra una base efimera, juega una partida
corta para que el historiador tenga algo que archivar, y despues ejerce las
tres cosas que hace el componente: consultar, agregar y **exponer**.

La ultima es la que importa comprobar de verdad: una API publicada tiene
que poder consumirla alguien que no ha iniciado sesion, con nada mas que la
direccion y el token. Si la prueba usara la sesion del que la creo, no
estaria probando una API: estaria probando otra pantalla.

    make gio-test           # o bien:  python gio_test.py
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

from testdb import ephemeral_database

os.environ["DATABASE_URL"] = ephemeral_database()
os.environ["SECRET_KEY"] = "clave-de-prueba-no-usar-en-produccion"
os.environ.setdefault("ENVIRONMENT", "development")
# Se archiva cada tick, no cada cinco: la partida de prueba dura segundos y
# con la decimacion de produccion apenas habria puntos que agregar.
os.environ["GIO_DECIMATION"] = "1"

import uvicorn  # noqa: E402
import websockets  # noqa: E402

import main  # noqa: E402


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
    base: str,
    method: str,
    path: str,
    payload: dict | None = None,
    *,
    token: str | None = None,
    raw_token: str | None = None,
) -> tuple[int, Any]:
    """`token` es una sesion de usuario; `raw_token`, la llave de una API."""
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(f"{base}{path}", data=data, method=method)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    if raw_token:
        request.add_header("Authorization", f"Bearer {raw_token}")
    try:
        with urllib.request.urlopen(request) as response:
            body = response.read()
            ctype = response.headers.get("content-type", "")
            if "json" in ctype:
                return response.status, json.loads(body) if body else {}
            return response.status, body.decode()
    except urllib.error.HTTPError as exc:
        body = exc.read()
        try:
            return exc.code, json.loads(body) if body else {}
        except json.JSONDecodeError:
            return exc.code, body.decode()


def register(base: str, name: str, email: str) -> str:
    status, body = call(
        base, "POST", "/api/auth/register",
        {"email": email, "display_name": name, "password": "turbina-caliente-42"},
    )
    check(status == 201, f"no se pudo dar de alta a {name}: {status} {body}")
    return str(body["access_token"])


async def connect(base: str, base_ws: str, code: str, token: str) -> Any:
    status, body = call(base, "POST", f"/api/sessions/{code}/ticket", {}, token=token)
    check(status == 200, f"no se pudo pedir vale: {status} {body}")
    return await websockets.connect(
        f"{base_ws}/api/sessions/{code}/ws?ticket={body['ticket']}"
    )


# ---------------------------------------------------------------------------


async def scenario(base: str, base_ws: str) -> None:
    ana = register(base, "Ana Historiadora", "ana@historiador.example")
    tercero = register(base, "Tomas Tercero", "tomas@historiador.example")

    # --- Una partida corta, para que haya algo que archivar --------------
    status, session = call(
        base, "POST", "/api/sessions",
        {"role": "process_operator", "domain": "gas"}, token=ana,
    )
    check(status == 201, f"no se creo la partida: {status} {session}")
    code = session["join_code"]

    ws = await connect(base, base_ws, code, ana)
    await ws.send(json.dumps({"action": "set_ready", "ready": True}))
    await asyncio.sleep(0.4)
    await ws.send(json.dumps({"action": "start"}))
    # Ocho segundos de proceso: suficientes para varios cubos de 2 s.
    await asyncio.sleep(8.0)
    await ws.close()
    # El ultimo lote de escrituras puede ir por detras del cierre del socket.
    await asyncio.sleep(1.0)

    # --- 1. El catalogo se ha dado de alta solo -------------------------
    status, senales = call(base, "GET", "/api/gio/senales", token=ana)
    check(status == 200, f"el catalogo devolvio {status}: {senales}")
    check(len(senales) > 0, "el historiador no dio de alta ninguna senal")

    gas = [s for s in senales if s["b1"] == "GAS"]
    check(len(gas) == 11, f"la ERM tiene 11 puntos y se archivaron {len(gas)}")
    check(all(s["b2"] == code for s in gas), "la partida no es el segundo nivel de la jerarquia")
    check(
        all(s["muestras"] > 0 and s["ultimo_valor"] is not None for s in gas),
        "hay senales de catalogo sin una sola muestra",
    )
    presion = next(s for s in gas if s["b3"] == "PT-201")
    check(presion["element"] == "outlet_pressure", f"elemento mal puesto: {presion['element']}")
    check(presion["unidades"] == "bar", f"unidades mal puestas: {presion['unidades']}")
    check(3.0 < presion["ultimo_valor"] < 5.0, f"presion archivada rara: {presion['ultimo_valor']}")
    print(
        f"  catalogo      {len(senales)} senales dadas de alta solas · "
        f"jerarquia {presion['b1']}/{presion['b2']}/{presion['b3']} · {presion['element']}"
    )

    # --- 2. Los dos sellos de tiempo son dos ----------------------------
    status, estado = call(base, "GET", "/api/gio/estado", token=ana)
    check(status == 200, f"el estado devolvio {status}")
    check(estado["filas"] > 100, f"solo se archivaron {estado['filas']} filas en 8 s")
    check(estado["senales"] == len(senales), "el recuento de senales no cuadra")
    check(
        0.0 <= estado["retraso"] < 5.0,
        f"el retraso de ingesta es absurdo: {estado['retraso']} s",
    )
    print(
        f"  ingesta       {estado['filas']} filas · retraso medio "
        f"{estado['retraso'] * 1000:.0f} ms entre la fecha del dato y su llegada"
    )

    # --- 3. Consulta en crudo ------------------------------------------
    caudal = next(s for s in gas if s["b3"] == "FT-202")
    ids = [presion["senal_id"], caudal["senal_id"]]

    status, crudo = call(
        base, "POST", "/api/gio/consulta",
        {"senales": ids, "agregado": "raw", "limite": 5000}, token=ana,
    )
    check(status == 200, f"la consulta devolvio {status}: {crudo}")
    check(len(crudo["series"]) == 2, "no volvieron las dos series")
    check(not crudo["truncado"], "la consulta se corto sin necesidad")
    puntos_crudos = sum(len(s["puntos"]) for s in crudo["series"])
    check(puntos_crudos > 20, f"solo {puntos_crudos} puntos en crudo")
    # Ordenados por fecha: una serie desordenada dibuja una grafica ida y vuelta.
    for serie in crudo["series"]:
        fechas = [p["fecha"] for p in serie["puntos"]]
        check(fechas == sorted(fechas), f"la serie {serie['senal_id']} viene desordenada")
    print(f"  consulta      {puntos_crudos} puntos en crudo, ordenados, en {crudo['ms']} ms")

    # --- 4. Agregacion por cubos ---------------------------------------
    status, medio = call(
        base, "POST", "/api/gio/consulta",
        {"senales": ids, "agregado": "avg", "intervalo": 2}, token=ana,
    )
    check(status == 200, f"la consulta agregada devolvio {status}: {medio}")
    puntos_medios = sum(len(s["puntos"]) for s in medio["series"])
    check(
        puntos_medios < puntos_crudos,
        f"agrupar en cubos de 2 s no redujo nada: {puntos_crudos} → {puntos_medios}",
    )

    # El maximo de cada cubo no puede ser menor que la media del mismo cubo.
    status, maximo = call(
        base, "POST", "/api/gio/consulta",
        {"senales": [presion["senal_id"]], "agregado": "max", "intervalo": 2}, token=ana,
    )
    por_fecha = {p["fecha"]: p["valor"] for p in medio["series"][0]["puntos"]}
    comparados = 0
    for punto in maximo["series"][0]["puntos"]:
        if punto["fecha"] in por_fecha:
            check(
                punto["valor"] >= por_fecha[punto["fecha"]] - 1e-6,
                f"el maximo del cubo {punto['fecha']} es menor que su media",
            )
            comparados += 1
    check(comparados > 0, "los cubos de max y avg no cayeron en los mismos instantes")
    print(
        f"  agregacion    cubos de 2 s: {puntos_crudos} → {puntos_medios} puntos · "
        f"max ≥ avg en los {comparados} cubos"
    )

    # --- 5. Rango: lo de antes de la partida no existe ------------------
    antes = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    status, vacio = call(
        base, "POST", "/api/gio/consulta",
        {"senales": ids, "desde": antes, "hasta": (
            datetime.now(timezone.utc) - timedelta(days=1)
        ).isoformat()}, token=ana,
    )
    check(status == 200, f"la consulta por rango devolvio {status}")
    check(vacio["filas"] == 0, "un rango anterior a la partida devolvio datos")

    # Y un rango del reves se rechaza en vez de devolver la nada.
    status, _ = call(
        base, "POST", "/api/gio/consulta",
        {"senales": ids, "desde": "2030-01-01T00:00:00Z", "hasta": "2020-01-01T00:00:00Z"},
        token=ana,
    )
    check(status == 400, f"un rango invertido devolvio {status} en vez de 400")
    print("  rango         fuera de la partida no hay datos; el rango invertido se rechaza")

    # --- 6. El limite avisa de que corto -------------------------------
    status, corto = call(
        base, "POST", "/api/gio/consulta",
        {"senales": ids, "agregado": "raw", "limite": 5}, token=ana,
    )
    check(corto["filas"] == 5, f"el limite de 5 devolvio {corto['filas']}")
    check(corto["truncado"], "se corto la serie sin decirlo")
    print("  limite        al cortar lo dice: `truncado` distingue el tope del final del dato")

    # --- 7. Publicar una API -------------------------------------------
    status, api = call(
        base, "POST", "/api/gio/apis",
        {
            "nombre": "Presion de la ERM",
            "slug": "erm-presion",
            "descripcion": "Salida de PT-201, ultimos 10 minutos",
            "senales": [presion["senal_id"]],
            "ventana": 600,
            "agregado": "avg",
            "intervalo": 2,
            "formato": "json",
        },
        token=ana,
    )
    check(status == 201, f"publicar la API devolvio {status}: {api}")
    check(api["token"], "la API se publico sin llave")
    check(api["url"].endswith("/api/gio/v1/erm-presion"), f"direccion rara: {api['url']}")
    check(api["peticiones"] == 0, "la API nace con peticiones contadas")

    # No se puede pisar una direccion ya ocupada.
    status, _ = call(
        base, "POST", "/api/gio/apis",
        {"nombre": "Otra", "slug": "erm-presion", "senales": [presion["senal_id"]]},
        token=ana,
    )
    check(status == 409, f"publicar dos veces en la misma direccion devolvio {status}")

    # Ni publicar una API que apunta a senales que no existen.
    status, _ = call(
        base, "POST", "/api/gio/apis",
        {"nombre": "Fantasma", "slug": "fantasma", "senales": [999_999]}, token=ana,
    )
    check(status == 404, f"una API sobre senales inexistentes devolvio {status}")
    print(f"  publicacion   {api['url']} · llave de {len(api['token'])} caracteres")

    # --- 8. Consumirla SIN sesion ---------------------------------------
    # Esto es lo que hace que sea una API y no otra pantalla.
    status, _ = call(base, "GET", "/api/gio/v1/erm-presion")
    check(status == 401, f"la API sirvio datos sin llave: {status}")

    status, _ = call(base, "GET", "/api/gio/v1/erm-presion?token=llave-inventada")
    check(status == 401, f"una llave inventada devolvio {status}")

    status, datos = call(base, "GET", f"/api/gio/v1/erm-presion?token={api['token']}")
    check(status == 200, f"la API con su llave devolvio {status}: {datos}")
    check(datos["api"] == "erm-presion", "la respuesta no se identifica")
    check(len(datos["series"]) == 1 and datos["series"][0]["puntos"], "la API no trajo datos")
    check(
        datos["series"][0]["unidades"] == "bar",
        "la serie llega sin unidades: un numero sin unidad no es un dato",
    )

    # Y tambien por cabecera, que es como lo hace cualquier cliente HTTP.
    status, por_cabecera = call(
        base, "GET", "/api/gio/v1/erm-presion", raw_token=api["token"]
    )
    check(status == 200, f"la llave por cabecera devolvio {status}")
    check(len(por_cabecera["series"][0]["puntos"]) > 0, "por cabecera no trajo datos")
    print(
        f"  consumo       sin sesion: {len(datos['series'][0]['puntos'])} puntos "
        "por parametro y por cabecera; sin llave, 401"
    )

    # --- 9. La ventana es relativa --------------------------------------
    # Dos llamadas seguidas piden ventanas distintas, corridas con el reloj.
    primera = datetime.fromisoformat(datos["desde"])
    await asyncio.sleep(1.1)
    _, otra_vez = call(base, "GET", f"/api/gio/v1/erm-presion?token={api['token']}")
    segunda = datetime.fromisoformat(otra_vez["desde"])
    check(
        segunda > primera,
        "la ventana no se movio con el reloj: es un fichero, no una API",
    )

    # Y las llamadas se cuentan.
    status, mias = call(base, "GET", "/api/gio/apis", token=ana)
    publicada = next(a for a in mias if a["slug"] == "erm-presion")
    check(publicada["peticiones"] >= 3, f"se contaron {publicada['peticiones']} peticiones")
    check(publicada["ultima"] is not None, "no se anoto cuando se llamo por ultima vez")
    print(
        f"  ventana       relativa al reloj (+{(segunda - primera).total_seconds():.1f} s) · "
        f"{publicada['peticiones']} llamadas contadas"
    )

    # --- 10. CSV ---------------------------------------------------------
    status, api_csv = call(
        base, "POST", "/api/gio/apis",
        {
            "nombre": "ERM en CSV",
            "slug": "erm-csv",
            "senales": ids,
            "ventana": 600,
            "formato": "csv",
        },
        token=ana,
    )
    check(status == 201, f"publicar la API CSV devolvio {status}: {api_csv}")

    status, texto = call(base, "GET", f"/api/gio/v1/erm-csv?token={api_csv['token']}")
    check(status == 200, f"la API CSV devolvio {status}")
    filas = list(csv.reader(io.StringIO(texto)))
    check(filas[0] == ["senal_id", "etiqueta", "unidades", "fecha", "valor"], f"cabecera {filas[0]}")
    check(len(filas) > 20, f"el CSV trajo {len(filas) - 1} filas")
    # Formato largo: cada fila lleva su senal, asi que no hay huecos.
    check(all(len(f) == 5 and f[4] for f in filas[1:]), "hay celdas de valor vacias en el CSV")
    print(f"  csv           {len(filas) - 1} filas en formato largo, sin huecos")

    # --- 11. Lo de cada uno es de cada uno -------------------------------
    status, ajenas = call(base, "GET", "/api/gio/apis", token=tercero)
    check(status == 200, f"listar APIs devolvio {status}")
    check(ajenas == [], "un tercero ve las APIs publicadas por otro")

    status, _ = call(base, "DELETE", "/api/gio/apis/erm-presion", token=tercero)
    check(status == 404, f"un tercero pudo borrar una API ajena: {status}")

    # Pero el catalogo si es comun: el historiador es de la instalacion.
    status, catalogo_ajeno = call(base, "GET", "/api/gio/senales", token=tercero)
    check(status == 200 and len(catalogo_ajeno) > 0, "el catalogo no es comun")
    print("  propiedad     las APIs son de quien las publica; el catalogo, de la instalacion")

    # --- 12. Revocar ------------------------------------------------------
    status, _ = call(base, "DELETE", "/api/gio/apis/erm-presion", token=ana)
    check(status == 204, f"revocar devolvio {status}")

    status, _ = call(base, "GET", f"/api/gio/v1/erm-presion?token={api['token']}")
    check(status == 404, f"la API revocada sigue sirviendo: {status}")
    print("  revocacion    borrar la fila apaga la llave en el acto")

    # --- 13. Filtros del catalogo ----------------------------------------
    status, filtrado = call(base, "GET", f"/api/gio/senales?b1=GAS&buscar=PT-20", token=ana)
    check(status == 200, f"el filtro devolvio {status}")
    check(
        len(filtrado) == 2 and {s["b3"] for s in filtrado} == {"PT-200", "PT-201"},
        f"el filtro trajo {[s['b3'] for s in filtrado]}",
    )
    status, ninguna = call(base, "GET", "/api/gio/senales?b1=AGUA", token=ana)
    check(ninguna == [], "aparecen senales de un dominio que no se jugo")
    print("  filtros       por instalacion y por etiqueta; lo que no se jugo no aparece")

    # --- 14. Sin sesion no hay catalogo -----------------------------------
    for ruta in ("/api/gio/senales", "/api/gio/estado"):
        status, _ = call(base, "GET", ruta)
        check(status in (401, 403), f"{ruta} contesto {status} sin sesion")
    print("  acceso        el catalogo pide sesion; solo las APIs publicadas van por llave")


def main_() -> int:
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    base_ws = f"ws://127.0.0.1:{port}"
    server = start_server(port)
    try:
        asyncio.run(scenario(base, base_ws))
    except Fallo as exc:
        print(f"  FALLO: {exc}", file=sys.stderr)
        return 1
    finally:
        server.should_exit = True
        time.sleep(0.5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main_())
