import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend import auth
from backend.main import app
from macrodelta.feed import ROOT

DB = ROOT / "macrodelta.db"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    monkeypatch.delenv("SESSION_SECRET", raising=False)
    monkeypatch.delenv("DB_PATH", raising=False)
    auth.failures.clear()


@pytest.fixture
def client():
    with TestClient(app) as c:  # the context manager runs lifespan
        yield c


@pytest.fixture
def data(client):
    """GET a data endpoint and return its JSON; skips when the database has not been built."""
    if not DB.exists():
        pytest.skip("build macrodelta.db first")

    def get(path, **params):
        response = client.get(path, params=params)
        assert response.status_code == 200, response.text
        return response.json()

    return get


@pytest.fixture
def db():
    if not DB.exists():
        pytest.skip("build macrodelta.db first")
    connection = sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)
    yield connection
    connection.close()
