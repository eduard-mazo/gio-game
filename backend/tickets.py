"""
Vales de admision al WebSocket.

La API de WebSocket del navegador no permite poner cabeceras, asi que no
hay forma de mandar `Authorization: Bearer …` en el handshake. Las salidas
habituales son dos, y las dos son malas:

  - el token en la cadena de consulta, donde acaba en los registros del
    proxy, en el historial del navegador y en la cabecera `Referer`;
  - el token en el subprotocolo, que funciona pero abusa de un campo
    pensado para otra cosa.

Aqui se usa un vale: se pide por REST con el token de acceso normal, dura
30 segundos y se consume al primer uso. Si se filtra en un registro, para
cuando alguien lo lea ya no vale nada.

Viven en memoria a proposito: duran menos que un reinicio, asi que
guardarlos en la base de datos solo anadiria escrituras.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass

TICKET_TTL_SECONDS = 30


@dataclass(frozen=True, slots=True)
class Ticket:
    user_id: str
    # Nulo para el canal de telemetria, que todavia no pertenece a ninguna
    # partida. A partir de la Fase 3 lo estara.
    session_id: str | None
    expires_at: float


class TicketStore:
    def __init__(self, ttl_seconds: int = TICKET_TTL_SECONDS) -> None:
        self._ttl = ttl_seconds
        self._tickets: dict[str, Ticket] = {}

    def issue(self, user_id: str, session_id: str | None = None) -> tuple[str, int]:
        self._sweep()
        raw = secrets.token_urlsafe(32)
        self._tickets[raw] = Ticket(
            user_id=user_id,
            session_id=session_id,
            expires_at=time.monotonic() + self._ttl,
        )
        return raw, self._ttl

    def redeem(self, raw: str | None) -> Ticket | None:
        """Canjea el vale. Devuelve None si no existe, ya se uso o caduco."""
        if not raw:
            return None

        # pop, no get: de un solo uso. Reconectar exige pedir otro.
        ticket = self._tickets.pop(raw, None)
        if ticket is None or ticket.expires_at < time.monotonic():
            return None
        return ticket

    def _sweep(self) -> None:
        """Descarta los caducados. Se llama al emitir, que es poco frecuente."""
        now = time.monotonic()
        expired = [raw for raw, t in self._tickets.items() if t.expires_at < now]
        for raw in expired:
            del self._tickets[raw]

    def __len__(self) -> int:
        return len(self._tickets)


tickets = TicketStore()
