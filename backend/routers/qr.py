"""QR Platba (SPAYD) – měsíční předpis bytu, nedoplatek z vyúčtování a obecná částka.

Každý endpoint vrací JSON {spayd, svg, iban, amount, vs, message, …}; s `?format=svg`
vrátí přímo obrázek image/svg+xml. Chybějící / neplatný účet SVJ, nulová částka apod.
→ HTTP 400 se srozumitelnou zprávou (nikdy 500).
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from services.periods import (
    active_months, load_prescriptions, operations_start, prescription_for_month, prescription_total,
)
from services.qr import QrPaymentError, build_spayd, czech_account_to_iban, format_iban, qr_svg
from services.settlement import calculate_settlement
from bank_accounts import primary_symbol
from database import db_dep

router = APIRouter(prefix="/api/qr", tags=["QR platba"])


def _apartment(conn, apartment_id: int):
    apt = conn.execute("SELECT * FROM apartments WHERE id = ?", (apartment_id,)).fetchone()
    if not apt:
        raise HTTPException(status_code=404, detail="Byt nebyl nalezen.")
    return apt


def _svj(conn):
    svj = conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()
    account = (svj["bank_account"] if svj else "") or ""
    if not account.strip():
        raise HTTPException(
            status_code=400,
            detail="Účet SVJ není vyplněný – doplňte ho v Nastavení (údaje o SVJ), jinak nelze QR platbu vytvořit.",
        )
    return svj


def _respond(conn, apt, amount, message: str, fmt: Optional[str], due_date: Optional[str] = None, extra=None):
    svj = _svj(conn)
    vs = primary_symbol(apt["variable_symbol"])
    try:
        czech_account_to_iban(svj["bank_account"])
    except QrPaymentError as e:
        raise HTTPException(status_code=400, detail=f"Účet SVJ v Nastavení je neplatný: {e}")
    try:
        p = build_spayd(svj["bank_account"], amount, vs=vs, message=message,
                        recipient=svj["name"] or "", due_date=due_date)
    except QrPaymentError as e:
        raise HTTPException(status_code=400, detail=str(e))
    svg = qr_svg(p["spayd"])
    if fmt == "svg":
        return Response(content=svg, media_type="image/svg+xml")
    warnings = []
    if not p["vs"]:
        warnings.append(f"Byt č. {apt['unit_number']} nemá variabilní symbol – platbu nepůjde spárovat automaticky.")
    return {
        **p,
        "svg": svg,
        "account": svj["bank_account"],
        "iban_formatted": format_iban(p["iban"]),
        "recipient": svj["name"] or "",
        "due_date": due_date,
        "apartment": {"id": apt["id"], "unit_number": apt["unit_number"], "owner_name": apt["owner_name"],
                      "owner_email": apt["owner_email"]},
        "warnings": warnings,
        **(extra or {}),
    }


@router.get("/prescription/{apartment_id}/{year}/{month}")
def qr_prescription(apartment_id: int, year: int, month: int, format: Optional[str] = None, conn=Depends(db_dep)):
    """QR pro měsíční předpis bytu (částka = předpis platný v daném měsíci)."""
    if not 1 <= month <= 12:
        raise HTTPException(status_code=400, detail="Měsíc musí být 1–12.")
    apt = _apartment(conn, apartment_id)
    if month not in active_months(operations_start(conn), year):
        raise HTTPException(status_code=400, detail=f"{month}/{year} je před zahájením hospodaření SVJ – předpis neexistuje.")
    if conn.execute("SELECT 1 FROM payment_ignored_months WHERE apartment_id = ? AND year = ? AND month = ?",
                    (apartment_id, year, month)).fetchone():
        raise HTTPException(status_code=400, detail=f"Měsíc {month}/{year} je u bytu č. {apt['unit_number']} ignorovaný – předpis se neplatí.")
    valid = prescription_for_month(load_prescriptions(conn, year).get(apartment_id), month)
    amount = prescription_total(valid)
    if amount <= 0:
        raise HTTPException(status_code=400, detail=f"Byt č. {apt['unit_number']} nemá na {month:02d}/{year} žádný předpis.")
    msg = f"Příspěvek byt {apt['unit_number']} {month:02d}/{year}"
    return _respond(conn, apt, amount, msg, format, extra={"year": year, "month": month, "kind": "prescription"})


@router.get("/settlement/{year}/{apartment_id}")
def qr_settlement(year: int, apartment_id: int, delivery_date: Optional[str] = None,
                  format: Optional[str] = None, conn=Depends(db_dep)):
    """QR pro úhradu nedoplatku z ročního vyúčtování (splatnost = lhůta z vyúčtování)."""
    apt = _apartment(conn, apartment_id)
    data = calculate_settlement(conn, year, delivery_date=delivery_date)
    s = next((x for x in data["settlements"] if x["apartment_id"] == apartment_id), None)
    if not s or s["result_status"] != "deficit":
        raise HTTPException(status_code=400, detail=f"Byt č. {apt['unit_number']} nemá za rok {year} nedoplatek – QR k úhradě není potřeba.")
    amount = s["deficit_outstanding"]
    if amount <= 0:
        raise HTTPException(status_code=400, detail=f"Nedoplatek bytu č. {apt['unit_number']} za rok {year} je už uhrazený.")
    msg = f"Nedoplatek vyúčtování {year} byt {apt['unit_number']}"
    return _respond(conn, apt, amount, msg, format, due_date=s.get("refund_due_date"),
                    extra={"year": year, "kind": "settlement"})


@router.get("/payment")
def qr_payment(apartment_id: int, amount: float, message: Optional[str] = None,
               format: Optional[str] = None, conn=Depends(db_dep)):
    """Obecný QR pro zadanou částku a byt (VS bytu, účet SVJ)."""
    apt = _apartment(conn, apartment_id)
    msg = (message or "").strip() or f"Platba byt {apt['unit_number']}"
    return _respond(conn, apt, amount, msg, format, extra={"kind": "custom"})
