"""Hlavní kniha / obratová předvaha a analytika účtu 311 po bytech."""
from typing import Any, Dict, List

from .chart import CHART_OF_ACCOUNTS


def _empty_row(code: str, name: str, acc_type: str, group: str, description: str) -> Dict[str, Any]:
    return {
        "code": code,
        "name": name,
        "type": acc_type,
        "group": group,
        "description": description,
        "opening_debit": 0.0,
        "opening_credit": 0.0,
        "turnover_debit": 0.0,
        "turnover_credit": 0.0,
        "total_debit": 0.0,
        "total_credit": 0.0,
        "closing_balance": 0.0,
        "entries_count": 0
    }


def _guess_type(code: str) -> str:
    if code.startswith(("2", "31")):
        return "asset"
    if code.startswith("5"):
        return "expense"
    if code.startswith("6"):
        return "revenue"
    return "liability"


def build_ledger(journal: List[Dict[str, Any]]):
    """Vrací (ledger_map podle kódu účtu, ledger_list seřazený podle kódu)."""
    ledger_map: Dict[str, Dict[str, Any]] = {}
    for acc in CHART_OF_ACCOUNTS:
        ledger_map[acc["code"]] = _empty_row(acc["code"], acc["name"], acc["type"], acc["group"], acc["description"])

    for entry in journal:
        d_acc = entry["debit_account"]
        c_acc = entry["credit_account"]
        amt = entry["amount"]

        for code in (d_acc, c_acc):
            if code not in ledger_map:
                ledger_map[code] = _empty_row(code, f"Účet {code}", _guess_type(code), f"{code[:2]} – Ostatní", "Vlastní účet")

        d_row, c_row = ledger_map[d_acc], ledger_map[c_acc]
        if entry["is_opening"]:
            d_row["opening_debit"] = round(d_row["opening_debit"] + amt, 2)
            c_row["opening_credit"] = round(c_row["opening_credit"] + amt, 2)
            d_row["total_debit"] = round(d_row["total_debit"] + amt, 2)
            c_row["total_credit"] = round(c_row["total_credit"] + amt, 2)
        elif entry["source_type"] == "fund_drawdown_reversal":
            # Červené storno čerpání dlouhodobé zálohy: snižuje obrat MD na 955 a obrat D na 649
            c_row["turnover_debit"] = round(c_row["turnover_debit"] - amt, 2)
            d_row["turnover_credit"] = round(d_row["turnover_credit"] - amt, 2)
            c_row["total_debit"] = round(c_row["total_debit"] - amt, 2)
            d_row["total_credit"] = round(d_row["total_credit"] - amt, 2)
        else:
            d_row["turnover_debit"] = round(d_row["turnover_debit"] + amt, 2)
            c_row["turnover_credit"] = round(c_row["turnover_credit"] + amt, 2)
            d_row["total_debit"] = round(d_row["total_debit"] + amt, 2)
            c_row["total_credit"] = round(c_row["total_credit"] + amt, 2)

        d_row["entries_count"] += 1
        c_row["entries_count"] += 1

    ledger_list = []
    for code in sorted(ledger_map.keys()):
        row = ledger_map[code]
        if row["type"] in ("liability", "revenue"):
            row["closing_balance"] = round(row["total_credit"] - row["total_debit"], 2)
        else:
            row["closing_balance"] = round(row["total_debit"] - row["total_credit"], 2)
        ledger_list.append(row)
    return ledger_map, ledger_list


def apartments_analytics(apartments, opening_by_apt, prescribed_by_apt, paid_by_apt, settlement_by_apt, closing_311: float):
    """Analytika 311 po jednotlivých bytech (rozdělení nedoplatků vs. přeplatků v rozvaze).
    Vrací (analytika bytů, nedoplatky = Aktiva B.II., přeplatky = Pasiva B.III.)."""
    apt_receivables = 0.0
    apt_overpayments = 0.0
    apartments_analytical = []
    for apt in apartments:
        aid = apt["id"]
        presc_val = round(prescribed_by_apt.get(aid, 0.0), 2)
        paid_val = round(paid_by_apt.get(aid, 0.0), 2)
        opening = round(opening_by_apt.get(aid, 0.0), 2)  # převzato z předchozího roku
        settlement = round(settlement_by_apt.get(aid, 0.0), 2)  # roční vyúčtování služeb (převod z / na 324)
        bal = round(opening + presc_val - paid_val + settlement, 2)  # > 0 nedoplatek (pohledávka), < 0 přeplatek (závazek)
        if bal > 0:
            apt_receivables = round(apt_receivables + bal, 2)
        elif bal < 0:
            apt_overpayments = round(apt_overpayments + abs(bal), 2)
        apartments_analytical.append({
            "apartment_id": aid,
            "unit_number": apt["unit_number"],
            "owner_name": apt["owner_name"],
            "opening_balance": opening,
            "prescribed": presc_val,
            "paid": paid_val,
            "settlement": settlement,
            "balance": bal,
            "status": "settled" if abs(bal) < 0.01 else ("receivable" if bal > 0 else "overpayment")
        })

    # Případný ruční pohyb na účtu 311 mimo analytiku bytů
    net_311_apts = round(apt_receivables - apt_overpayments, 2)
    manual_311_diff = round(closing_311 - net_311_apts, 2)
    if manual_311_diff > 0:
        apt_receivables = round(apt_receivables + manual_311_diff, 2)
    elif manual_311_diff < 0:
        apt_overpayments = round(apt_overpayments + abs(manual_311_diff), 2)
    return apartments_analytical, apt_receivables, apt_overpayments
