from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_PORT = 8080
DEFAULT_LIBRARY_SERVICE_URL = "http://localhost:8060"
DEFAULT_RESERVATION_SERVICE_URL = "http://localhost:8070"
DEFAULT_RATING_SERVICE_URL = "http://localhost:8050"

CONNECT_TIMEOUT_SECONDS = 2.0
READ_TIMEOUT_SECONDS = 5.0
POOL_TIMEOUT_SECONDS = 2.0
MAX_CONNECTIONS = 100
MAX_KEEPALIVE_CONNECTIONS = 20

# Circuit Breaker: после N отказов подряд сервис считается недоступным,
# через OPEN_TIMEOUT секунд пропускается пробный запрос.
# N=3: в тестовом сценарии rating-service падает дважды подряд до перезапуска,
# поэтому breaker не успевает отрезать уже поднявшийся сервис.
CIRCUIT_FAILURE_THRESHOLD = 3
CIRCUIT_OPEN_TIMEOUT_SECONDS = 5.0

# Интервал повтора отложенных запросов (возврат книги) — 10 секунд по заданию.
RETRY_INTERVAL_SECONDS = 10.0

# Keycloak realm lab5. Issuer — публичный адрес (так его видит клиент, получивший
# токен), JWKs — внутренний адрес в кластере, оттуда сервис берёт публичные ключи.
DEFAULT_AUTH_ISSUER = "http://localhost:8090/realms/lab5"
DEFAULT_AUTH_JWKS_URL = "http://localhost:8090/realms/lab5/protocol/openid-connect/certs"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    port: int = DEFAULT_PORT
    auth_issuer: str = DEFAULT_AUTH_ISSUER
    auth_jwks_url: str = DEFAULT_AUTH_JWKS_URL
    library_service_url: str = DEFAULT_LIBRARY_SERVICE_URL
    reservation_service_url: str = DEFAULT_RESERVATION_SERVICE_URL
    rating_service_url: str = DEFAULT_RATING_SERVICE_URL


settings = Settings()
