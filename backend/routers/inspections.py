"""
Modul Revize & Termíny.
Evidence typů revizí (s intervaly), provedených revizí, závad a termínů příští revize.
"""
import calendar
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from database import db_dep, dict_from_row
from routers.attachments import list_attachments, delete_attachments_for

router = APIRouter(prefix="/api", tags=["Revize"])

WARN_DAYS = 60  # kolik dní předem upozorňovat na blížící se revizi
VALID_RESULTS = {"ok", "defects", "failed"}


# ------------------------------------------
# Modely
# ------------------------------------------
class InspectionTypeModel(BaseModel):
    name: str = Field(min_length=1)
    interval_months: int = Field(ge=1, le=240)
    legal_basis: Optional[str] = ""
    note: Optional[str] = ""
    active: int = 1
    sort_order: Optional[int] = 100


class InspectionModel(BaseModel):
    type_id: int
    date_performed: str
    technician: Optional[str] = ""
    report_number: Optional[str] = ""
    result: str = "ok"  # 'ok' | 'defects' | 'failed'
    defects: Optional[str] = ""
    defects_deadline: Optional[str] = ""
    defects_resolved: int = 0
    defects_resolved_date: Optional[str] = ""
    next_due_override: Optional[str] = ""
    expense_id: Optional[int] = None
    note: Optional[str] = ""


class ResolveDefects(BaseModel):
    resolved_date: str
    note: Optional[str] = ""


# ------------------------------------------
# Pomocné funkce
# ------------------------------------------
def _parse_date(value: str, field: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"Neplatné datum v poli „{field}“ (očekáváno RRRR-MM-DD)")


