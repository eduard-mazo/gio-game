"""
Endurecimiento de la capa HTTP.

Cabeceras que no cuestan nada y cierran clases enteras de problema. Todas se
aplican siempre menos HSTS, que solo tiene sentido con TLS: mandarla por
http es como poner un cartel de «esta puerta esta cerrada» en una puerta
abierta, y encima el navegador la ignora.
"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

# La SPA se sirve desde el propio backend, asi que 'self' cubre todo lo suyo.
#
# `style-src` necesita 'unsafe-inline' porque Vue escribe estilos en linea
# para las transiciones y los anchos calculados de las barras. Es la unica
# concesion, y se deja anotada para que nadie la copie sin saber por que.
#
# `connect-src` admite ws: y wss: porque toda la telemetria va por WebSocket.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self' data:; "
    "connect-src 'self' ws: wss:; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)

BASE_HEADERS = {
    # Nada de adivinar el tipo: un fichero servido como texto no debe poder
    # ejecutarse porque el navegador crea que parece JavaScript.
    "X-Content-Type-Options": "nosniff",
    # Redundante con frame-ancestors, pero los navegadores viejos solo
    # entienden esta.
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    # No hace falta nada de esto para operar una planta simulada.
    "Permissions-Policy": "geolocation=(), microphone=(), camera=(), payment=()",
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
}

# Dos anos y subdominios: lo que pide la lista de precarga de HSTS.
HSTS = "max-age=63072000; includeSubDomains"


class SecurityHeaders(BaseHTTPMiddleware):
    def __init__(self, app: object, https: bool) -> None:
        super().__init__(app)  # type: ignore[arg-type]
        self.https = https

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        for key, value in BASE_HEADERS.items():
            response.headers.setdefault(key, value)
        if self.https:
            response.headers.setdefault("Strict-Transport-Security", HSTS)
        return response
