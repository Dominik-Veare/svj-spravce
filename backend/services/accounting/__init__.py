"""Automatické podvojné účetnictví SVJ (mikro účetní jednotka) v minimálním zákonném rozsahu
dle zákona č. 563/1991 Sb. a vyhlášky č. 504/2002 Sb.

Moduly:
  chart.py      – účtová osnova a klasifikace nákladů na účty,
  opening.py    – počáteční stavy (převod z předchozího roku),
  journal.py    – účetní deník (předpisy, platby, náklady, ruční doklady),
  closing.py    – roční vypořádání záloh (314 do nákladů, 324 po bytech),
  ledger.py     – hlavní kniha / obratová předvaha a analytika 311 po bytech,
  statements.py – výkaz zisku a ztráty, rozvaha, příloha,
  checks.py     – kontrolní vazby a srovnání s services/balances.py.
"""
from datetime import datetime
from typing import Any, Dict, Optional

from database import dict_from_row
from services.balances import REIMBURSEMENT_YEAR_SQL
from services.money import round2
from services.periods import load_prescriptions, operations_start, period_info

from .chart import ACCOUNT_MAP, CHART_OF_ACCOUNTS, MONTH_NAMES_CS, classify_expense_account
from .checks import build_checks, reconciliation
from .closing import post_advance_clearing, post_services_settlement
from .journal import Journal, post_expenses, post_manual_entries, post_payments, post_prescriptions, post_reimbursements
from .ledger import apartments_analytics, build_ledger
from .opening import post_opening_balances
from .statements import annex, balance_sheet, income_statement

__all__ = [
    "ACCOUNT_MAP", "CHART_OF_ACCOUNTS", "MONTH_NAMES_CS", "build_accounting_data", "classify_expense_account",
]


def _active_months(year: int, start_year: int, start_month: int, payments, period_mode: str):
    """Měsíce, za které se předepisují zálohy. Vrací (end_month, active_months)."""
    now = datetime.now()
    max_paid_month = max((int(p["month"]) for p in payments), default=start_month)

    if period_mode == "full_year" or year < now.year:
        end_month = 12
    elif year > now.year:
        end_month = max_paid_month if payments else 0
    else:
        # V běžícím roce předepisujeme měsíce do aktuálního měsíce (nebo nejvyššího zaplaceného)
        end_month = min(12, max(now.month, max_paid_month))

    active_months = list(range(start_month, end_month + 1)) if end_month >= start_month else []
    return end_month, active_months


