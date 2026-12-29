"""Cesty ke statickým souborům, nastavení dodavatelů, klíče v účetním deníku, zálohy s přílohami."""
import base64
import os
import sqlite3

import pytest

import database
from services import backup


@pytest.fixture
def archive(tmp_path, monkeypatch):
    path = str(tmp_path / "archiv")
    monkeypatch.setattr(database, "ARCHIVE_DIR", path)
    from routers import attachments
    monkeypatch.setattr(attachments, "ARCHIVE_DIR", path)
    return path


@pytest.mark.parametrize("path", [
    "..%2Fmodels.py", "..%5Cmodels.py", "%2e%2e%2fmain.py", "C:%2FWindows%2Fwin.ini", "C:%5CWindows%5Cwin.ini",
    "%2F%2Flocalhost%2Fc$%2FWindows%2Fwin.ini", "assets%2F..%2F..%2Fdatabase.py", "..%2Fstatic_x%2Fa",
])
def test_static_files_cannot_leave_folder(client, path):
    r = client.get("/" + path)
    assert r.status_code in (200, 404)
    if r.status_code == 200:
        assert "<!doctype html" in r.text[:200].lower()  # vždy jen úvodní stránka aplikace


def test_supplier_can_be_cleared(client):
    svj = client.get("/api/svj").json()
    empty = {"supplier_electricity_account": "", "supplier_electricity_name": "", "supplier_water_account": "",
             "supplier_water_name": "", "bank_monthly_fee": 0}
    r = client.put("/api/svj", json={**svj, **empty}).json()
    assert {k: r[k] for k in empty} == empty
    r = client.put("/api/svj", json={**svj, "supplier_water_name": "Vodárna", "bank_monthly_fee": 55}).json()
    without = {k: v for k, v in r.items() if k not in empty}
    r = client.put("/api/svj", json=without).json()  # nezaslané pole = ponechat
    assert r["supplier_water_name"] == "Vodárna" and r["bank_monthly_fee"] == 55


def test_editing_journal_entry_keeps_allocation_key(client, conn):
    e = client.post("/api/expenses", json={"year": 2026, "date": "2026-05-01", "category": "insurance",
                                           "category_name": "Pojištění", "description": "Pojistka", "amount": 100,
                                           "allocation_key": "equal"}).json()
    body = {"origin_type": "expense", "origin_id": e["id"], "target_type": "expense", "year": 2026,
            "date": "2026-05-01", "amount": 120, "category": "insurance", "description": "Pojistka"}
    key = lambda: conn.execute("SELECT allocation_key FROM expenses WHERE id = ?", (e["id"],)).fetchone()[0]
    assert client.post("/api/accounting/convert-entry", json={**body, "allocation_key": "equal"}).status_code == 200
    assert key() == "equal"
    client.post("/api/accounting/convert-entry", json={**body, "category": "water"})
    assert key() == "persons"


def test_move_expenses_to_repair_fund(client, conn):
    ids = {}
    for cat in ("repair_maintenance", "electricity"):
        ids[cat] = client.post("/api/expenses", json={
            "year": 2026, "date": "2026-05-01", "category": cat, "category_name": cat, "description": cat,
            "amount": 100, "allocation_key": "area_sqm"}).json()["id"]
    flags = {e["id"]: e["suggest_repair_fund"] for e in client.get("/api/expenses?year=2026").json()["expenses"]}
    assert flags[ids["repair_maintenance"]] is True and flags[ids["electricity"]] is False
    r = client.post("/api/expenses/move-to-repair-fund", json={"ids": [ids["repair_maintenance"]]})
    assert r.json()["changed"] == 1
    assert not any(e["suggest_repair_fund"] for e in client.get("/api/expenses?year=2026").json()["expenses"])


# ---------- Zálohy ----------
def _attach(client, text="obsah"):
    doc = client.post("/api/documents", json={"title": "Stanovy", "category": "stanovy"})
    r = client.post("/api/attachments", json={
        "entity_type": "document", "entity_id": doc.json().get("id", 1), "filename": "stanovy.txt",
        "mime_type": "text/plain", "data_base64": base64.b64encode(text.encode()).decode()})
    assert r.status_code == 200, r.text
    return r.json()


def _files(root):
    return sorted(f for _d, _s, files in os.walk(root) for f in files)


def test_backup_contains_attachments_and_second_copy(archive, client, tmp_path):
    att = _attach(client)
    second = tmp_path / "usb"
    r = client.put("/api/backup/second-dir", json={"path": str(second)})
    assert r.status_code == 400  # disk není připojený
    second.mkdir()
    r = client.put("/api/backup/second-dir", json={"path": str(second)})
    assert r.status_code == 200 and r.json()["second_ok"] is True, r.text

    for root in (tmp_path / "zalohy", second / backup.SECOND_SUBDIR):
        assert _files(root / "archiv") == _files(archive) != []
        db = sorted(f for f in os.listdir(root) if f.endswith(".db"))[-1]
        c = sqlite3.connect(root / db)
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert c.execute("SELECT COUNT(*) FROM apartments").fetchone()[0] == 4
        c.close()

    # Smazaná příloha v záloze zůstává
    assert client.delete(f"/api/attachments/{att['id']}").status_code == 200
    client.post("/api/backup/run")
    assert _files(archive) == [] and len(_files(tmp_path / "zalohy" / "archiv")) == 1


def test_missing_second_disk_is_reported_not_fatal(archive, client, tmp_path):
    second = tmp_path / "usb"
    second.mkdir()
    client.put("/api/backup/second-dir", json={"path": str(second)})
    ok = client.get("/api/backup/status").json()["second_last_success"]
    os.rename(second, tmp_path / "odpojeno")
    st = client.post("/api/backup/run").json()
    assert st["second_ok"] is False and st["second_last_success"] == ok and st["error"] == ""
    assert not second.exists()  # chybějící složka se nezakládá
    alerts = lambda today: [a for a in client.get("/api/alerts", params={"today": today}).json()["alerts"] if a["category"] == "backup"]
    assert alerts("2099-01-01") and not alerts(ok[:10])


def test_second_dir_validation(archive, client, tmp_path):
    os.makedirs(tmp_path / "zalohy", exist_ok=True)
    for bad in ("relativni", str(tmp_path / "zalohy")):
        assert client.put("/api/backup/second-dir", json={"path": bad}).status_code == 400
    assert client.put("/api/backup/second-dir", json={"path": ""}).json()["second_dir"] == ""
