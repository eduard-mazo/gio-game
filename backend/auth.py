"""
Identidad: alta, acceso, refresco rotatorio y cierre de sesion.

Estrategia de tokens
--------------------
El token de **acceso** es un JWT de 10 minutos que el navegador guarda solo
en memoria. No se escribe en localStorage a proposito: cualquier XSS podria
leerlo de ahi, y un token persistido es un token robable en frio.

El token de **refresco** es opaco, dura 14 dias y viaja en una cookie
httpOnly con SameSite=Strict y ruta limitada a /api/auth. JavaScript no
puede leerlo, y el navegador solo lo adjunta a las dos rutas que lo usan.

Rota en cada uso: canjearlo lo invalida y emite uno nuevo de la misma
familia. Si aparece un token ya gastado es que existe una copia en manos de
alguien, y no hay forma de saber si el legitimo es quien lo presenta ahora o
quien lo presento antes. Ante la duda se revoca la familia entera y ambos
tienen que volver a identificarse.
"""

from __future__ import annotations

import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from contracts import AuthSession, LoginRequest, RegisterRequest, UserProfile
from db import get_session
from models import AuditEntry, LoginAttempt, RefreshToken, User, as_utc, utcnow
from security import (
    create_access_token,
    decode_access_token,
    hash_password,
    hash_refresh_token,
    needs_rehash,
    new_family_id,
    new_refresh_token,
    verify_password,
)
from settings import settings

router = APIRouter(prefix="/api/auth", tags=["auth"])

# auto_error=False para poder devolver nuestro propio 401 con cuerpo tipado
# en lugar del que fabrica FastAPI.
bearer_scheme = HTTPBearer(auto_error=False)

# Mensaje unico para credenciales invalidas: distinguir "no existe" de
# "contrasena incorrecta" convierte el formulario de acceso en un detector
# de cuentas dadas de alta.
INVALID_CREDENTIALS = "Correo o contrasena incorrectos"


# --------------------------------------------------------------------------
# Freno de fuerza bruta
# --------------------------------------------------------------------------
#
# En la base de datos, no en memoria del proceso. La version de la Fase 1 no
# sobrevivia a un reinicio ni se compartia entre replicas: bastaba con
# esperar a un despliegue, o con que las peticiones cayeran en otro worker,
# para saltarselo.
#
# Sigue existiendo por dos razones, y la segunda es la que mas pesa: proteger
# la cuenta, y proteger la maquina — Argon2id reserva 64 MiB por intento, asi
# que un bucle de accesos fallidos es un ataque de agotamiento de memoria
# antes que un ataque de contrasenas.

ATTEMPT_WINDOW_SECONDS = 300
MAX_ATTEMPTS = 10


async def _throttle(db: AsyncSession, request: Request, email: str | None = None) -> None:
    client = request.client.host if request.client else "desconocido"
    since = utcnow() - timedelta(seconds=ATTEMPT_WINDOW_SECONDS)

    recent = await db.scalar(
        select(func.count())
        .select_from(LoginAttempt)
        .where(
            LoginAttempt.client == client,
            LoginAttempt.at >= since,
            LoginAttempt.succeeded.is_(False),
        )
    )

    if (recent or 0) >= MAX_ATTEMPTS:
        oldest = await db.scalar(
            select(LoginAttempt.at)
            .where(LoginAttempt.client == client, LoginAttempt.at >= since)
            .order_by(LoginAttempt.at)
            .limit(1)
        )
        retry_in = ATTEMPT_WINDOW_SECONDS
        if oldest is not None:
            retry_in = max(1, int(ATTEMPT_WINDOW_SECONDS - (utcnow() - as_utc(oldest)).total_seconds()))
        await _audit(db, "login_throttled", None, client, f"{recent} intentos en {ATTEMPT_WINDOW_SECONDS} s")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Demasiados intentos. Vuelve a probar en {retry_in} s.",
            headers={"Retry-After": str(retry_in)},
        )

    db.add(LoginAttempt(client=client, email=email, succeeded=False))
    await db.commit()


async def _attempt_succeeded(db: AsyncSession, request: Request) -> None:
    """Un acceso correcto limpia el historial de esa direccion."""
    client = request.client.host if request.client else "desconocido"
    await db.execute(delete(LoginAttempt).where(LoginAttempt.client == client))
    await db.commit()


async def _audit(
    db: AsyncSession,
    action: str,
    user_id: str | None,
    client: str | None,
    detail: str | None = None,
) -> None:
    """
    Anota en el registro de auditoria.

    Sobrevive a las partidas a proposito: lo que hay que poder mirar meses
    despues no es quien opero una valvula sino quien entro y con que.
    """
    db.add(AuditEntry(action=action, user_id=user_id, client=client, detail=detail))
    await db.commit()


def _client_of(request: Request) -> str:
    return request.client.host if request.client else "desconocido"


# --------------------------------------------------------------------------
# Cookie del token de refresco
# --------------------------------------------------------------------------


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    response.set_cookie(
        key=settings.cookie_name,
        value=raw_token,
        max_age=settings.refresh_token_days * 24 * 3600,
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
        path=settings.cookie_path,
    )


