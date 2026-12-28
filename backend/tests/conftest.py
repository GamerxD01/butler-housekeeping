import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.db import get_session
from app.main import app
from app.seed import seed


@pytest.fixture
def engine():
    """A fresh in-memory database with the 500 demo rooms."""
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session)
    return engine


@pytest.fixture
def session(engine):
    """For testing the rules in housekeeping.py directly."""
    with Session(engine) as session:
        yield session


@pytest.fixture
def client(engine):
    """For testing through the API, on the same database as `session`."""
    def session_override():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = session_override
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def hotel():
    """An empty hotel; tests add the rooms they need with tests/small_hotel.py."""
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    return engine


@pytest.fixture
def small_client(hotel):
    """The API on the small hotel."""
    def session_override():
        with Session(hotel) as session:
            yield session

    app.dependency_overrides[get_session] = session_override
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch):
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
