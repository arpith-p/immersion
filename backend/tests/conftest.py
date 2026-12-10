import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="archvista-test-")
os.environ["ARCHVISTA_DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["ARCHVISTA_STORAGE_DIR"] = f"{_tmp}/storage"
os.environ["ARCHVISTA_SECRET_KEY"] = "test-secret-key-for-pytest-only-0123456789"
os.environ["ARCHVISTA_ENV"] = "development"

import pytest  # noqa: E402
from app import models  # noqa: E402,F401
from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.storage import LocalStorage, set_storage  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(autouse=True)
def clean_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    set_storage(LocalStorage(f"{_tmp}/storage"))
    yield


@pytest.fixture
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def register(client, email="arch@example.com", password="correct horse", **extra):
    r = client.post("/auth/register", json={"email": email, "password": password, **extra})
    assert r.status_code == 201, r.text
    t = client.post("/auth/login", json={"email": email, "password": password})
    assert t.status_code == 200, t.text
    return {"Authorization": f"Bearer {t.json()['access_token']}"}


@pytest.fixture
def auth(client):
    return register(client)
