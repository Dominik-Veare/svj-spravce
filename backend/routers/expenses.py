"""Náklady, výdaje SVJ a výdaje předsedy."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from database import db_dep, dict_from_row
from models import ExpenseIdsInput, ExpenseModel, OverpaymentInput, ReimburseExpense
from services import chairman
from services.bank_rules import default_allocation_key
from services.obligations import chairman_spending_limit, is_over_chairman_limit

router = APIRouter(prefix="/api", tags=["Výdaje"])


@router.get("/expenses")
def get_expenses(year: Optional[int] = None, conn=Depends(db_dep)):
    if year and year > 0:
        rows = conn.execute("SELECT * FROM expenses WHERE year = ? ORDER BY date DESC, id DESC", (year,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM expenses ORDER BY date DESC, id DESC").fetchall()

    result = [dict_from_row(r) for r in rows]
    # Limit samostatného rozhodování předsedy – bankovní poplatky se nezapočítávají
    limit = chairman_spending_limit(conn)
    for r in result:
        r["over_chairman_limit"] = is_over_chairman_limit(r, limit)

    # Náklady správy vedené jako služby dle plochy (dřívější výchozí klíč importu z banky)
    for r in result:
        r["suggest_repair_fund"] = (r["allocation_key"] == "area_sqm"
                                    and default_allocation_key(r["category"]) == "repair_fund")

    # Převody předsedovi: přeplatky proplacení a náklady, které zřejmě šly přes předsedu
    svj = conn.execute("SELECT chairman_name FROM svj_info WHERE id = 1").fetchone()
    links = chairman.linked_entries(conn)
    for r in result:
        link = links.get(r["id"], {"overpaid": 0.0, "returned": 0.0})
        r["overpaid"], r["overpaid_returned"] = link["overpaid"], link["returned"]
        r["maybe_via_chairman"] = (r["payer"] == "svj_bank" and r["amount"] > 0
                                   and r["category"] not in chairman.DIRECT_CATEGORIES)
        r["names_chairman"] = r["maybe_via_chairman"] and chairman.name_in_text(svj["chairman_name"] or "", r["description"])

    # Souhrny
    total_amount = sum(r["amount"] for r in result)
    total_electricity = sum(r["amount"] for r in result if r["category"] == "electricity")
    total_water = sum(r["amount"] for r in result if r["category"] == "water")
    total_chairman = sum(r["amount"] for r in result if r["payer"] == "chairman")
    total_chairman_unpaid = sum(r["amount"] for r in result if r["payer"] == "chairman" and not r["chairman_reimbursed"])

    return {
        "expenses": result,
        "summary": {
            "total_amount": round(total_amount, 2),
            "electricity": round(total_electricity, 2),
            "water": round(total_water, 2),
            "chairman_total": round(total_chairman, 2),
            "chairman_unpaid": round(total_chairman_unpaid, 2),
            "chairman_overpaid": chairman.open_balance(conn),
            "chairman_limit": limit,
            "over_chairman_limit_count": sum(1 for r in result if r["over_chairman_limit"]),
        }
    }


@router.post("/expenses")
def create_expense(expense: ExpenseModel, conn=Depends(db_dep)):
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO expenses (
        year, date, category, category_name, supplier, invoice_number,
        description, amount, payer, chairman_reimbursed, reimbursement_date,
        reimbursement_note, allocation_key
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        expense.year, expense.date, expense.category, expense.category_name,
        expense.supplier, expense.invoice_number, expense.description,
        expense.amount, expense.payer, expense.chairman_reimbursed,
        expense.reimbursement_date, expense.reimbursement_note, expense.allocation_key
    ))
    conn.commit()
    new_id = cursor.lastrowid
    row = conn.execute("SELECT * FROM expenses WHERE id = ?", (new_id,)).fetchone()
    return dict_from_row(row)


@router.post("/expenses/move-to-repair-fund")
def move_to_repair_fund(payload: ExpenseIdsInput, conn=Depends(db_dep)):
    """Změní klíč vybraných nákladů z „dle plochy“ na „z fondu oprav“."""
    changed = 0
    for expense_id in payload.ids:
        changed += conn.execute(
            "UPDATE expenses SET allocation_key = 'repair_fund' WHERE id = ? AND allocation_key = 'area_sqm'",
            (expense_id,)).rowcount
    conn.commit()
    return {"status": "ok", "changed": changed}


@router.post("/expenses/mark-via-chairman")
def mark_via_chairman(payload: ExpenseIdsInput, conn=Depends(db_dep)):
    """Vybrané náklady placené z účtu SVJ převede na výdaje předsedy, které mu SVJ týž den proplatilo."""
    changed = chairman.mark_paid_via_chairman(conn, payload.ids)
    conn.commit()
    return {"status": "ok", "changed": changed}


@router.post("/expenses/{expense_id}/overpayment")
def record_overpayment(expense_id: int, payload: OverpaymentInput, conn=Depends(db_dep)):
    """Předsedovi bylo proplaceno víc, než byl náklad; případně i vratka rozdílu na účet SVJ."""
    try:
        over = chairman.set_overpayment(conn, expense_id, payload.actual_cost, payload.transferred, payload.transfer_date or "")
        if payload.returned_date and over > 0:
            rest = round(over - chairman.linked_entries(conn).get(expense_id, {}).get("returned", 0.0), 2)
            if rest > 0:
                chairman.add_return(conn, payload.returned_date, rest, expense_id)
    except chairman.ChairmanError as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    conn.commit()
    return {"status": "ok", "overpaid": over}


@router.put("/expenses/{expense_id}")
def update_expense(expense_id: int, expense: ExpenseModel, conn=Depends(db_dep)):
    cursor = conn.cursor()
    cursor.execute("""
    UPDATE expenses SET
        year = ?, date = ?, category = ?, category_name = ?, supplier = ?,
        invoice_number = ?, description = ?, amount = ?, payer = ?,
        chairman_reimbursed = ?, reimbursement_date = ?, reimbursement_note = ?,
        allocation_key = ?
    WHERE id = ?
    """, (
        expense.year, expense.date, expense.category, expense.category_name,
        expense.supplier, expense.invoice_number, expense.description,
        expense.amount, expense.payer, expense.chairman_reimbursed,
        expense.reimbursement_date, expense.reimbursement_note,
        expense.allocation_key, expense_id
    ))
    conn.commit()
    row = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Výdaj nenalezen")
    return dict_from_row(row)


@router.delete("/expenses/{expense_id}")
def delete_expense(expense_id: int, conn=Depends(db_dep)):
    chairman.detach_expense(conn, expense_id)
    conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
    conn.commit()
    return {"status": "ok"}


@router.post("/expenses/{expense_id}/reimburse")
def reimburse_chairman_expense(expense_id: int, req: ReimburseExpense, conn=Depends(db_dep)):
    cursor = conn.cursor()
    cursor.execute("""
    UPDATE expenses SET
        chairman_reimbursed = 1,
        reimbursement_date = ?,
        reimbursement_note = ?
    WHERE id = ? AND payer = 'chairman'
    """, (req.reimbursement_date, req.reimbursement_note, expense_id))
    conn.commit()
    row = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Výdaj předsedy nenalezen")
    return dict_from_row(row)
