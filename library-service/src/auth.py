"""Token-based авторизация: проверка JWT access-токена по JWKs Identity Provider.

К Identity Provider на каждый запрос не ходим: публичные ключи (JWK Set) один раз
скачиваются с `AUTH_JWKS_URL` и кешируются, подпись и claims проверяются локально.

Модуль одинаковый во всех сервисах: каждый сервис проверяет токен сам
и не доверяет тому, что его уже проверил gateway.
"""

import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import jwt
from fastapi import Depends, FastAPI, Request, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.config import settings

SIGNING_ALGORITHMS = ["RS256"]
REQUIRED_CLAIMS = ["exp", "iss"]
USERNAME_CLAIM = "preferred_username"
JWKS_CACHE_SECONDS = 300
JWKS_TIMEOUT_SECONDS = 5

logger = logging.getLogger(__name__)

# auto_error=False: без заголовка FastAPI по умолчанию отдал бы 403,
# а по заданию нужна 401 — её формируем сами.
_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthUser:
    """Пользователь из проверенного токена. `token` нужен, чтобы пробросить его дальше."""

    name: str
    token: str


class UnauthorizedError(Exception):
    pass


class IdentityProviderUnavailableError(Exception):
    def __init__(self) -> None:
        super().__init__("Identity Provider unavailable")


@lru_cache(maxsize=1)
def _jwks_client() -> jwt.PyJWKClient:
    return jwt.PyJWKClient(
        settings.auth_jwks_url,
        cache_keys=True,
        lifespan=JWKS_CACHE_SECONDS,
        timeout=JWKS_TIMEOUT_SECONDS,
    )


def _signing_key(token: str) -> Any:
    """Публичный ключ из JWK Set по `kid` из заголовка токена."""
    return _jwks_client().get_signing_key_from_jwt(token).key


def decode_token(token: str) -> dict[str, Any]:
    """Проверяет подпись, `exp` и `iss`. Любая ошибка — UnauthorizedError.

    `aud` не проверяем: у access-токена Keycloak это `account`, а не наш API.
    """
    try:
        return jwt.decode(
            token,
            _signing_key(token),
            algorithms=SIGNING_ALGORITHMS,
            issuer=settings.auth_issuer,
            options={"require": REQUIRED_CLAIMS, "verify_aud": False},
        )
    except jwt.PyJWKClientConnectionError as error:
        logger.error("JWKs недоступен (%s): %s", settings.auth_jwks_url, error)
        raise IdentityProviderUnavailableError from error
    except jwt.PyJWTError as error:
        raise UnauthorizedError(f"Invalid token: {error}") from error


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> AuthUser:
    """FastAPI-dependency для закрытых эндпоинтов.

    Обычная (не async) функция: JWKs скачивается синхронно, и FastAPI
    выполнит её в threadpool, не блокируя event loop.
    """
    if credentials is None:
        raise UnauthorizedError("Authorization header with Bearer token is required")
    claims = decode_token(credentials.credentials)
    username = claims.get(USERNAME_CLAIM)
    if not username:
        raise UnauthorizedError(f"Token has no {USERNAME_CLAIM} claim")
    return AuthUser(name=username, token=credentials.credentials)


def current_username(user: AuthUser = Depends(current_user)) -> str:
    """Имя пользователя из токена — замена заголовку X-User-Name из ЛР2–ЛР4."""
    return user.name


def _json_error(status_code: int, exc: Exception, headers: dict[str, str] | None = None):
    return JSONResponse(status_code=status_code, content={"message": str(exc)}, headers=headers)


async def unauthorized_handler(_: Request, exc: Exception) -> JSONResponse:
    return _json_error(status.HTTP_401_UNAUTHORIZED, exc, {"WWW-Authenticate": "Bearer"})


async def identity_provider_unavailable_handler(_: Request, exc: Exception) -> JSONResponse:
    return _json_error(status.HTTP_503_SERVICE_UNAVAILABLE, exc)


def register_auth_handlers(app: FastAPI) -> None:
    app.add_exception_handler(UnauthorizedError, unauthorized_handler)
    app.add_exception_handler(IdentityProviderUnavailableError, identity_provider_unavailable_handler)
