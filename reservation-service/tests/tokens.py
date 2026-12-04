"""Тестовые JWT: свой RSA-ключ вместо Keycloak.

Фикстура `trusted_signing_key` в conftest подменяет поиск ключа в JWKs
на PUBLIC_KEY — токены, подписанные PRIVATE_KEY, сервис считает валидными.
"""

import time
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from src.config import settings

RSA_PUBLIC_EXPONENT = 65537
RSA_KEY_SIZE = 2048
TOKEN_TTL_SECONDS = 300
TEST_KEY_ID = "test-key"
DEFAULT_USERNAME = "Test Max"

PRIVATE_KEY = rsa.generate_private_key(public_exponent=RSA_PUBLIC_EXPONENT, key_size=RSA_KEY_SIZE)
PUBLIC_KEY = PRIVATE_KEY.public_key()
# Ключ «чужого» IdP: подпись им сервис должен отвергать.
FOREIGN_KEY = rsa.generate_private_key(public_exponent=RSA_PUBLIC_EXPONENT, key_size=RSA_KEY_SIZE)


def make_token(
    username: str | None = DEFAULT_USERNAME,
    *,
    issuer: str | None = None,
    expires_in: int = TOKEN_TTL_SECONDS,
    key: rsa.RSAPrivateKey = PRIVATE_KEY,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": issuer or settings.auth_issuer,
        "iat": now,
        "exp": now + expires_in,
        **({"preferred_username": username} if username is not None else {}),
        **(extra_claims or {}),
    }
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": TEST_KEY_ID})


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def auth_headers(username: str = DEFAULT_USERNAME) -> dict[str, str]:
    return bearer(make_token(username))
