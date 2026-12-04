import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from src.config import normalize_database_url
from src.database import Base, get_db
from src.main import app
from src import auth
from tests.tokens import PUBLIC_KEY

DEFAULT_TEST_DATABASE_URL = "postgresql+psycopg://program:test@localhost:5432/reservations_test"
TRUNCATE_RESERVATION = "TRUNCATE TABLE reservation RESTART IDENTITY CASCADE"


@pytest.fixture(autouse=True)
def trusted_signing_key(monkeypatch):
    """Подпись проверяется тестовым ключом из tests.tokens вместо JWKs Keycloak."""
    monkeypatch.setattr(auth, "_signing_key", lambda _token: PUBLIC_KEY)


@pytest.fixture(scope="session")
def engine():
    url = normalize_database_url(
        os.getenv("TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)
    )
    engine = create_engine(url, pool_pre_ping=True, future=True)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def client(engine):
    with engine.begin() as connection:
        connection.execute(text(TRUNCATE_RESERVATION))

    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()