def year_books(conn, year: int, period_mode: str, svj: dict, apartments, ops_start: Dict[str, Any],
               previous: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Účetní knihy jednoho roku: deník, hlavní kniha a analytika 311 po bytech.
    `previous` = knihy předchozího roku, ze kterých se převezmou počáteční stavy (None = rok zahájení)."""
    from services.settlement import carried_over_balances, surplus_settings, year_core  # lazy import kvůli cyklickým importům

    apt_by_id = {a["id"]: a for a in apartments}

    # Předpisy s platností od měsíce (valid_from_month) – pro každý měsíc platný záznam
    presc_rows_by_apt = load_prescriptions(conn, year)

    def rows(sql, *params):
        return [dict_from_row(r) for r in conn.execute(sql, params).fetchall()]

    payments = rows("SELECT * FROM payments WHERE year = ? ORDER BY payment_date ASC, id ASC", year)
    expenses = rows("SELECT * FROM expenses WHERE year = ? ORDER BY date ASC, id ASC", year)
    manual_entries = rows("SELECT * FROM accounting_manual_entries WHERE year = ? ORDER BY date ASC, id ASC", year)
    reimbursed = rows(f"""
        SELECT * FROM expenses
        WHERE payer = 'chairman' AND chairman_reimbursed = 1 AND amount > 0
          AND year >= ? AND {REIMBURSEMENT_YEAR_SQL} = ?
        ORDER BY COALESCE(NULLIF(reimbursement_date, ''), date), id
    """, min(ops_start["year"], year), year)
    ignored_months_set = {
        (int(r["apartment_id"]), int(r["month"]))
        for r in rows("SELECT apartment_id, month FROM payment_ignored_months WHERE year = ?", year)
    }

    # Určení aktivních měsíců pro předpisy (rok/měsíc zahájení ze svj_info, žádný napevno daný rok)
    start_year = ops_start["year"]
    _period = period_info(ops_start, year)
    start_month = 13 if year < start_year else _period["operations_start_month"]
    start_date = _period["operations_start_date"]
    end_month, active_months = _active_months(
        year, start_year, start_month, [p for p in payments if p["settlement_year"] is None], period_mode)

    # Rozúčtování nákladů služeb – stejná pravidla jako vyúčtování
    core = year_core(conn, year, ops_start)

    journal = Journal(apt_by_id)
    post_opening_balances(journal, svj, year, start_date, previous)
    prescribed_by_apt, prescribed_rf_total, prescribed_services = post_prescriptions(
        journal, year, apartments, presc_rows_by_apt, active_months, ignored_months_set,
        start_year, start_month, start_date,
    )
    paid_by_apt = post_payments(journal, year, apartments, apt_by_id, payments)
    services_cost_vs_324 = post_expenses(journal, year, expenses, core)
    post_reimbursements(journal, year, reimbursed)
    post_manual_entries(journal, year, manual_entries)

    # Roční vypořádání záloh – jen za celý rok; v průběžném pohledu zůstávají zálohy na 314 a 324
    settlement_by_apt: Dict[int, float] = {}
    services_credit: Dict[int, float] = {}
    year_closed = year >= start_year and (period_mode == "full_year" or year < datetime.now().year)
    if year_closed:
        carry_over = surplus_settings(conn)["surplus_handling"] == "carry_over"
        services_cost_vs_324 = round2(
            services_cost_vs_324 + post_advance_clearing(journal, year, expenses, manual_entries, core))
        settlement_by_apt, services_credit = post_services_settlement(
            journal, year, apartments, core, services_cost_vs_324, prescribed_services,
            carried_over_balances(conn, year, ops_start) if carry_over else {},
            previous["services_credit"] if carry_over and previous else {},
        )
    journal_entries = journal.finalize()

    ledger_map, ledger_list = build_ledger(journal_entries)
    opening_by_apt = {a["apartment_id"]: a["balance"] for a in previous["apartments_analytical"]} if previous else {}
    apartments_analytical, apt_receivables, apt_overpayments = apartments_analytics(
        apartments, opening_by_apt, prescribed_by_apt, paid_by_apt, settlement_by_apt,
        ledger_map["311"]["closing_balance"],
    )
    return {
        "year": year,
        "start_month": start_month,
        "start_date": start_date,
        "end_month": end_month,
        "active_months": active_months,
        "expenses": expenses,
        "core": core,
        "journal": journal_entries,
        "ledger_map": ledger_map,
        "ledger_list": ledger_list,
        "apartments_analytical": apartments_analytical,
        "apt_receivables": apt_receivables,
        "apt_overpayments": apt_overpayments,
        "prescribed_rf_total": prescribed_rf_total,
        "services_cost_vs_324": services_cost_vs_324,
        "services_credit": services_credit,
        "year_closed": year_closed,
    }


def build_accounting_data(conn, year: int, period_mode: str = "to_date") -> Dict[str, Any]:
    """
    Sestaví kompletní podvojné účetnictví SVJ za daný rok:
    - Účetní deník (journal)
    - Hlavní knihu / obratovou předvahu (ledger)
    - Rozvahu ve zkráceném rozsahu (balance_sheet)
    - Výkaz zisku a ztráty ve zkráceném rozsahu (income_statement)
    - Přílohu v účetní závěrce (annex)
    - Kontrolní vazby (checks)
    """
    svj_row = conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()
    svj = dict_from_row(svj_row) if svj_row else {}
    apartments = [dict_from_row(a) for a in conn.execute("SELECT * FROM apartments ORDER BY unit_number ASC").fetchall()]
    ops_start = operations_start(conn)
    start_year = ops_start["year"]

    # Knihy od roku zahájení: každý rok otevírá konečnými zůstatky předchozího (uzavřené roky vždy celé)
    previous = None
    for y in range(start_year, year):
        previous = year_books(conn, y, "full_year", svj, apartments, ops_start, previous)
    books = year_books(conn, year, period_mode, svj, apartments, ops_start, previous)

    ledger_map, ledger_list = books["ledger_map"], books["ledger_list"]
    income = income_statement(ledger_map)
    profit_loss = income["profit_after_tax"]
    balance = balance_sheet(ledger_map, svj, year, books["apt_receivables"], books["apt_overpayments"], profit_loss)
    annex_data = annex(ledger_map, svj, year, start_year, books["start_date"], len(apartments), books["expenses"],
                       books["year_closed"])
    checks = build_checks(
        ledger_map, ledger_list, balance, profit_loss,
        reconciliation(conn, year, ledger_map, books["core"], books["prescribed_rf_total"],
                       books["services_cost_vs_324"], has_previous=previous is not None),
    )

    checks["advances_settled"] = books["year_closed"]

    return {
        "year": year,
        "period_mode": period_mode,
        "start_month": books["start_month"],
        "end_month": books["end_month"],
        "active_months_count": len(books["active_months"]),
        "svj": svj,
        "apartments": apartments,
        "checks": checks,
        "chart_of_accounts": CHART_OF_ACCOUNTS,
        "ledger": ledger_list,
        "apartments_analytical": books["apartments_analytical"],
        "balance_sheet": balance,
        "income_statement": income,
        "annex": annex_data,
        "journal": books["journal"]
    }
