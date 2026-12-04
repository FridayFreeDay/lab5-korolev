"""Проверка token-based авторизации (src/auth.py) на отдельном мини-приложении.

Файл одинаковый во всех сервисах: модуль auth в них один и тот же.
"""

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from src import auth
from tests.tokens import FOREIGN_KEY, PUBLIC_KEY, TEST_KEY_ID, bearer, make_token

PROTECTED_PATH = "/protected"
REAL_SIGNING_KEY = auth._signing_key  # до подмены фикстурой trusted_signing_key

protected_app = FastAPI()
auth.register_auth_handlers(protected_app)


@protected_app.get(PROTECTED_PATH)
def protected(user: auth.AuthUser = Depends(auth.current_user)) -> dict[str, str]:
    return {"name": user.name, "token": user.token}


@pytest.fixture()
def api():
    return TestClient(protected_app)


def test_valid_token_gives_username_from_preferred_username(api):
    token = make_token("Иван Петров")

    response = api.get(PROTECTED_PATH, headers=bearer(token))

    assert response.status_code == 200
    assert response.json() == {"name": "Иван Петров", "token": token}


def test_missing_authorization_header_returns_401(api):
    response = api.get(PROTECTED_PATH)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert "message" in response.json()


@pytest.mark.parametrize(
    "headers",
    [
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Bearer not-a-jwt"},
        {"Authorization": "Bearer "},
    ],
    ids=["basic-scheme", "garbage-token", "empty-token"],
)
def test_malformed_authorization_returns_401(api, headers):
    assert api.get(PROTECTED_PATH, headers=headers).status_code == 401


def test_token_signed_by_foreign_key_returns_401(api):
    token = make_token(key=FOREIGN_KEY)

    assert api.get(PROTECTED_PATH, headers=bearer(token)).status_code == 401


def test_expired_token_returns_401(api):
    token = make_token(expires_in=-60)

    response = api.get(PROTECTED_PATH, headers=bearer(token))

    assert response.status_code == 401
    assert "expired" in response.json()["message"].lower()


def test_token_from_other_issuer_returns_401(api):
    token = make_token(issuer="http://evil.example/realms/lab5")

    assert api.get(PROTECTED_PATH, headers=bearer(token)).status_code == 401


def test_token_without_username_returns_401(api):
    assert api.get(PROTECTED_PATH, headers=bearer(make_token(username=None))).status_code == 401


def test_token_with_hmac_algorithm_is_rejected(api):
    """Подмена алгоритма: HS256 с публичным ключом в роли секрета не принимается."""
    token = jwt.encode(
        {"preferred_username": "x", "iss": "any", "exp": 9999999999}, "test-secret-long-enough-for-hs256-key", algorithm="HS256"
    )

    assert api.get(PROTECTED_PATH, headers=bearer(token)).status_code == 401


class _StaticJwksClient(jwt.PyJWKClient):
    """PyJWKClient, у которого JWK Set не скачивается по сети, а задан в тесте."""

    def __init__(self, jwk_set=None, error: Exception | None = None) -> None:
        super().__init__("http://idp.test/certs")
        self._jwk_set = jwk_set
        self._error = error

    def fetch_data(self):
        if self._error is not None:
            raise self._error
        return self._jwk_set


def _jwk_set(public_key, kid: str = TEST_KEY_ID) -> dict:
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(public_key, as_dict=True)
    return {"keys": [{**jwk, "kid": kid, "use": "sig", "alg": "RS256"}]}


def test_signing_key_is_taken_from_jwks_by_kid(api, monkeypatch):
    monkeypatch.setattr(auth, "_signing_key", REAL_SIGNING_KEY)
    monkeypatch.setattr(auth, "_jwks_client", lambda: _StaticJwksClient(_jwk_set(PUBLIC_KEY)))

    assert api.get(PROTECTED_PATH, headers=bearer(make_token())).status_code == 200


def test_unknown_kid_returns_401(api, monkeypatch):
    monkeypatch.setattr(auth, "_signing_key", REAL_SIGNING_KEY)
    monkeypatch.setattr(
        auth, "_jwks_client", lambda: _StaticJwksClient(_jwk_set(PUBLIC_KEY, kid="rotated"))
    )

    assert api.get(PROTECTED_PATH, headers=bearer(make_token())).status_code == 401


def test_unreachable_jwks_returns_503(api, monkeypatch):
    monkeypatch.setattr(auth, "_signing_key", REAL_SIGNING_KEY)
    error = jwt.PyJWKClientConnectionError("connection refused")
    monkeypatch.setattr(auth, "_jwks_client", lambda: _StaticJwksClient(error=error))

    response = api.get(PROTECTED_PATH, headers=bearer(make_token()))

    assert response.status_code == 503
    assert response.json() == {"message": "Identity Provider unavailable"}
