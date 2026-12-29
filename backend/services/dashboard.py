"""Data hlavního přehledu (dashboardu)."""
from datetime import datetime

from database import dict_from_row
from routers import inspections as inspections_router
from services.balances import bank_balance, repair_fund_breakdown
from services.money import round2
from services.periods import (
    active_months, load_prescriptions, operations_start, prescription_for_month, prescription_total,
)


def build_dashboard(conn) -> dict:
    current_year = datetime.now().year
    current_month = datetime.now().month

    svj = conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()
    apartments = conn.execute("SELECT * FROM apartments ORDER BY unit_number ASC").fetchall()

    # Předpisy platné v aktuálním měsíci (valid_from_month) a období hospodaření
    start = operations_start(conn)
    presc = load_prescriptions(conn, current_year)
    before_start = current_month not in active_months(start, current_year)

    # Platby pro aktuální měsíc a ignorované měsíce
    month_payments = conn.execute("SELECT * FROM payments WHERE year = ? AND month = ? AND settlement_year IS NULL", (current_year, current_month)).fetchall()
    ignored_current = {
        int(r["apartment_id"])
        for r in conn.execute("SELECT apartment_id FROM payment_ignored_months WHERE year = ? AND month = ?", (current_year, current_month)).fetchall()
    }

    current_month_apartments = []
    for apt in apartments:
        apt_id = apt["id"]
        is_ignored = apt_id in ignored_current
        valid = prescription_for_month(presc.get(apt_id), current_month)
        prescribed = 0.0 if (is_ignored or before_start) else prescription_total(valid)
        paid = round2(sum(p["amount"] for p in month_payments if p["apartment_id"] == apt_id))

        status = "unpaid"
        if is_ignored:
            status = "ignored"
        elif before_start:
            status = "before_start"
        elif prescribed == 0 and paid == 0:
            status = "zero"
        elif paid >= prescribed and prescribed > 0:
            status = "paid"
        elif paid > 0:
            status = "partial"

        current_month_apartments.append({
            "apartment_id": apt_id,
            "unit_number": apt["unit_number"],
            "designation": apt["designation"],
            "owner_name": apt["owner_name"],
            "prescribed": prescribed,
            "paid": paid,
            "diff": round2(paid - prescribed),
            "status": status,
            "prescription_valid_from_month": valid["valid_from_month"] if valid else None,
        })

    # Výdaje předsedy neproplacené
    unreimbursed_expenses = conn.execute(
        "SELECT * FROM expenses WHERE payer = 'chairman' AND chairman_reimbursed = 0 ORDER BY date DESC"
    ).fetchall()
    unreimbursed_total = sum(e["amount"] for e in unreimbursed_expenses)

    # Celkové příjmy a výdaje za aktuální rok
    year_payments = conn.execute("SELECT SUM(amount) as s FROM payments WHERE year = ?", (current_year,)).fetchone()
    year_expenses = conn.execute("SELECT SUM(amount) as s FROM expenses WHERE year = ?", (current_year,)).fetchone()

    total_income_ytd = year_payments["s"] or 0.0
    total_expenses_ytd = year_expenses["s"] or 0.0

    # Fond oprav a zůstatek bankovního účtu – jediný zdroj pravdy (services/balances.py)
    rf = repair_fund_breakdown(conn, current_year)
    current_bank_balance = bank_balance(conn, as_of_year=current_year)

    # Stav revizí (semafor)
    insp = inspections_router.build_overview(conn)
    inspections_summary = {
        "level": insp["level"],
        "counts": insp["counts"],
        "open_defects": insp["open_defects"],
        "overdue_defects": insp["overdue_defects"],
        "urgent": [
            {"name": it["type"]["name"], "status": it["status"], "next_due": it["next_due"], "days_left": it["days_left"]}
            for it in insp["items"] if it["status"] in ("overdue", "missing", "soon")
        ][:5],
    }

    return {
        "current_year": current_year,
        "current_month": current_month,
        "svj": dict_from_row(svj),
        "current_month_apartments": current_month_apartments,
        "unreimbursed_expenses": [dict_from_row(e) for e in unreimbursed_expenses],
        "unreimbursed_total": round2(unreimbursed_total),
        "total_income_ytd": round2(total_income_ytd),
        "total_expenses_ytd": round2(total_expenses_ytd),
        "bank_balance": current_bank_balance,
        "estimated_repair_fund": rf["balance"],
        "repair_fund_balance": rf["balance"],
        "repair_fund_breakdown": rf,
        "operations_start": start,
        "inspections": inspections_summary
    }