def _clear_refresh_cookie(response: Response) -> None:
    # Los atributos deben coincidir con los del alta o el navegador no la
    # reconoce como la misma cookie y no la borra.
    response.delete_cookie(
        key=settings.cookie_name,
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
        path=settings.cookie_path,
    )


# --------------------------------------------------------------------------
# Emision de sesion
# --------------------------------------------------------------------------


def _profile(user: User) -> UserProfile:
    return UserProfile(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        created_at=as_utc(user.created_at).isoformat(),
        preferred_role=user.preferred_role,
        preferred_domain=user.preferred_domain,
    )


async def _issue_session(
    session: AsyncSession,
    response: Response,
    user: User,
    family_id: str | None = None,
) -> AuthSession:
    """Emite un par acceso/refresco y deja el refresco en la cookie."""
    raw, token_hash = new_refresh_token()

    session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=token_hash,
            family_id=family_id or new_family_id(),
            expires_at=utcnow() + timedelta(days=settings.refresh_token_days),
        )
    )
    await session.commit()

    _set_refresh_cookie(response, raw)
    return AuthSession(
        access_token=create_access_token(user.id),
        expires_in=settings.access_token_seconds,
        user=_profile(user),
    )


async def _revoke_family(session: AsyncSession, family_id: str) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    await session.commit()


# --------------------------------------------------------------------------
# Dependencia: usuario autenticado
# --------------------------------------------------------------------------


async def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> User:
    """
    Resuelve el usuario del token de acceso.

    Es la unica autorizacion que cuenta: los guardas del router de Vue son
    comodidad para el usuario, no una barrera. Cualquier ruta protegida
    depende de esto.
    """
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Sesion no valida o caducada",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if credentials is None:
        raise unauthorized

    claims = decode_access_token(credentials.credentials)
    if claims is None:
        raise unauthorized

    user = await session.get(User, claims["sub"])
    if user is None or not user.is_active:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(current_user)]
DbSession = Annotated[AsyncSession, Depends(get_session)]


# --------------------------------------------------------------------------
# Rutas
# --------------------------------------------------------------------------


@router.post("/register", response_model=AuthSession, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    session: DbSession,
) -> AuthSession:
    await _throttle(session, request, payload.email)

    email = payload.email.strip().lower()
    existing = await session.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe una cuenta con ese correo",
        )

    user = User(
        email=email,
        display_name=payload.display_name.strip(),
        password_hash=hash_password(payload.password),
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)

    await _attempt_succeeded(session, request)
    await _audit(session, "register", user.id, _client_of(request), email)
    return await _issue_session(session, response, user)


@router.post("/login", response_model=AuthSession)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: DbSession,
) -> AuthSession:
    await _throttle(session, request, payload.email)

    email = payload.email.strip().lower()
    user = await session.scalar(select(User).where(User.email == email))

    # Se verifica siempre, incluso sin usuario: verify_password gasta el
    # mismo tiempo contra un hash de descarte.
    if not verify_password(payload.password, user.password_hash if user else None):
        await _audit(session, "login_failed", user.id if user else None, _client_of(request), email)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_CREDENTIALS)

    assert user is not None  # garantizado por la verificacion anterior
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Esta cuenta esta deshabilitada"
        )

    # Si los parametros de Argon2 han subido desde el alta, se recalcula
    # ahora que tenemos la contrasena en claro. Es el unico momento posible.
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
        await session.commit()

    await _attempt_succeeded(session, request)
    await _audit(session, "login", user.id, _client_of(request), email)
    return await _issue_session(session, response, user)


@router.post("/refresh", response_model=AuthSession)
async def refresh(request: Request, response: Response, session: DbSession) -> AuthSession:
    invalid = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="Sesion caducada, vuelve a entrar"
    )

    raw = request.cookies.get(settings.cookie_name)
    if not raw:
        raise invalid

    token = await session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw))
    )
    if token is None:
        _clear_refresh_cookie(response)
        raise invalid

    # Reutilizacion: este token ya se canjeo. Existe una copia, y no se
    # puede saber cual de las dos partes es la legitima. Se cae toda la
    # familia y ambas vuelven a identificarse.
    if token.used_at is not None:
        await _revoke_family(session, token.family_id)
        # Lo que mas importa del registro de auditoria: una reutilizacion
        # significa que alguien tiene una credencial que no deberia.
        await _audit(
            session, "token_reuse", token.user_id, _client_of(request),
            f"familia {token.family_id} revocada",
        )
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Se ha detectado un uso duplicado de la sesion. Vuelve a entrar.",
        )

    if not token.is_usable(datetime.now(timezone.utc)):
        _clear_refresh_cookie(response)
        raise invalid

    user = await session.get(User, token.user_id)
    if user is None or not user.is_active:
        _clear_refresh_cookie(response)
        raise invalid

    token.used_at = utcnow()
    return await _issue_session(session, response, user, family_id=token.family_id)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response, session: DbSession) -> Response:
    """
    Cierra la sesion.

    Responde 204 incluso sin cookie valida: cerrar sesion nunca debe fallar
    ni revelar si la que traias servia para algo.
    """
    raw = request.cookies.get(settings.cookie_name)
    if raw:
        token = await session.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw))
        )
        if token is not None:
            await _revoke_family(session, token.family_id)

    _clear_refresh_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserProfile)
async def me(user: CurrentUser) -> UserProfile:
    return _profile(user)
