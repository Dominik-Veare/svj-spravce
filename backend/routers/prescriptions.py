"""Měsíční předpisy záloh / příspěvků bytů (s platností od měsíce).

Pro byt a rok může existovat více předpisů s různým `valid_from_month`.
Předpis pro měsíc m = záznam s největším valid_from_month <= m.
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from database import db_dep, dict_from_row
from models import PrescriptionModel, SimplePrescriptionInput
from services.periods import (
    PRESCRIPTION_SERVICE_FIELDS, load_prescriptions, prescription_for_month, representative_month,
)

router = APIRouter(prefix="/api", tags=["Předpisy"])

_FIELDS = ("repair_fund",) + PRESCRIPTION_SERVICE_FIELDS


def _with_totals(d: dict) -> dict:
    d["total_monthly"] = round(sum(float(d.get(f) or 0.0) for f in _FIELDS), 2)
    d["services_monthly"] = round(sum(float(d.get(f) or 0.0) for f in PRESCRIPTION_SERVICE_FIELDS), 2)
    return d


def _target_valid_from(conn, apartment_id: int, year: int, valid_from_month: Optional[int]) -> int:
    """Bez zadaného valid_from_month se upraví předpis, který GET vrací jako aktuální
    (zpětná kompatibilita se stávajícím frontendem); pokud žádný není, vznikne od ledna."""
    if valid_from_month:
        return int(valid_from_month)
    rows = load_prescriptions(conn, year).get(apartment_id, [])
    current = prescription_for_month(rows, representative_month(year)) or (rows[0] if rows else None)
    return current["valid_from_month"] if current else 1


def _upsert(conn, apartment_id: int, year: int, valid_from_month: int, values: dict):
    conn.execute(f"""
    INSERT INTO prescriptions (apartment_id, year, valid_from_month, {', '.join(_FIELDS)})
    VALUES (?, ?, ?, {', '.join('?' for _ in _FIELDS)})
    ON CONFLICT(apartment_id, year, valid_from_month) DO UPDATE SET
        {', '.join(f'{f} = excluded.{f}' for f in _FIELDS)}
    """, (apartment_id, year, valid_from_month, *[float(values.get(f) or 0.0) for f in _FIELDS]))


@router.get("/prescriptions/{year}")
def get_prescriptions(year: int, conn=Depends(db_dep)):
    """Tvar odpovědi jako dříve (jedna položka na byt = předpis platný v „aktuálním“ měsíci:
    v běžném roce aktuální měsíc, jinak leden; když v něm žádný neplatí, první předpis roku)
    + nová pole `valid_from_month` a `history` (všechny změny předpisu v roce)."""
    apts = conn.execute("SELECT id, unit_number, designation, owner_name, area_sqm FROM apartments ORDER BY unit_number ASC").fetchall()
    presc = load_prescriptions(conn, year)
    rep_month = representative_month(year)

    result = []
    for apt in apts:
        rows = presc.get(apt["id"], [])
        p = prescription_for_month(rows, rep_month) or (rows[0] if rows else None)
        item = {
            "apartment_id": apt["id"],
            "unit_number": apt["unit_number"],
            "designation": apt["designation"],
            "owner_name": apt["owner_name"],
            "area_sqm": apt["area_sqm"],
            "year": year,
            "repair_fund": 0.0,
            "advance_electricity": 0.0,
            "advance_water": 0.0,
            "advance_maintenance": 0.0,
            "advance_other": 0.0,
            "valid_from_month": 1,
            "carried_from_year": None,
            "total_monthly": 0.0
        }
        if p:
            item.update(p)
        _with_totals(item)
        item["shown_for_month"] = rep_month
        item["history"] = [_with_totals(dict(r)) for r in rows]
        result.append(item)

    return result


@router.post("/prescriptions")
def set_prescription(p: PrescriptionModel, conn=Depends(db_dep)):
    vfm = _target_valid_from(conn, p.apartment_id, p.year, p.valid_from_month)
    _upsert(conn, p.apartment_id, p.year, vfm, p.model_dump())
    conn.commit()
    return {"status": "ok", "valid_from_month": vfm}


@router.post("/prescriptions/simple")
def set_simple_prescription(payload: SimplePrescriptionInput, conn=Depends(db_dep)):
    apt_id = payload.apartment_id
    if not apt_id:
        raise HTTPException(status_code=400, detail="Chybí byt")
    year = payload.year or datetime.now().year
    if payload.valid_from_month is not None and not 1 <= payload.valid_from_month <= 12:
        raise HTTPException(status_code=400, detail="valid_from_month musí být 1–12")
    monthly_amount = float(payload.monthly_amount)
    vfm = _target_valid_from(conn, apt_id, year, payload.valid_from_month)
    _upsert(conn, apt_id, year, vfm, {"repair_fund": monthly_amount})
    conn.commit()
    return {"status": "ok", "apartment_id": apt_id, "monthly_amount": monthly_amount, "valid_from_month": vfm}


@router.delete("/prescriptions/{prescription_id}")
def delete_prescription(prescription_id: int, conn=Depends(db_dep)):
    """Smaže jednu změnu předpisu (záznam historie)."""
    cur = conn.execute("DELETE FROM prescriptions WHERE id = ?", (prescription_id,))
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Předpis nebyl nalezen")
    conn.commit()
    return {"status": "ok"}