def add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def compute_next_due(inspection: dict, interval_months: int) -> Optional[str]:
    if inspection.get("next_due_override"):
        return inspection["next_due_override"]
    try:
        performed = datetime.strptime(inspection["date_performed"], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    return add_months(performed, interval_months).isoformat()


def _status_for(next_due: Optional[str], today: date):
    if not next_due:
        return "missing", None
    days_left = (datetime.strptime(next_due, "%Y-%m-%d").date() - today).days
    if days_left < 0:
        return "overdue", days_left
    if days_left <= WARN_DAYS:
        return "soon", days_left
    return "ok", days_left


def _validate_inspection(conn, data: InspectionModel):
    if data.result not in VALID_RESULTS:
        raise HTTPException(status_code=400, detail="Neplatný výsledek revize")
    _parse_date(data.date_performed, "Datum provedení")
    for field, label in [("defects_deadline", "Termín odstranění závad"),
                         ("defects_resolved_date", "Datum odstranění závad"),
                         ("next_due_override", "Příští revize (ručně)")]:
        val = getattr(data, field)
        if val:
            _parse_date(val, label)
    if not conn.execute("SELECT id FROM inspection_types WHERE id = ?", (data.type_id,)).fetchone():
        raise HTTPException(status_code=400, detail="Typ revize neexistuje")
    if data.expense_id and not conn.execute("SELECT id FROM expenses WHERE id = ?", (data.expense_id,)).fetchone():
        raise HTTPException(status_code=400, detail="Navázaný výdaj neexistuje")
    if data.result == "ok":
        # bez závad – vyčistit pole závad
        data.defects = ""
        data.defects_deadline = ""
        data.defects_resolved = 0
        data.defects_resolved_date = ""


def _enrich_inspection(conn, row) -> dict:
    d = dict_from_row(row)
    d["next_due"] = compute_next_due(d, d.get("interval_months") or 12)
    d["has_open_defects"] = d["result"] in ("defects", "failed") and not d["defects_resolved"]
    d["attachments"] = list_attachments(conn, "inspection", d["id"])
    return d


INSPECTION_SELECT = """
    SELECT i.*, t.name AS type_name, t.interval_months,
           e.description AS expense_description, e.amount AS expense_amount, e.date AS expense_date
    FROM inspections i
    JOIN inspection_types t ON t.id = i.type_id
    LEFT JOIN expenses e ON e.id = i.expense_id
"""


def build_overview(conn, today: Optional[date] = None) -> dict:
    """Stav všech aktivních typů revizí – použito i na Dashboardu."""
    today = today or date.today()
    types = conn.execute("SELECT * FROM inspection_types WHERE active = 1 ORDER BY sort_order, name").fetchall()
    items = []
    counts = {"ok": 0, "soon": 0, "overdue": 0, "missing": 0}
    total_open_defects = 0
    overdue_defects = 0

    for t in types:
        last = conn.execute(
            INSPECTION_SELECT + " WHERE i.type_id = ? ORDER BY i.date_performed DESC, i.id DESC LIMIT 1",
            (t["id"],)
        ).fetchone()
        last_d = _enrich_inspection(conn, last) if last else None
        next_due = last_d["next_due"] if last_d else None
        status, days_left = _status_for(next_due, today)
        counts[status] += 1

        open_defects = conn.execute("""
            SELECT id, date_performed, defects, defects_deadline FROM inspections
            WHERE type_id = ? AND result IN ('defects', 'failed') AND defects_resolved = 0
            ORDER BY date_performed DESC
        """, (t["id"],)).fetchall()
        total_open_defects += len(open_defects)
        for od in open_defects:
            if od["defects_deadline"] and od["defects_deadline"] < today.isoformat():
                overdue_defects += 1

        items.append({
            "type": dict_from_row(t),
            "last_inspection": last_d,
            "next_due": next_due,
            "days_left": days_left,
            "status": status,
            "open_defects": [dict_from_row(od) for od in open_defects],
        })

    # Nejnaléhavější nahoře
    order = {"overdue": 0, "missing": 1, "soon": 2, "ok": 3}
    items.sort(key=lambda x: (order[x["status"]], x["days_left"] if x["days_left"] is not None else -99999))

    if counts["overdue"] or overdue_defects:
        level = "red"
    elif counts["soon"] or counts["missing"] or total_open_defects:
        level = "amber"
    else:
        level = "green"

    return {
        "today": today.isoformat(),
        "warn_days": WARN_DAYS,
        "level": level,
        "counts": counts,
        "open_defects": total_open_defects,
        "overdue_defects": overdue_defects,
        "items": items,
    }


# ------------------------------------------
# Typy revizí
# ------------------------------------------
@router.get("/inspection-types")
def get_inspection_types(conn=Depends(db_dep)):
    rows = conn.execute("""
        SELECT t.*, (SELECT COUNT(*) FROM inspections i WHERE i.type_id = t.id) AS inspections_count
        FROM inspection_types t ORDER BY t.sort_order, t.name
    """).fetchall()
    return [dict_from_row(r) for r in rows]


@router.post("/inspection-types")
def create_inspection_type(t: InspectionTypeModel, conn=Depends(db_dep)):
    cur = conn.execute("""
        INSERT INTO inspection_types (name, interval_months, legal_basis, note, active, sort_order)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (t.name.strip(), t.interval_months, t.legal_basis or "", t.note or "", 1 if t.active else 0, t.sort_order or 100))
    conn.commit()
    row = conn.execute("SELECT * FROM inspection_types WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict_from_row(row)


@router.put("/inspection-types/{type_id}")
def update_inspection_type(type_id: int, t: InspectionTypeModel, conn=Depends(db_dep)):
    cur = conn.execute("""
        UPDATE inspection_types SET name = ?, interval_months = ?, legal_basis = ?, note = ?, active = ?, sort_order = ?
        WHERE id = ?
    """, (t.name.strip(), t.interval_months, t.legal_basis or "", t.note or "", 1 if t.active else 0, t.sort_order or 100, type_id))
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Typ revize nenalezen")
    conn.commit()
    row = conn.execute("SELECT * FROM inspection_types WHERE id = ?", (type_id,)).fetchone()
    return dict_from_row(row)


@router.delete("/inspection-types/{type_id}")
def delete_inspection_type(type_id: int, conn=Depends(db_dep)):
    cnt = conn.execute("SELECT COUNT(*) FROM inspections WHERE type_id = ?", (type_id,)).fetchone()[0]
    if cnt:
        raise HTTPException(status_code=400, detail=f"Typ má {cnt} záznam(ů) revizí – místo smazání jej deaktivujte.")
    conn.execute("DELETE FROM inspection_types WHERE id = ?", (type_id,))
    conn.commit()
    return {"status": "ok"}


# ------------------------------------------
# Přehled a záznamy revizí
# ------------------------------------------
@router.get("/inspections/overview")
def get_inspections_overview(conn=Depends(db_dep)):
    return build_overview(conn)


@router.get("/inspections")
def get_inspections(type_id: Optional[int] = None, conn=Depends(db_dep)):
    if type_id:
        rows = conn.execute(INSPECTION_SELECT + " WHERE i.type_id = ? ORDER BY i.date_performed DESC, i.id DESC", (type_id,)).fetchall()
    else:
        rows = conn.execute(INSPECTION_SELECT + " ORDER BY i.date_performed DESC, i.id DESC").fetchall()
    return [_enrich_inspection(conn, r) for r in rows]


@router.get("/inspections/expense-candidates")
def get_expense_candidates(conn=Depends(db_dep)):
    """Výdaje v kategorii „Revize a kontroly“ – pro navázání revize na fakturu."""
    rows = conn.execute("""
        SELECT e.id, e.date, e.supplier, e.invoice_number, e.description, e.amount,
               (SELECT i.id FROM inspections i WHERE i.expense_id = e.id LIMIT 1) AS linked_inspection_id
        FROM expenses e
        WHERE e.category = 'inspection'
        ORDER BY e.date DESC
    """).fetchall()
    return [dict_from_row(r) for r in rows]


def _save_values(data: InspectionModel):
    return (
        data.type_id, data.date_performed, data.technician or "", data.report_number or "", data.result,
        data.defects or "", data.defects_deadline or "", 1 if data.defects_resolved else 0,
        data.defects_resolved_date or "", data.next_due_override or "", data.expense_id, data.note or ""
    )


@router.post("/inspections")
def create_inspection(data: InspectionModel, conn=Depends(db_dep)):
    _validate_inspection(conn, data)
    cur = conn.execute("""
        INSERT INTO inspections (type_id, date_performed, technician, report_number, result, defects,
            defects_deadline, defects_resolved, defects_resolved_date, next_due_override, expense_id, note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, _save_values(data))
    conn.commit()
    row = conn.execute(INSPECTION_SELECT + " WHERE i.id = ?", (cur.lastrowid,)).fetchone()
    return _enrich_inspection(conn, row)


@router.put("/inspections/{insp_id}")
def update_inspection(insp_id: int, data: InspectionModel, conn=Depends(db_dep)):
    if not conn.execute("SELECT id FROM inspections WHERE id = ?", (insp_id,)).fetchone():
        raise HTTPException(status_code=404, detail="Záznam revize nenalezen")
    _validate_inspection(conn, data)
    conn.execute("""
        UPDATE inspections SET type_id = ?, date_performed = ?, technician = ?, report_number = ?, result = ?,
            defects = ?, defects_deadline = ?, defects_resolved = ?, defects_resolved_date = ?,
            next_due_override = ?, expense_id = ?, note = ?
        WHERE id = ?
    """, _save_values(data) + (insp_id,))
    conn.commit()
    row = conn.execute(INSPECTION_SELECT + " WHERE i.id = ?", (insp_id,)).fetchone()
    return _enrich_inspection(conn, row)


@router.post("/inspections/{insp_id}/resolve-defects")
def resolve_defects(insp_id: int, req: ResolveDefects, conn=Depends(db_dep)):
    _parse_date(req.resolved_date, "Datum odstranění závad")
    row = conn.execute("SELECT * FROM inspections WHERE id = ?", (insp_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Záznam revize nenalezen")
    note = row["note"] or ""
    if req.note:
        note = (note + "\n" if note else "") + f"Odstranění závad ({req.resolved_date}): {req.note}"
    conn.execute("""
        UPDATE inspections SET defects_resolved = 1, defects_resolved_date = ?, note = ? WHERE id = ?
    """, (req.resolved_date, note, insp_id))
    conn.commit()
    row = conn.execute(INSPECTION_SELECT + " WHERE i.id = ?", (insp_id,)).fetchone()
    return _enrich_inspection(conn, row)


@router.delete("/inspections/{insp_id}")
def delete_inspection(insp_id: int, conn=Depends(db_dep)):
    delete_attachments_for(conn, "inspection", insp_id)
    conn.execute("DELETE FROM inspections WHERE id = ?", (insp_id,))
    conn.commit()
    return {"status": "ok"}
