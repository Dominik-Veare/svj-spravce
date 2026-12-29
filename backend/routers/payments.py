"""Platby vlastníků – měsíční matice, ruční zápis, rychlá platba, ignorované měsíce."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

from bank_accounts import primary_symbol
from database import db_dep, dict_from_row
from models import PaymentModel, IgnoreMonthInput, QuickPayInput
from services.payments import build_payment_matrix
from services.periods import load_prescriptions, parse_date, prescription_for_month, prescription_total

router = APIRouter(prefix="/api", tags=["Platby"])


@router.get("/payments/{year}")
def get_payments(year: int, conn=Depends(db_dep)):
    return build_payment_matrix(conn, year)


@router.post("/payments")
def create_payment(payment: PaymentModel, conn=Depends(db_dep)):
    cursor = conn.cursor()
    year, month = payment.year, payment.month
    if payment.settlement_year is not None:
        # Úhrada nedoplatku z vyúčtování: patří do roku a měsíce, kdy přišla na účet
        paid_on = parse_date(payment.payment_date)
        if not paid_on or paid_on.year <= payment.settlement_year or payment.amount <= 0:
            raise HTTPException(status_code=400, detail="Úhrada nedoplatku musí mít kladnou částku a datum po skončení vyúčtovaného roku")
        year, month = paid_on.year, paid_on.month
    else:
        # Pokud byl tento měsíc označen jako ignorovaný a uživatel do něj ručně zapisuje platbu, zrušíme ignorování
        cursor.execute(
            "DELETE FROM payment_ignored_months WHERE apartment_id = ? AND year = ? AND month = ?",
            (payment.apartment_id, year, month)
        )
    cursor.execute("""
    INSERT INTO payments (apartment_id, year, month, amount, payment_date, payment_type, variable_symbol, note, settlement_year)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        payment.apartment_id, year, month, payment.amount,
        payment.payment_date, payment.payment_type, payment.variable_symbol, payment.note, payment.settlement_year
    ))
    conn.commit()
    new_id = cursor.lastrowid
    res = conn.execute("SELECT * FROM payments WHERE id = ?", (new_id,)).fetchone()
    return dict_from_row(res)


@router.put("/payments/{payment_id}")
def update_payment(payment_id: int, payment: PaymentModel, conn=Depends(db_dep)):
    cursor = conn.cursor()
    existing = cursor.execute("SELECT id FROM payments WHERE id = ?", (payment_id,)).fetchone()
    if not existing:
        raise HTTPException(status_code=404, detail="Platba nebyla nalezena")
    cursor.execute("""
    UPDATE payments SET
        apartment_id = ?,
        year = ?,
        month = ?,
        amount = ?,
        payment_date = ?,
        payment_type = ?,
        variable_symbol = ?,
        note = ?
    WHERE id = ?
    """, (
        payment.apartment_id, payment.year, payment.month, payment.amount,
        payment.payment_date, payment.payment_type, payment.variable_symbol, payment.note,
        payment_id
    ))
    conn.commit()
    res = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
    return dict_from_row(res)


@router.post("/payments/ignore-month")
def set_ignore_month(data: IgnoreMonthInput, conn=Depends(db_dep)):
    """
    Nastaví nebo zruší ignorování konkrétního měsíce u daného bytu ("neřešit").
    Při ignorování nevzniká žádný závazek/předpis vůči bytu a vymaže se případná zapsaná platba v daném měsíci.
    """
    apt_id = int(data.apartment_id or 0)
    year = int(data.year or datetime.now().year)
    month = int(data.month or 1)
    ignored = bool(data.ignored)
    delete_existing = bool(data.delete_existing_payments)
    note = str(data.note or "")

    if not apt_id or month < 1 or month > 12:
        raise HTTPException(status_code=400, detail="Neplatný byt nebo měsíc")

    cursor = conn.cursor()
    if ignored:
        cursor.execute("""
        INSERT INTO payment_ignored_months (apartment_id, year, month, note)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(apartment_id, year, month) DO UPDATE SET note = excluded.note
        """, (apt_id, year, month, note))
        if delete_existing:
            cursor.execute(
                "DELETE FROM payments WHERE apartment_id = ? AND year = ? AND month = ? AND settlement_year IS NULL",
                (apt_id, year, month)
            )
    else:
        cursor.execute(
            "DELETE FROM payment_ignored_months WHERE apartment_id = ? AND year = ? AND month = ?",
            (apt_id, year, month)
        )
    conn.commit()
    return {"status": "ok", "apartment_id": apt_id, "year": year, "month": month, "ignored": ignored}


@router.post("/payments/quick-pay")
def quick_pay(data: QuickPayInput, conn=Depends(db_dep)):
    """Jedním klikem zaevidovat platbu podle platného měsíčního předpisu."""
    apt_id = data.apartment_id
    year = data.year or datetime.now().year
    month = data.month or datetime.now().month
    if not apt_id or not 1 <= month <= 12:
        raise HTTPException(status_code=400, detail="Neplatný byt nebo měsíc")
    payment_date = data.payment_date or datetime.now().strftime("%Y-%m-%d")

    # Předpis platný v daném měsíci (největší valid_from_month <= month)
    p = prescription_for_month(load_prescriptions(conn, year).get(apt_id), month)
    if not p:
        raise HTTPException(status_code=400, detail="Pro tento byt a měsíc není zadán předpis záloh")

    total = prescription_total(p)
    if total <= 0:
        raise HTTPException(status_code=400, detail="Předpis má nulovou částku")

    # Zjistit VS bytu
    apt = conn.execute("SELECT variable_symbol FROM apartments WHERE id = ?", (apt_id,)).fetchone()
    vs = primary_symbol(apt["variable_symbol"]) if apt else ""

    cursor = conn.cursor()
    cursor.execute(
        "DELETE FROM payment_ignored_months WHERE apartment_id = ? AND year = ? AND month = ?",
        (apt_id, year, month)
    )
    cursor.execute("""
    INSERT INTO payments (apartment_id, year, month, amount, payment_date, payment_type, variable_symbol, note)
    VALUES (?, ?, ?, ?, ?, 'bank', ?, 'Rychlá platba dle předpisu')
    """, (apt_id, year, month, total, payment_date, vs))
    conn.commit()
    return {"status": "ok", "amount": total}


@router.delete("/payments/{payment_id}")
def delete_payment(payment_id: int, conn=Depends(db_dep)):
    conn.execute("DELETE FROM payments WHERE id = ?", (payment_id,))
    conn.commit()
    return {"status": "ok"}
