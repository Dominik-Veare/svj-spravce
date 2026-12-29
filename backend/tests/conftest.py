"""Společné fixtures pro testy backendu.

Každý test dostane vlastní čerstvou SQLite databázi v dočasné složce –
skutečná `svj_data.db` se nikdy nepoužije.
"""
import os
import sys
import tempfile

import pytest

# Proměnné prostředí MUSÍ být nastavené před importem aplikace
# (database.py a attachments.py čtou cesty při importu).
_SESSION_DIR = tempfile.mkdtemp(prefix="svj-tests-")
os.environ["SVJ_DB_PATH"] = os.path.join(_SESSION_DIR, "import-time.db")
os.environ["SVJ_BACKUP_DIR"] = os.path.join(_SESSION_DIR, "zalohy")
os.environ["SVJ_ARCHIVE_DIR"] = os.path.join(_SESSION_DIR, "archiv")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import database  # noqa: E402


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    """Čerstvá inicializovaná databáze (s výchozími ukázkovými byty a předpisy)."""
    path = str(tmp_path / "svj_test.db")
    monkeypatch.setattr(database, "DB_PATH", path)
    monkeypatch.setattr(database, "BACKUP_DIR", str(tmp_path / "zalohy"))
    database.init_db()
    from tests.demo_data import seed_demo_structure
    c = database.get_db()
    try:
        seed_demo_structure(c)
    finally:
        c.close()
    return path


@pytest.fixture
def conn(db_path):
    c = database.get_db()
    yield c
    c.close()


@pytest.fixture
def client(db_path):
    from fastapi.testclient import TestClient
    from main import app

    # Host "localhost" – jinak ochrana local_only_guard vrátí 403 (TestClient posílá "testserver").
    with TestClient(app, base_url="http://localhost") as c:
        yield c
