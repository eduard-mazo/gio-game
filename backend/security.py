"""
Primitivas de seguridad: contrasenas y tokens.

Dos mecanismos distintos para dos problemas distintos:

  - La contrasena la elige una persona, asi que tiene poca entropia y hay
    que encarecer cada intento: Argon2id.
  - El token de refresco lo genera el servidor con 256 bits de aleatoriedad,
    asi que no hay nada que adivinar y basta SHA-256 para no guardarlo en
    claro.

Usar Argon2 para lo segundo seria caro sin ganar nada; usar SHA-256 para lo
primero seria un desastre.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from settings import settings

# --------------------------------------------------------------------------
# Contrasenas
# --------------------------------------------------------------------------

# 64 MiB y 3 pasadas: el coste en memoria es lo que hace que Argon2id no se
# pueda paralelizar barato en GPU, que es el ataque que importa. Ajustado
# para tardar del orden de 0,2-0,3 s en hardware de escritorio.
_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,  # KiB
    parallelism=2,
    hash_len=32,
    salt_len=16,
)

# Hash de descarte contra el que verificar cuando el correo no existe. Sin
# esto, "no existe" responde mucho mas rapido que "contrasena incorrecta" y
# el tiempo de respuesta delata que cuentas estan dadas de alta.
_DUMMY_HASH = _hasher.hash("contrasena inexistente para igualar tiempos")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """
    Comprueba la contrasena en tiempo comparable exista o no el usuario.

    Con `password_hash=None` verifica igualmente contra un hash de descarte
    y devuelve False, gastando el mismo tiempo que un fallo real.
    """
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerifyMismatchError, InvalidHashError):
        return False
    return password_hash is not None


def needs_rehash(password_hash: str) -> bool:
    """True si el hash se creo con parametros mas debiles que los actuales."""
    return _hasher.check_needs_rehash(password_hash)


# --------------------------------------------------------------------------
# Token de acceso (JWT, corto, en memoria del navegador)
# --------------------------------------------------------------------------


def create_access_token(user_id: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "typ": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any] | None:
    """
    Devuelve las reclamaciones, o None si el token no sirve.

    `algorithms` va fijado a proposito: aceptar el algoritmo que diga la
    cabecera es la via directa al ataque de confusion de algoritmo.
    """
    try:
        claims: dict[str, Any] = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError:
        return None

    if claims.get("typ") != "access":
        return None
    return claims


# --------------------------------------------------------------------------
# Token de refresco (opaco, largo, en cookie httpOnly)
# --------------------------------------------------------------------------


def new_refresh_token() -> tuple[str, str]:
    """Genera el token en claro y su hash. El claro solo viaja a la cookie."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_refresh_token(raw)


def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def new_family_id() -> str:
    """Identifica una cadena de rotaciones, es decir, una sesion."""
    return str(uuid.uuid4())
