"""Kontrolní vazby účetnictví (semafor) a srovnání s jediným zdrojem pravdy (services/balances.py)."""
from typing import Any, Dict

from services.balances import bank_balance, repair_fund_balance
from services.money import round2


def reconciliation(conn, year: int, ledger_map, core, prescribed_rf_total: float,
                   services_cost_vs_324: float, has_previous: bool = False) -> Dict[str, Any]:
    """Srovnání s nástěnkou a vyúčtováním.

    Účet 221 a bankovní zůstatek aplikace se počítají stejně (rozdíl jen u pohybů mimo rok).
    Účet 955 je akruální (předpisy, ne platby) a nezahrnuje zálohy dodavatelům na 314, které
    vyúčtování služeb bere jako náklad již při úhradě – proto se FO aplikace od 955 liší o:
      (a) předepsané, ale dosud neuhrazené příspěvky do FO (pohledávky 311),
      (b) část zůstatku 314 (zálohy dodavatelům) krytou z příspěvků (jednotný příspěvek),
      (c) rozdíl převzatý z předchozích let (stejné důvody, počáteční stav 955 vs. FO aplikace),
      (d) ostatní (ruční doklady na 955)."""
    bal_221 = ledger_map["221"]["closing_balance"]
    bal_314 = ledger_map["314"]["closing_balance"]
    bal_315 = ledger_map["315"]["closing_balance"]
    bal_955 = ledger_map["955"]["closing_balance"]

    app_rf = repair_fund_balance(conn, year)
    app_bank = bank_balance(conn, as_of_year=year)
    paid_rf_gross = sum(d["paid_rf_gross"] for d in core["apt"].values())
    unpaid_rf = round2(prescribed_rf_total - paid_rf_gross)
    _srv_cost = sum(d["actual_cost"] for d in core["apt"].values())
    _srv_cov = sum(d["services_covered_by_contributions"] for d in core["apt"].values())
    _fund_ratio = (_srv_cov / _srv_cost) if abs(_srv_cost) > 0.004 else 1.0
    # Jen letošní přírůstek záloh; loňské zálohy jsou v rozdílu převzatém z předchozích let
    opening_advances = sum(ledger_map[c]["opening_debit"] - ledger_map[c]["opening_credit"] for c in ("314", "315"))
    exp_314_fund = round2((bal_314 + bal_315 - opening_advances) * _fund_ratio)
    previous_years = 0.0
    if has_previous:
        opening_955 = ledger_map["955"]["opening_credit"] - ledger_map["955"]["opening_debit"]
        previous_years = round2(opening_955 - repair_fund_balance(conn, year - 1))
    rf_diff = round2(bal_955 - app_rf)
    return {
        "app_repair_fund_balance": app_rf,
        "app_bank_balance": app_bank,
        "bank_matches_app": abs(app_bank - bal_221) < 0.01,
        "repair_fund_difference_955_vs_app": rf_diff,
        "repair_fund_difference_breakdown": {
            "unpaid_prescribed_contributions": unpaid_rf,
            "supplier_advances_314_covered_by_fund": exp_314_fund,
            "previous_years": previous_years,
            "other": round2(rf_diff - unpaid_rf - exp_314_fund - previous_years),
        },
        "services_cost_settled_against_324": services_cost_vs_324,
    }


def build_checks(ledger_map, ledger_list, balance_sheet: Dict[str, Any], profit_loss: float,
                 reconciliation_data: Dict[str, Any]) -> Dict[str, Any]:
    """Kontrolní vazby: rovnost MD/D, bilanční rovnost, nulový HV, povinnost DPPO."""
    total_ledger_md = round(sum(r["total_debit"] for r in ledger_list), 2)
    total_ledger_d = round(sum(r["total_credit"] for r in ledger_list), 2)
    assets_total = balance_sheet["assets_total"]
    liabilities_total = balance_sheet["liabilities_total"]
    return {
        "is_balanced_md_d": abs(total_ledger_md - total_ledger_d) < 0.01,
        "total_debit": total_ledger_md,
        "total_credit": total_ledger_d,
        "is_balanced_bs": abs(assets_total - liabilities_total) < 0.01,
        "opening_assets_total": balance_sheet["opening_assets_total"],
        "assets_total": assets_total,
        "opening_liabilities_total": balance_sheet["opening_liabilities_total"],
        "liabilities_total": liabilities_total,
        "is_zero_profit": abs(profit_loss) < 0.01,
        "profit_loss": profit_loss,
        "dppo_required": False,
        "dppo_reason": "Nevzniká povinnost podávat DPPO (§ 18 odst. 2 písm. f) a § 38mb ZDP)",
        "bank_balance_221": ledger_map["221"]["closing_balance"],
        "advances_314": ledger_map["314"]["closing_balance"],
        "repair_fund_955": ledger_map["955"]["closing_balance"],
        "chairman_liability_325": ledger_map["325"]["closing_balance"],
        **reconciliation_data
    }
