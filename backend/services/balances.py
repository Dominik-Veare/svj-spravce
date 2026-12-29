"""Jediný zdroj pravdy pro zůstatek fondu oprav a bankovního účtu.

Používá ho nástěnka (services/dashboard.py), vyúčtování (services/settlement.py)
i účetní modul (počáteční stavy dalších let a kontrolní vazby).

FOND OPRAV (pokladní pohled, k 31. 12. roku `as_of_year`):
    FO = svj_info.initial_repair_fund
       + Σ příspěvky do FO (část plateb dle předpisu platného v měsíci platby,
         snížená o náklady služeb hrazené z jednotného příspěvku)
       − Σ výdaje s allocation_key = 'repair_fund'
    za roky od roku zahájení hospodaření do `as_of_year`.
    Výsledek vyúčtování služeb (přeplatek / nedoplatek) do FO NEVSTUPUJE – je to
    závazek / pohledávka vůči vlastníkovi (vrací se, nebo při 'carry_over' přechází do dalšího roku).

BANKOVNÍ ÚČET (k 31. 12. roku `as_of_year`, případně k datu `as_of_date`):
    = svj_info.initial_bank_balance
    + Σ platby vlastníků
    − Σ výdaje placené z účtu SVJ (payer = 'svj_bank'; záporný výdaj = příjem)
    − Σ proplacené kladné výdaje předsedy (v roce data proplacení; neproplacené se na účtu neprojeví)
    + Σ ruční doklady MD 221 − Σ ruční doklady D 221
    za roky od roku zahájení (stejná pravidla jako účet 221 v účetním modulu).
"""
from datetime import datetime
from typing import Dict, Optional

from services.money import round2
from services.periods import operations_start, parse_date


# Rok, ve kterém proplacení výdaje předsedy odešlo z účtu (datum proplacení, ne rok výdaje)
REIMBURSEMENT_YEAR_SQL = (
    "MAX(year, CAST(SUBSTR(COALESCE(NULLIF(reimbursement_date, ''), date), 1, 4) AS INTEGER))"
)


def _svj(conn):
    return conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()


def repair_fund_breakdown(conn, as_of_year: Optional[int] = None) -> Dict:
    from services.settlement import year_core  # lokálně kvůli cyklickému importu

    as_of_year = as_of_year or datetime.now().year
    svj = _svj(conn)
    start = operations_start(conn)
    initial = round2(svj["initial_repair_fund"] if svj else 0.0)
    years = []
    balance = initial
    contributions_total = expenses_total = covered_total = 0.0
    for y in range(start["year"], as_of_year + 1):
        core = year_core(conn, y, start)
        contrib = round2(sum(d["paid_rf_net"] for d in core["apt"].values()))
        covered = round2(sum(d["services_covered_by_contributions"] for d in core["apt"].values()))
        rf_exp = core["repair_fund_expenses"]
        opening = balance
        balance = round2(balance + contrib - rf_exp)
        contributions_total += contrib
        expenses_total += rf_exp
        covered_total += covered
        years.append({
            "year": y,
            "opening": opening,
            "contributions": contrib,
            "services_covered_by_contributions": covered,
            "repair_fund_expenses": rf_exp,
            "closing": balance,
        })
    return {
        "as_of_year": as_of_year,
        "operations_start_year": start["year"],
        "initial_repair_fund": initial,
        "contributions": round2(contributions_total),
        "services_covered_by_contributions": round2(covered_total),
        "repair_fund_expenses": round2(expenses_total),
        "balance": balance,
        "years": years,
    }


def repair_fund_balance(conn, as_of_year: Optional[int] = None) -> float:
    return repair_fund_breakdown(conn, as_of_year)["balance"]


def bank_balance(conn, as_of_year: Optional[int] = None, as_of_date: Optional[str] = None) -> float:
    """Zůstatek běžného účtu. `as_of_year` filtruje podle sloupce year (jako účetnictví),
    `as_of_date` navíc podle skutečného data pohybu (platba, výdaj, proplacení, doklad)."""
    svj = _svj(conn)
    start_year = operations_start(conn)["year"]
    d = parse_date(as_of_date) if as_of_date else None
    if as_of_year is None:
        as_of_year = d.year if d else datetime.now().year
    ds = d.isoformat() if d else "9999-12-31"
    yr = (start_year, as_of_year)

    def q(sql, params):
        return float(conn.execute(sql, params).fetchone()[0] or 0.0)

    payments = q("SELECT COALESCE(SUM(amount), 0) FROM payments WHERE year BETWEEN ? AND ? AND payment_date <= ?", (*yr, ds))
    bank_exp = q("SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE year BETWEEN ? AND ? AND payer = 'svj_bank' AND date <= ?", (*yr, ds))
    reimbursed = q(f"""
        SELECT COALESCE(SUM(amount), 0) FROM expenses
        WHERE year >= ? AND {REIMBURSEMENT_YEAR_SQL} <= ? AND payer = 'chairman' AND chairman_reimbursed = 1 AND amount > 0
          AND COALESCE(NULLIF(reimbursement_date, ''), date) <= ?
    """, (*yr, ds))
    m_debit = q("SELECT COALESCE(SUM(amount), 0) FROM accounting_manual_entries WHERE year BETWEEN ? AND ? AND debit_account = '221' AND date <= ?", (*yr, ds))
    m_credit = q("SELECT COALESCE(SUM(amount), 0) FROM accounting_manual_entries WHERE year BETWEEN ? AND ? AND credit_account = '221' AND date <= ?", (*yr, ds))
    initial = float(svj["initial_bank_balance"] or 0.0) if svj else 0.0
    return round2(initial + payments - bank_exp - reimbursed + m_debit - m_credit)
