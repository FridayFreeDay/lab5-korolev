from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DATABASE_URL = "postgresql+psycopg://program:test@localhost:5432/libraries"
DEFAULT_PORT = 8060
POSTGRES_SCHEME_PREFIXES = ("postgres://", "postgresql://")
PSYCOPG_SCHEME = "postgresql+psycopg://"


def normalize_database_url(url: str) -> str:
    """Приводит URL со схемой `postgres://` к драйверу psycopg3."""
    for prefix in POSTGRES_SCHEME_PREFIXES:
        if url.startswith(prefix):
            return PSYCOPG_SCHEME + url[len(prefix):]
    return url

# Keycloak realm lab5. Issuer — публичный адрес (так его видит клиент, получивший
# токен), JWKs — внутренний адрес в кластере, оттуда сервис берёт публичные ключи.
DEFAULT_AUTH_ISSUER = "http://localhost:8090/realms/lab5"
DEFAULT_AUTH_JWKS_URL = "http://localhost:8090/realms/lab5/protocol/openid-connect/certs"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = DEFAULT_DATABASE_URL
    port: int = DEFAULT_PORT
    auth_issuer: str = DEFAULT_AUTH_ISSUER
    auth_jwks_url: str = DEFAULT_AUTH_JWKS_URL
    seed_on_startup: bool = True

    @field_validator("database_url")
    @classmethod
    def _normalize(cls, value: str) -> str:
        return normalize_database_url(value)


settings = Settings()
