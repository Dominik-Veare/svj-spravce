"""
Modul Automatické účetnictví pro SVJ (mikro účetní jednotka) – API endpointy.
Výpočet účetnictví (deník, hlavní kniha, výkazy, kontroly) je v balíčku services/accounting/.
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from database import db_dep, dict_from_row
from services.chairman import detach_expense
from services.accounting import build_accounting_data
from services.bank_rules import ALLOCATION_KEYS, default_allocation_key
from services.periods import load_prescriptions, prescription_for_month, representative_month

router = APIRouter(prefix="/api/accounting", tags=["Účetnictví"])


class ManualEntryModel(BaseModel):
    year: int
    date: str
    doc_number: Optional[str] = ""
    description: str = Field(min_length=1)
    debit_account: str = Field(min_length=3)
    credit_account: str = Field(min_length=3)
    amount: float = Field(gt=0)
    note: Optional[str] = ""


class OpeningBalanceModel(BaseModel):
    initial_bank_balance: float = 0.0
    initial_repair_fund: float = 0.0
    operations_start_date: Optional[str] = None


class ConvertEntryModel(BaseModel):
    origin_type: str  # 'payment' | 'expense' | 'manual' | 'opening' | 'prescription'
    origin_id: Optional[int] = None
    target_type: str  # 'payment' | 'expense' | 'manual' | 'opening' | 'prescription'
    year: Optional[int] = None  # None = aktuální rok
    date: Optional[str] = None
    amount: float = 0.0
    description: Optional[str] = ""
    note: Optional[str] = ""
    # Pole pro platbu vlastníka (payment) nebo předpis (prescription)
    apartment_id: Optional[int] = None
    month: Optional[int] = None
    payment_type: Optional[str] = "bank"
    variable_symbol: Optional[str] = ""
    monthly_amount: Optional[float] = None
    # Pole pro náklad / vratku (expense)
    category: Optional[str] = "repair_maintenance"
    category_name: Optional[str] = ""
    supplier: Optional[str] = ""
    invoice_number: Optional[str] = ""
    is_income: bool = False
    payer: Optional[str] = "svj_bank"
    chairman_reimbursed: int = 0
    reimbursement_date: Optional[str] = ""
    reimbursement_note: Optional[str] = ""
    allocation_key: Optional[str] = None  # None / "" = výchozí klíč kategorie
    # Pole pro ruční interní doklad (manual)
    doc_number: Optional[str] = ""
    debit_account: Optional[str] = "518"
    credit_account: Optional[str] = "221"
    # Pole pro počáteční stav (opening)
    initial_bank_balance: Optional[float] = None
    initial_repair_fund: Optional[float] = None
    operations_start_date: Optional[str] = None


@router.get("/{year}")
def get_accounting(year: int, period_mode: str = "to_date", conn=Depends(db_dep)):
    if period_mode not in ("to_date", "full_year"):
        period_mode = "to_date"
    return build_accounting_data(conn, year, period_mode=period_mode)


@router.post("/manual")
def create_manual_entry(entry: ManualEntryModel, conn=Depends(db_dep)):
    try:
        datetime.strptime(entry.date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="Neplatný formát data (očekáváno RRRR-MM-DD)")

    if entry.debit_account.strip() == entry.credit_account.strip():
        raise HTTPException(status_code=400, detail="Účet Má dáti (MD) a Dal (D) nemůže být stejný")

    cur = conn.execute("""
        INSERT INTO accounting_manual_entries (year, date, doc_number, description, debit_account, credit_account, amount, note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        entry.year,
        entry.date,
        (entry.doc_number or "").strip(),
        entry.description.strip(),
        entry.debit_account.strip(),
        entry.credit_account.strip(),
        round(float(entry.amount), 2),
        (entry.note or "").strip()
    ))
    conn.commit()
    row = conn.execute("SELECT * FROM accounting_manual_entries WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict_from_row(row)


@router.put("/manual/{entry_id}")
def update_manual_entry(entry_id: int, entry: ManualEntryModel, conn=Depends(db_dep)):
    try:
        datetime.strptime(entry.date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="Neplatný formát data (očekáváno RRRR-MM-DD)")

    if entry.debit_account.strip() == entry.credit_account.strip():
        raise HTTPException(status_code=400, detail="Účet Má dáti (MD) a Dal (D) nemůže být stejný")

    existing = conn.execute("SELECT * FROM accounting_manual_entries WHERE id = ?", (entry_id,)).fetchone()
    if not existing:
        raise HTTPException(status_code=404, detail="Interní doklad nebyl nalezen")

    conn.execute("""
        UPDATE accounting_manual_entries
        SET year = ?, date = ?, doc_number = ?, description = ?, debit_account = ?, credit_account = ?, amount = ?, note = ?
        WHERE id = ?
    """, (
        entry.year,
        entry.date,
        (entry.doc_number or "").strip(),
        entry.description.strip(),
        entry.debit_account.strip(),
        entry.credit_account.strip(),
        round(float(entry.amount), 2),
        (entry.note or "").strip(),
        entry_id
    ))
    conn.commit()
    row = conn.execute("SELECT * FROM accounting_manual_entries WHERE id = ?", (entry_id,)).fetchone()
    return dict_from_row(row)


@router.put("/opening-balance")
def update_opening_balance(payload: OpeningBalanceModel, conn=Depends(db_dep)):
    start_date = (payload.operations_start_date or "").strip()
    if start_date:
        try:
            dt = datetime.strptime(start_date, "%Y-%m-%d")
            conn.execute("""
                UPDATE svj_info
                SET initial_bank_balance = ?, initial_repair_fund = ?, operations_start_date = ?, operations_start_month = ?
                WHERE id = 1
            """, (
                round(float(payload.initial_bank_balance), 2),
                round(float(payload.initial_repair_fund), 2),
                start_date,
                dt.month
            ))
        except ValueError:
            raise HTTPException(status_code=400, detail="Neplatný formát data zahájení (očekáváno RRRR-MM-DD)")
    else:
        conn.execute("""
            UPDATE svj_info
            SET initial_bank_balance = ?, initial_repair_fund = ?
            WHERE id = 1
        """, (
            round(float(payload.initial_bank_balance), 2),
            round(float(payload.initial_repair_fund), 2)
        ))
    conn.commit()
    row = conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()
    return dict_from_row(row)


@router.delete("/manual/{entry_id}")
def delete_manual_entry(entry_id: int, conn=Depends(db_dep)):
    cur = conn.execute("DELETE FROM accounting_manual_entries WHERE id = ?", (entry_id,))
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Interní doklad nebyl nalezen")
    conn.commit()
    return {"status": "ok"}


@router.post("/convert-entry")
def convert_or_save_entry(payload: ConvertEntryModel, conn=Depends(db_dep)):
    """
    Uloží změny účetního případu nebo převede účetní případ mezi agendami
    (např. Náklad/Vratka <-> Platba vlastníka <-> Počáteční stav <-> Interní doklad),
    aby se okamžitě upravila celá účetní agenda a účty MD / D.
    """
    cur = conn.cursor()
    origin_type = (payload.origin_type or "").strip()
    target_type = (payload.target_type or "").strip()
    origin_id = payload.origin_id
    yr = int(payload.year or datetime.now().year)
    dt_str = (payload.date or (datetime.now().strftime("%Y-%m-%d") if yr == datetime.now().year else f"{yr}-01-01")).strip()
    amt_abs = round(abs(float(payload.amount or 0.0)), 2)

    # Pokud se mění typ agendy, nejprve odstraníme původní záznam z původní tabulky
    if origin_type != target_type and origin_id:
        if origin_type == "payment":
            cur.execute("DELETE FROM payments WHERE id = ?", (origin_id,))
        elif origin_type == "expense":
            detach_expense(cur, origin_id)
            cur.execute("DELETE FROM expenses WHERE id = ?", (origin_id,))
        elif origin_type == "manual":
            cur.execute("DELETE FROM accounting_manual_entries WHERE id = ?", (origin_id,))

    # 1. CÍLOVÁ AGENDA: PLATBA VLASTNÍKA (MD 221 / D 311)
    if target_type == "payment":
        if not payload.apartment_id or not payload.month:
            raise HTTPException(status_code=400, detail="Vyberte byt a měsíc.")
        apt_id, m = int(payload.apartment_id), int(payload.month)
        cur.execute(
            "DELETE FROM payment_ignored_months WHERE apartment_id = ? AND year = ? AND month = ?",
            (apt_id, yr, m)
        )
        if origin_type == "payment" and origin_id:
            cur.execute("""
                UPDATE payments
                SET apartment_id = ?, year = ?, month = ?, amount = ?, payment_date = ?,
                    payment_type = ?, variable_symbol = ?, note = ?
                WHERE id = ?
            """, (
                apt_id, yr, m, amt_abs, dt_str,
                payload.payment_type or "bank",
                payload.variable_symbol or "",
                payload.note or payload.description or "",
                origin_id
            ))
        else:
            cur.execute("""
                INSERT INTO payments (apartment_id, year, month, amount, payment_date, payment_type, variable_symbol, note)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                apt_id, yr, m, amt_abs, dt_str,
                payload.payment_type or "bank",
                payload.variable_symbol or "",
                payload.note or payload.description or ""
            ))

    # 2. CÍLOVÁ AGENDA: NÁKLAD / FAKTURA NEBO VRATKA NÁKLADU (MD 315,501,511,518,549 / D 221,325)
    elif target_type == "expense":
        cat = (payload.category or "repair_maintenance").strip()
        cat_name = (payload.category_name or "").strip()
        signed_amt = -amt_abs if payload.is_income else amt_abs
        # Klíč zvolený uživatelem má přednost; bez něj výchozí klíč kategorie
        alloc_key = (payload.allocation_key or "").strip()
        if alloc_key not in ALLOCATION_KEYS or not alloc_key:
            alloc_key = default_allocation_key(cat)

        payer = payload.payer or "svj_bank"
        reimb = int(payload.chairman_reimbursed or 0) if payer == "chairman" else 0
        reimb_date = (payload.reimbursement_date or dt_str) if reimb else ""
        reimb_note = (payload.reimbursement_note or "") if reimb else ""

        if origin_type == "expense" and origin_id:
            cur.execute("""
                UPDATE expenses
                SET year = ?, date = ?, category = ?, category_name = ?, supplier = ?,
                    invoice_number = ?, description = ?, amount = ?, payer = ?,
                    chairman_reimbursed = ?, reimbursement_date = ?, reimbursement_note = ?,
                    allocation_key = ?
                WHERE id = ?
            """, (
                yr, dt_str, cat, cat_name, payload.supplier or "",
                payload.invoice_number or "", payload.description or "Náklad SVJ",
                signed_amt, payer, reimb, reimb_date, reimb_note, alloc_key,
                origin_id
            ))
        else:
            cur.execute("""
                INSERT INTO expenses (
                    year, date, category, category_name, supplier, invoice_number,
                    description, amount, payer, chairman_reimbursed, reimbursement_date,
                    reimbursement_note, allocation_key
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                yr, dt_str, cat, cat_name, payload.supplier or "",
                payload.invoice_number or "", payload.description or "Náklad SVJ",
                signed_amt, payer, reimb, reimb_date, reimb_note, alloc_key
            ))

    # 3. CÍLOVÁ AGENDA: RUČNÍ INTERNÍ DOKLAD (VLASTNÍ VOLBA MD / D)
    elif target_type == "manual":
        d_acc = (payload.debit_account or "518").strip()
        c_acc = (payload.credit_account or "221").strip()
        if d_acc == c_acc:
            raise HTTPException(status_code=400, detail="Účet Má dáti (MD) a Dal (D) nemůže být stejný")
        if origin_type == "manual" and origin_id:
            cur.execute("""
                UPDATE accounting_manual_entries
                SET year = ?, date = ?, doc_number = ?, description = ?,
                    debit_account = ?, credit_account = ?, amount = ?, note = ?
                WHERE id = ?
            """, (
                yr, dt_str, (payload.doc_number or "").strip(),
                (payload.description or "Interní doklad").strip(),
                d_acc, c_acc, amt_abs, (payload.note or "").strip(),
                origin_id
            ))
        else:
            cur.execute("""
                INSERT INTO accounting_manual_entries (year, date, doc_number, description, debit_account, credit_account, amount, note)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                yr, dt_str, (payload.doc_number or "").strip(),
                (payload.description or "Interní doklad").strip(),
                d_acc, c_acc, amt_abs, (payload.note or "").strip()
            ))

    # 4. CÍLOVÁ AGENDA: POČÁTEČNÍ STAV ÚČTU A FONDU (MD 221 / D 961 a MD 961 / D 955)
    elif target_type == "opening":
        init_bank = round(float(payload.initial_bank_balance if payload.initial_bank_balance is not None else amt_abs), 2)
        init_rf = round(float(payload.initial_repair_fund if payload.initial_repair_fund is not None else init_bank), 2)
        start_dt = (payload.operations_start_date or dt_str).strip()
        try:
            parsed_dt = datetime.strptime(start_dt, "%Y-%m-%d")
            cur.execute("""
                UPDATE svj_info
                SET initial_bank_balance = ?, initial_repair_fund = ?, operations_start_date = ?, operations_start_month = ?
                WHERE id = 1
            """, (init_bank, init_rf, start_dt, parsed_dt.month))
        except ValueError:
            cur.execute("""
                UPDATE svj_info
                SET initial_bank_balance = ?, initial_repair_fund = ?
                WHERE id = 1
            """, (init_bank, init_rf))

    # 5. CÍLOVÁ AGENDA: PŘEDPIS ZÁLOH BYTU (MD 311 / D 955)
    elif target_type == "prescription":
        if not payload.apartment_id:
            raise HTTPException(status_code=400, detail="Vyberte byt.")
        apt_id = int(payload.apartment_id)
        m_amt = round(float(payload.monthly_amount if payload.monthly_amount is not None else amt_abs), 2)
        # Upravit předpis platný v daném měsíci (valid_from_month <= month), jinak vytvořit od ledna
        target_month = int(payload.month or representative_month(yr))
        existing_pr = prescription_for_month(load_prescriptions(conn, yr).get(apt_id), target_month)
        if existing_pr and existing_pr["id"]:  # předpis převzatý z loňska (id None) se nepřepisuje
            cur.execute("""
                UPDATE prescriptions
                SET repair_fund = ?, advance_electricity = 0, advance_water = 0,
                    advance_maintenance = 0, advance_other = 0
                WHERE id = ?
            """, (m_amt, existing_pr["id"]))
        else:
            cur.execute("""
                INSERT INTO prescriptions (apartment_id, year, repair_fund, advance_electricity, advance_water, advance_maintenance, advance_other, valid_from_month)
                VALUES (?, ?, ?, 0, 0, 0, 0, 1)
            """, (apt_id, yr, m_amt))

    conn.commit()
    return {"status": "ok", "target_type": target_type}
