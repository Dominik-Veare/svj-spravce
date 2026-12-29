"""Dlužníci (přehled dluhů k datu) a evidence odeslaných upomínek."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from database import db_dep, dict_from_row
from models import DebtReminderModel
from services.debts import build_debts
from services.periods import parse_date

router = APIRouter(prefix="/api", tags=["Dlužníci"])

REMINDER_METHODS = {"print", "email", "other"}


def _as_of(value: Optional[str]) -> date:
    if not value:
        return date.today()
    d = parse_date(value)
    if not d:
        raise HTTPException(status_code=400, detail="Neplatné datum as_of (očekáváno RRRR-MM-DD)")
    return d


@router.get("/debts")
def get_debts(as_of: Optional[str] = None, include_settlement: bool = True, conn=Depends(db_dep)):
    """Dluhy bytů k datu `as_of` (výchozí dnes): nezaplacené / částečně zaplacené splatné měsíce
    od zahájení hospodaření + nedoplatky vyúčtování za uzavřené roky."""
    return build_debts(conn, _as_of(as_of), include_settlement=include_settlement)


# ------------------------------------------
# Evidence upomínek
# ------------------------------------------
def _validate(conn, data: DebtReminderModel):
    if not parse_date(data.date):
        raise HTTPException(status_code=400, detail="Neplatné datum upomínky (očekáváno RRRR-MM-DD)")
    if data.method not in REMINDER_METHODS:
        raise HTTPException(status_code=400, detail="Způsob odeslání musí být 'print', 'email' nebo 'other'")
    if not conn.execute("SELECT id FROM apartments WHERE id = ?", (data.apartment_id,)).fetchone():
        raise HTTPException(status_code=400, detail="Byt neexistuje")


@router.get("/debt-reminders")
def list_reminders(apartment_id: Optional[int] = None, conn=Depends(db_dep)):
    sql = """
        SELECT r.*, a.unit_number, a.owner_name FROM debt_reminders r
        JOIN apartments a ON a.id = r.apartment_id
    """
    params = ()
    if apartment_id is not None:
        sql += " WHERE r.apartment_id = ?"
        params = (apartment_id,)
    sql += " ORDER BY r.date DESC, r.id DESC"
    return [dict_from_row(r) for r in conn.execute(sql, params).fetchall()]


@router.post("/debt-reminders")
def create_reminder(data: DebtReminderModel, conn=Depends(db_dep)):
    _validate(conn, data)
    cur = conn.execute(
        "INSERT INTO debt_reminders (apartment_id, date, amount, method, note) VALUES (?, ?, ?, ?, ?)",
        (data.apartment_id, parse_date(data.date).isoformat(), data.amount, data.method, data.note or ""),
    )
    conn.commit()
    return dict_from_row(conn.execute("SELECT * FROM debt_reminders WHERE id = ?", (cur.lastrowid,)).fetchone())


@router.put("/debt-reminders/{reminder_id}")
def update_reminder(reminder_id: int, data: DebtReminderModel, conn=Depends(db_dep)):
    if not conn.execute("SELECT id FROM debt_reminders WHERE id = ?", (reminder_id,)).fetchone():
        raise HTTPException(status_code=404, detail="Upomínka nenalezena")
    _validate(conn, data)
    conn.execute(
        "UPDATE debt_reminders SET apartment_id = ?, date = ?, amount = ?, method = ?, note = ? WHERE id = ?",
        (data.apartment_id, parse_date(data.date).isoformat(), data.amount, data.method, data.note or "", reminder_id),
    )
    conn.commit()
    return dict_from_row(conn.execute("SELECT * FROM debt_reminders WHERE id = ?", (reminder_id,)).fetchone())


@router.delete("/debt-reminders/{reminder_id}")
def delete_reminder(reminder_id: int, conn=Depends(db_dep)):
    cur = conn.execute("DELETE FROM debt_reminders WHERE id = ?", (reminder_id,))
    conn.commit()
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Upomínka nenalezena")
    return {"status": "ok"}
