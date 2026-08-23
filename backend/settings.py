"""
Configuracion del servicio.

Todo lo que cambia entre desarrollo y produccion pasa por aqui, para que no
haya constantes de seguridad escondidas en medio de la logica.

Variables de entorno reconocidas:

    ENVIRONMENT     development (por defecto) | production
    SECRET_KEY      clave de firma de los JWT. Obligatoria en produccion.
    DATABASE_URL    conexion a PostgreSQL. Por defecto apunta a la
                    instancia de docker-compose (puerto 5442).
    CORS_ORIGINS    lista separada por comas. Obligatoria en produccion si
                    el frontend NO se sirve desde el propio backend.
    MQTT_HOST       broker MQTT. Por defecto el de docker-compose.
    MQTT_PORT       puerto del broker (1885, no el 1883 habitual).
    MQTT_USER       usuario del broker. El broker no admite anonimos.
    MQTT_PASSWORD   contrasena del broker. Obligatoria en produccion.
"""

from __future__ import annotations

import os
import secrets
import sys
from dataclasses import dataclass
from pathlib import Path

# --------------------------------------------------------------------------
# Rutas de datos
# --------------------------------------------------------------------------


def data_dir() -> Path:
    """
    Directorio donde se escribe la clave de firma.

    En el binario de PyInstaller, `__file__` apunta dentro de sys._MEIPASS,
    que es un temporal de solo lectura que ademas se borra al salir. Ahi
    hay que escribir junto al ejecutable, no junto al codigo.
    """
    if getattr(sys, "frozen", False):
        return Path.cwd()
    return Path(__file__).resolve().parent


# --------------------------------------------------------------------------
# Clave de firma
# --------------------------------------------------------------------------


def _resolve_secret_key(environment: str) -> str:
    """
    Clave de firma de los tokens de acceso.

    En produccion es obligatoria por entorno: si se generase sola, cada
    reinicio invalidaria todas las sesiones y, peor, cada replica del
    servicio firmaria con una clave distinta.

    En desarrollo se genera una vez y se guarda en `.secret_key` con
    permisos 0600, para no obligar a exportar nada y para que reiniciar
    `make dev` no eche a nadie de la sesion.
    """
    if key := os.environ.get("SECRET_KEY"):
        return key

    if environment == "production":
        raise RuntimeError(
            "SECRET_KEY es obligatoria en produccion. "
            "Generala con:  python -c 'import secrets; print(secrets.token_urlsafe(48))'"
        )

    path = data_dir() / ".secret_key"
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()

    key = secrets.token_urlsafe(48)
    path.write_text(key, encoding="utf-8")
    path.chmod(0o600)
    return key


# --------------------------------------------------------------------------
# Ajustes
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Settings:
    environment: str
    secret_key: str
    database_url: str
    cors_origins: tuple[str, ...]

    # --- Tokens -----------------------------------------------------------
    # El de acceso vive en memoria del navegador y dura poco: si lo roban,
    # caduca antes de ser util. El de refresco va en cookie httpOnly, rota
    # en cada uso y dura lo que una sesion de trabajo razonable.
    access_token_minutes: int = 10
    refresh_token_days: int = 14
    jwt_algorithm: str = "HS256"

    # --- Cookie del token de refresco -------------------------------------
    cookie_name: str = "irs_refresh"
    cookie_path: str = "/api/auth"

    # --- Broker MQTT -------------------------------------------------------
    # 1885 y no 1883 a proposito: en una maquina de desarrollo suele haber ya
    # otro broker, y compartirlo hace que una partida vea trafico ajeno.
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1885
    # El broker ya no admite anonimos. Los jugadores nunca ven estas
    # credenciales: el unico cliente MQTT es el propio backend.
    mqtt_user: str = "industrial"
    mqtt_password: str = "industrial-broker-2026"

    # --- GIO: historiador --------------------------------------------------
    # Cada cuantos ticks del motor se archiva una muestra. El motor va a 5 Hz;
    # con 5 se archiva a 1 Hz, que es la resolucion de un historiador de
    # proceso al uso y una quinta parte de las filas. Guardar los cinco ticks
    # no anadiria informacion: las constantes de tiempo mas rapidas del
    # modelo son de decimas de segundo.
    gio_decimation: int = 5
    # Cuanto se conserva. Una partida de una hora deja ~100 000 filas; sin
    # limite, la base crece hasta que alguien se da cuenta.
    gio_retention_days: int = 30

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def cookie_secure(self) -> bool:
        """Sin TLS el navegador descarta una cookie Secure, y en desarrollo
        se sirve por http. Fuera de produccion se desactiva."""
        return self.is_production

    @property
    def access_token_seconds(self) -> int:
        return self.access_token_minutes * 60

    @classmethod
    def from_env(cls) -> Settings:
        environment = os.environ.get("ENVIRONMENT", "development").lower()

        # Coincide con docker-compose.yml. En produccion se define aparte.
        default_db = (
            "postgresql+asyncpg://industrial:industrial@127.0.0.1:5442/industrial_rpg"
        )
        origins = tuple(
            origin.strip()
            for origin in os.environ.get("CORS_ORIGINS", "").split(",")
            if origin.strip()
        )

        return cls(
            environment=environment,
            secret_key=_resolve_secret_key(environment),
            database_url=os.environ.get("DATABASE_URL", default_db),
            cors_origins=origins,
            mqtt_host=os.environ.get("MQTT_HOST", "127.0.0.1"),
            mqtt_port=int(os.environ.get("MQTT_PORT", "1885")),
            mqtt_user=os.environ.get("MQTT_USER", "industrial"),
            mqtt_password=os.environ.get("MQTT_PASSWORD", "industrial-broker-2026"),
            gio_decimation=max(1, int(os.environ.get("GIO_DECIMATION", "5"))),
            gio_retention_days=max(1, int(os.environ.get("GIO_RETENTION_DAYS", "30"))),
        )


settings = Settings.from_env()

# En desarrollo el frontend vive en otro puerto —y a menudo en otra maquina—,
# asi que el origen no coincide con el del backend y hace falta declararlo.
#
# Lo que cubre, y por que cada cosa:
#
#   localhost y loopback   el caso de siempre, en cualquier puerto
#   10/172.16/192.168      la red local: `make dev` mirado desde el movil
#   100.64.0.0/10          el rango de Tailscale. Es CGNAT, no privado, asi
#                          que no entra por la linea de arriba aunque lo
#                          parezca
#   un nombre a secas      `http://devops:5173`. Quien entra por el nombre
#                          corto de la maquina —red local o MagicDNS— no
#                          teclea una IP, y un origen de una sola etiqueta no
#                          puede ser un sitio publico: los dominios de
#                          internet llevan punto
#   .local y .ts.net       mDNS y el dominio de Tailscale
#
# En produccion no aplica: la SPA compilada se sirve desde el propio backend
# y las peticiones son del mismo origen, sin CORS de por medio. Para un
# frontend alojado aparte esta `CORS_ORIGINS`, que nombra los origenes uno a
# uno y desactiva este patron entero.
DEV_ORIGIN_REGEX = (
    r"^https?://("
    r"localhost|127\.0\.0\.1|\[::1\]"
    r"|10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
    r"|192\.168\.\d{1,3}\.\d{1,3}"
    r"|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
    r"|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}"
    r"|[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
    r"|[A-Za-z0-9-]+\.local"
    r"|[A-Za-z0-9.-]+\.ts\.net"
    r")(:\d+)?$"
)
