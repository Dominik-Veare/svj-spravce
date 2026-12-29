"""Měsíční matice předpisů a plateb bytů."""
from bank_accounts import primary_symbol
from database import dict_from_row
from services.money import round2
from services.periods import (
    active_months, load_prescriptions, operations_start, payment_fund_part, period_info,
    prescription_for_month, prescription_parts, prescription_total, representative_month,
)


def build_payment_matrix(conn, year: int) -> dict:
    apts = conn.execute("SELECT * FROM apartments ORDER BY unit_number ASC").fetchall()
    payments_raw = conn.execute("SELECT * FROM payments WHERE year = ? ORDER BY payment_date ASC", (year,)).fetchall()
    presc = load_prescriptions(conn, year)
    ignored_rows = conn.execute("SELECT apartment_id, month, note FROM payment_ignored_months WHERE year = ?", (year,)).fetchall()
    ignored_set = {(int(r["apartment_id"]), int(r["month"])) for r in ignored_rows}

    # Období hospodaření (rok/měsíc zahájení z svj_info.operations_start_date – žádný napevno daný rok)
    start = operations_start(conn)
    active = set(active_months(start, year))
    period = period_info(start, year)
    rep_month = representative_month(year)

    matrix = []
    # Úhrady nedoplatků z vyúčtování nejsou platbou měsíčního předpisu → do matice nepatří
    all_payments = [dict_from_row(p) for p in payments_raw if p["settlement_year"] is None]
    settlement_payments = [dict_from_row(p) for p in payments_raw if p["settlement_year"] is not None]

    for a in apts:
        apt_id = a["id"]
        rows = presc.get(apt_id, [])
        rep = prescription_for_month(rows, rep_month) or (rows[0] if rows else None)
        monthly_prescribed = prescription_total(rep)
        apt_payments = [p for p in all_payments if p["apartment_id"] == apt_id]

        months_data = {}
        total_paid_year = 0.0
        total_prescribed_year = 0.0

        for m in range(1, 13):
            month_payments = [p for p in apt_payments if p["month"] == m]
            sum_month = round2(sum(p["amount"] for p in month_payments))
            total_paid_year += sum_month
            is_ignored = (apt_id, m) in ignored_set
            valid = prescription_for_month(rows, m)
            month_prescription = prescription_total(valid)

            # Stav měsíce: před zahájením vs ignorovaný vs aktivní
            if m not in active:
                status = "before_start"
                eff_prescribed = 0.0
                diff = sum_month
            elif is_ignored:
                status = "ignored"
                eff_prescribed = 0.0
                diff = sum_month
            else:
                eff_prescribed = month_prescription
                diff = round2(sum_month - eff_prescribed)
                status = "unpaid"
                if eff_prescribed == 0 and sum_month == 0:
                    status = "zero"
                elif sum_month >= eff_prescribed and eff_prescribed > 0:
                    status = "paid"
                elif sum_month > 0:
                    status = "partial"

            total_prescribed_year += eff_prescribed

            months_data[m] = {
                "month": m,
                "prescribed": eff_prescribed,
                "paid": sum_month,
                # Jen fond oprav (bez záloh na služby) – pro dluhy za roky s hotovým vyúčtováním
                "prescribed_fund": round2(prescription_parts(valid)[0]) if status not in ("before_start", "ignored") else 0.0,
                "paid_fund": round2(sum(payment_fund_part(p["amount"], valid) for p in month_payments)),
                "diff": diff,
                "status": status,
                "ignored": is_ignored,
                "prescription_valid_from_month": valid["valid_from_month"] if valid else None,
                "payment_records": month_payments
            }

        matrix.append({
            "apartment_id": apt_id,
            "unit_number": a["unit_number"],
            "designation": a["designation"],
            "owner_name": a["owner_name"],
            "owner_bank_account": a["owner_bank_account"],
            "variable_symbol": primary_symbol(a["variable_symbol"]),
            "monthly_prescribed": monthly_prescribed,
            "prescription_carried_from_year": rep.get("carried_from_year") if rep else None,
            "prescription_history": [
                {"id": r["id"], "valid_from_month": r["valid_from_month"], "total_monthly": prescription_total(r),
                 "carried_from_year": r["carried_from_year"]}
                for r in rows
            ],
            "total_prescribed_year": round2(total_prescribed_year),
            "total_paid_year": round2(total_paid_year),
            "year_balance": round2(total_paid_year - total_prescribed_year),
            "months": months_data
        })

    return {
        "year": year,
        **period,
        "matrix": matrix,
        "payments": all_payments,
        "settlement_payments": settlement_payments
    }
