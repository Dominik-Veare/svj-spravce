"""Kalendář povinností SVJ – roční přehled termínů (logika v services/obligations.py)."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from database import db_dep, dict_from_row
from services import obligations as svc
from services.periods import parse_date

router = APIRouter(prefix="/api", tags=["Kalendář povinností"])

# Kódy, u kterých lze ruční stav zadat (vestavěné povinnosti; ostatní mají vlastní evidenci)
_MANUAL_PREFIXES = ("minutes:", "document:")
_MANUAL_CODES = {"assembly", "settlement_delivery", "financial_statements", "statements_publication", "tax_return",
                 # povinnosti ze stanov SVJ
                 "chairman_term", "budget", "budget_current", "insurance", "chairman_limit"}


class StatusInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    code: str
    year: int
    status: str = "done"  # 'done' | 'not_required' | 'note'
    done_date: Optional[str] = ""
    note: Optional[str] = ""


class CustomInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str
    due_date: str
    recurrence: str = "none"  # 'none' | 'yearly' | 'months'
    interval_months: Optional[int] = None
    note: Optional[str] = ""
    remind_days: int = 30


class DoneInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    done_date: Optional[str] = ""
    note: Optional[str] = ""


def _today(value: Optional[str]) -> Optional[date]:
    return parse_date(value) if value else None


def _ensure(conn):
    svc.ensure_tables(conn.cursor())


def _check_date(value: Optional[str], label: str, required: bool = False) -> str:
    value = (value or "").strip()
    if not value:
        if required:
            raise HTTPException(status_code=400, detail=f"Vyplňte pole „{label}“.")
        return ""
    d = parse_date(value)
    if not d:
        raise HTTPException(status_code=400, detail=f"Neplatné datum v poli „{label}“ (očekáváno RRRR-MM-DD).")
    return d.isoformat()


# ------------------------------------------------------------------
# Přehled
# ------------------------------------------------------------------
@router.get("/obligations")
def get_obligations(year: Optional[int] = None, today: Optional[str] = None, conn=Depends(db_dep)):
    """Roční přehled povinností. `today` (RRRR-MM-DD) slouží jen pro testy / náhled k jinému datu."""
    _ensure(conn)
    t = _today(today) or date.today()
    return svc.build_obligations(conn, year or t.year, t)


@router.get("/obligations/upcoming")
def get_upcoming(today: Optional[str] = None, limit: int = 5, conn=Depends(db_dep)):
    """Nejbližší povinnosti po termínu nebo do 30 dní (pro Nástěnku)."""
    _ensure(conn)
    t = _today(today) or date.today()
    items = svc.upcoming_obligations(conn, t)
    return {"today": t.isoformat(), "count": len(items), "items": items[:max(1, limit)]}


# ------------------------------------------------------------------
# Ruční stav vestavěných povinností
# ------------------------------------------------------------------
@router.put("/obligations/status")
def set_status(data: StatusInput, conn=Depends(db_dep)):
    _ensure(conn)
    code = (data.code or "").strip()
    if code not in _MANUAL_CODES and not code.startswith(_MANUAL_PREFIXES):
        raise HTTPException(status_code=400, detail="U této povinnosti nelze ruční stav zadat.")
    if data.status not in svc.MANUAL_STATUSES:
        raise HTTPException(status_code=400, detail="Neplatný stav (povoleno: done, not_required, note).")
    if data.status == "not_required" and code != "tax_return":
        raise HTTPException(status_code=400, detail="Volbu „není povinné“ lze použít jen u daňového přiznání.")
    done_date = _check_date(data.done_date, "Datum splnění")
    if data.status == "done" and not done_date:
        done_date = date.today().isoformat()
    note = (data.note or "").strip()
    conn.execute("""
        INSERT INTO obligation_status (code, year, status, done_date, note, updated_at)
        VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(code, year) DO UPDATE SET
            status = excluded.status, done_date = excluded.done_date,
            note = excluded.note, updated_at = CURRENT_TIMESTAMP
    """, (code, data.year, data.status, done_date if data.status != "note" else "", note))
    conn.commit()
    row = conn.execute("SELECT * FROM obligation_status WHERE code = ? AND year = ?", (code, data.year)).fetchone()
    return dict_from_row(row)


@router.delete("/obligations/status")
def clear_status(code: str, year: int, conn=Depends(db_dep)):
    _ensure(conn)
    conn.execute("DELETE FROM obligation_status WHERE code = ? AND year = ?", (code, year))
    conn.commit()
    return {"status": "ok"}


# ------------------------------------------------------------------
# Vlastní termíny
# ------------------------------------------------------------------
def _custom_values(data: CustomInput) -> tuple:
    title = (data.title or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="Zadejte název termínu.")
    due = _check_date(data.due_date, "Datum", required=True)
    if data.recurrence not in svc.RECURRENCES:
        raise HTTPException(status_code=400, detail="Neplatné opakování (none, yearly, months).")
    interval = None
    if data.recurrence == "months":
        interval = int(data.interval_months or 0)
        if not 1 <= interval <= 240:
            raise HTTPException(status_code=400, detail="Interval opakování musí být 1–240 měsíců.")
    remind = int(data.remind_days if data.remind_days is not None else 30)
    if not 0 <= remind <= 365:
        raise HTTPException(status_code=400, detail="Upozornění předem musí být 0–365 dní.")
    return title, due, data.recurrence, interval, (data.note or "").strip(), remind


def _get_custom(conn, cid: int) -> dict:
    row = conn.execute("SELECT * FROM obligation_custom WHERE id = ?", (cid,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Termín nenalezen.")
    return dict_from_row(row)


@router.get("/obligations/custom")
def list_custom(conn=Depends(db_dep)):
    _ensure(conn)
    return [dict_from_row(r) for r in conn.execute("SELECT * FROM obligation_custom ORDER BY due_date, id").fetchall()]


@router.post("/obligations/custom")
def create_custom(data: CustomInput, conn=Depends(db_dep)):
    _ensure(conn)
    cur = conn.execute("""
        INSERT INTO obligation_custom (title, due_date, recurrence, interval_months, note, remind_days)
        VALUES (?, ?, ?, ?, ?, ?)
    """, _custom_values(data))
    conn.commit()
    return _get_custom(conn, cur.lastrowid)


@router.put("/obligations/custom/{cid}")
def update_custom(cid: int, data: CustomInput, conn=Depends(db_dep)):
    _ensure(conn)
    _get_custom(conn, cid)
    conn.execute("""
        UPDATE obligation_custom SET title = ?, due_date = ?, recurrence = ?, interval_months = ?,
            note = ?, remind_days = ?
        WHERE id = ?
    """, _custom_values(data) + (cid,))
    conn.commit()
    return _get_custom(conn, cid)


@router.delete("/obligations/custom/{cid}")
def delete_custom(cid: int, conn=Depends(db_dep)):
    _ensure(conn)
    conn.execute("UPDATE obligation_custom SET next_id = NULL WHERE next_id = ?", (cid,))
    conn.execute("DELETE FROM obligation_custom WHERE id = ?", (cid,))
    conn.commit()
    return {"status": "ok"}


@router.post("/obligations/custom/{cid}/done")
def complete_custom(cid: int, data: DoneInput, conn=Depends(db_dep)):
    """Odškrtnutí termínu; u opakovaného termínu se vytvoří další výskyt (jen jednou)."""
    _ensure(conn)
    row = _get_custom(conn, cid)
    done_date = _check_date(data.done_date, "Datum splnění") or date.today().isoformat()
    conn.execute("UPDATE obligation_custom SET done_date = ?, done_note = ? WHERE id = ?",
                 (done_date, (data.note or "").strip(), cid))
    nxt = None
    if not row.get("next_id"):
        nd = svc.next_due_date(row)
        if nd:
            cur = conn.execute("""
                INSERT INTO obligation_custom (title, due_date, recurrence, interval_months, note, remind_days)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (row["title"], nd.isoformat(), row["recurrence"], row["interval_months"],
                  row["note"] or "", row["remind_days"]))
            conn.execute("UPDATE obligation_custom SET next_id = ? WHERE id = ?", (cur.lastrowid, cid))
            nxt = cur.lastrowid
    conn.commit()
    return {"item": _get_custom(conn, cid), "next": _get_custom(conn, nxt) if nxt else None}


@router.post("/obligations/custom/{cid}/undo")
def undo_custom(cid: int, conn=Depends(db_dep)):
    """Zrušení odškrtnutí; automaticky vytvořený další výskyt se smaže, pokud ještě není splněn."""
    _ensure(conn)
    row = _get_custom(conn, cid)
    if row.get("next_id"):
        child = conn.execute("SELECT * FROM obligation_custom WHERE id = ?", (row["next_id"],)).fetchone()
        if child and not (child["done_date"] or ""):
            conn.execute("DELETE FROM obligation_custom WHERE id = ?", (child["id"],))
            conn.execute("UPDATE obligation_custom SET next_id = NULL WHERE id = ?", (cid,))
    conn.execute("UPDATE obligation_custom SET done_date = '', done_note = '' WHERE id = ?", (cid,))
    conn.commit()
    return _get_custom(conn, cid)
