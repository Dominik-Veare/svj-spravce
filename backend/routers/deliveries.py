"""Evidence doručení ročního vyúčtování vlastníkům (po bytech a letech).

Od data doručení běží lhůta 4 měsíců pro vrácení přeplatku / úhradu nedoplatku
(§ 7 odst. 3 zák. č. 67/2013 Sb.) – vyúčtování ji počítá u každého bytu zvlášť
(services/settlement.py). Na jeden byt a rok připadá nejvýše jeden záznam.
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from database import db_dep, dict_from_row
from services.periods import parse_date
from services.settlement import DELIVERY_METHODS

router = APIRouter(prefix="/api", tags=["Doručení vyúčtování"])


class DeliveryInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    apartment_id: Optional[int] = None
    year: Optional[int] = None
    delivered_date: str
    method: str = "osobne"
    note: Optional[str] = ""


def _validate(data: DeliveryInput):
    d = parse_date(data.delivered_date)
    if not d:
        raise HTTPException(status_code=400, detail="Datum doručení musí být ve tvaru RRRR-MM-DD.")
    if data.method not in DELIVERY_METHODS:
        raise HTTPException(
            status_code=400,
            detail=f"Neznámý způsob doručení „{data.method}“ (povoleno: {', '.join(DELIVERY_METHODS)}).",
        )
    return d.isoformat()


def _get(conn, delivery_id: int):
    row = conn.execute("SELECT * FROM settlement_deliveries WHERE id = ?", (delivery_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Záznam o doručení nebyl nalezen.")
    return row


@router.get("/settlement-deliveries/{year}")
def deliveries_overview(year: int, conn=Depends(db_dep)):
    """Přehled stavu doručení za rok: všechny byty + případný záznam o doručení."""
    apts = conn.execute(
        "SELECT id, unit_number, owner_name, owner_email FROM apartments ORDER BY unit_number ASC"
    ).fetchall()
    rows = conn.execute("SELECT * FROM settlement_deliveries WHERE year = ?", (year,)).fetchall()
    by_apt = {int(r["apartment_id"]): dict_from_row(r) for r in rows}
    items = [{
        "apartment_id": a["id"],
        "unit_number": a["unit_number"],
        "owner_name": a["owner_name"],
        "owner_email": a["owner_email"],
        "delivery": by_apt.get(a["id"]),
    } for a in apts]
    delivered = sum(1 for i in items if i["delivery"])
    return {"year": year, "delivered": delivered, "total": len(items),
            "methods": DELIVERY_METHODS, "items": items}


@router.post("/settlement-deliveries")
def upsert_delivery(data: DeliveryInput, conn=Depends(db_dep)):
    """Zaznamená doručení. Pokud už pro byt a rok záznam existuje, přepíše ho."""
    if not data.apartment_id or not data.year:
        raise HTTPException(status_code=400, detail="Chybí byt nebo rok.")
    if not conn.execute("SELECT 1 FROM apartments WHERE id = ?", (data.apartment_id,)).fetchone():
        raise HTTPException(status_code=404, detail="Byt nebyl nalezen.")
    delivered = _validate(data)
    conn.execute("""
        INSERT INTO settlement_deliveries (apartment_id, year, delivered_date, method, note)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(apartment_id, year) DO UPDATE SET
            delivered_date = excluded.delivered_date, method = excluded.method, note = excluded.note
    """, (data.apartment_id, data.year, delivered, data.method, data.note or ""))
    conn.commit()
    row = conn.execute(
        "SELECT * FROM settlement_deliveries WHERE apartment_id = ? AND year = ?", (data.apartment_id, data.year)
    ).fetchone()
    return dict_from_row(row)


@router.put("/settlement-deliveries/{delivery_id}")
def update_delivery(delivery_id: int, data: DeliveryInput, conn=Depends(db_dep)):
    _get(conn, delivery_id)
    delivered = _validate(data)
    conn.execute(
        "UPDATE settlement_deliveries SET delivered_date = ?, method = ?, note = ? WHERE id = ?",
        (delivered, data.method, data.note or "", delivery_id),
    )
    conn.commit()
    return dict_from_row(_get(conn, delivery_id))


@router.delete("/settlement-deliveries/{delivery_id}")
def delete_delivery(delivery_id: int, conn=Depends(db_dep)):
    _get(conn, delivery_id)
    conn.execute("DELETE FROM settlement_deliveries WHERE id = ?", (delivery_id,))
    conn.commit()
    return {"status": "ok"}
