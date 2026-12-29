"""Roční vypořádání záloh k 31. 12. (jen za celý, resp. uzavřený rok).

1. Zálohy dodavatelům (314): zaplacené zálohy a vratky roku se převedou do nákladů (502 / 314). Krytí se
   dělí stejně jako u ostatních nákladů: z dlouhodobé zálohy (955 / 649), nebo ze záloh na služby (324 / 649).
   Vyúčtování vlastníkům bere zálohy jako náklad roku, ve kterém se zaplatily; účetnictví se tím srovná s ním.
2. Zálohy vlastníků (324): po bytech podle výsledku vyúčtování služeb. Nedoplatek přejde na pohledávku 311,
   přeplatek zůstává na 324 do vrácení (324 / 221) nebo – při převodu dle usnesení – do dalšího vyúčtování.

Co už uživatel na 314 vypořádal ručním dokladem, se podruhé neúčtuje."""
from typing import Any, Dict

from services.money import round2

from .chart import classify_expense_account
from .journal import Journal, fund_part


def post_advance_clearing(journal: Journal, year: int, expenses, manual_entries, core) -> float:
    """Zúčtování záloh dodavatelům do nákladů. Vrací náklady služeb zúčtované proti 324 (před odečtem ručních dokladů)."""
    groups: Dict[Any, Dict[str, float]] = {}
    for exp in expenses:
        amount = round2(exp["amount"])
        if abs(amount) < 0.005:
            continue
        target = classify_expense_account(exp)
        if target in ("314", "315"):
            fund = round2(fund_part(core, exp, abs(amount)) * (1 if amount > 0 else -1))
            key = ("502", target, exp.get("category_name") or exp["description"])
        elif amount < 0:
            # Přijatá kompenzace (viz post_expenses) dočasně zvýšila 314 i 955 – obojí se vrací zpět
            amount = fund = abs(amount)
            key = (target, "314", exp.get("category_name") or exp["description"])
        else:
            continue
        g = groups.setdefault(key, {"total": 0.0, "fund": 0.0})
        g["total"] = round2(g["total"] + amount)
        g["fund"] = round2(g["fund"] + fund)

    services_total = round2(sum(g["total"] - g["fund"] for g in groups.values()))
    settled_manually = sum(
        float(m["amount"]) * ((m["credit_account"] in ("314", "315")) - (m["debit_account"] in ("314", "315")))
        for m in manual_entries
    )

    counter = 0

    def add(description, debit, credit, amount, reversal=False):
        """Záporná částka = opačný zápis (u krytí červené storno)."""
        if amount < 0:
            debit, credit, amount = credit, debit, -amount
        else:
            reversal = False
        journal.add(
            date_str=f"{year}-12-31",
            doc_number=f"ID-U{year}-{counter:03d}",
            description=description,
            debit_acc=debit,
            credit_acc=credit,
            amount=amount,
            source_type="fund_drawdown_reversal" if reversal else "advance_clearing",
            edit_meta={"type": "info"},
        )

    for (cost_acc, advance_acc, name), g in sorted(groups.items()):
        total, fund = g["total"], g["fund"]
        # Ručně vypořádaná část se odečte postupně od jednotlivých skupin
        if total > 0 and settled_manually > 0:
            used = min(total, settled_manually)
            settled_manually = round2(settled_manually - used)
            rest = round2(total - used)
            fund = round2(fund * rest / total)
            total = rest
        services = round2(total - fund)
        if not (total or fund or services):
            continue
        counter += 1
        label = "Roční vypořádání záloh dodavatelům do nákladů" if cost_acc == "502" else "Zúčtování přijaté kompenzace evidované na účtu 314"
        add(f"{label}: {name}", cost_acc, advance_acc, total)
        add(f"Čerpání dlouhodobé zálohy na krytí nákladu: {name}", "955", "649", fund, reversal=True)
        add(f"Zúčtování nákladu služeb proti zálohám na služby: {name}", "324", "649", services, reversal=True)
    return services_total


def post_services_settlement(journal: Journal, year: int, apartments, core, services_posted: float,
                             prescribed_services: Dict[int, float], carried: Dict[int, float],
                             credit_before: Dict[int, float]):
    """Výsledek vyúčtování služeb po bytech (324 ↔ 311).

    `carried` = převod z minulých let a `credit_before` = přeplatky bytů převedené na 324 (obojí jen při carry_over).
    Vrací (změna salda 311 po bytech, přeplatky bytů zůstávající na 324)."""
    receivable_change: Dict[int, float] = {}
    credit_after: Dict[int, float] = {}
    services_cost = 0.0
    for idx, apt in enumerate(apartments, start=1):
        aid = apt["id"]
        d = core["apt"][aid]
        cost = round2(d["actual_cost"] - d["services_covered_by_contributions"])
        services_cost = round2(services_cost + cost)
        result = round2(d["balance_year"] + carried.get(aid, 0.0))
        credit_after[aid] = max(result, 0.0)
        amount = round2(credit_before.get(aid, 0.0) + prescribed_services.get(aid, 0.0) - cost - credit_after[aid])
        receivable_change[aid] = round2(-amount)
        journal.add(
            date_str=f"{year}-12-31",
            doc_number=f"ID-VS{year}-{idx:03d}",
            description=(f"Vyúčtování služeb za rok {year} – "
                         f"{'nezaplacené zálohy' if amount > 0 else 'nedoplatek'} – "
                         f"Byt č. {apt['unit_number']} ({apt['owner_name']})"),
            debit_acc="324" if amount > 0 else "311",
            credit_acc="311" if amount > 0 else "324",
            amount=abs(amount),
            source_type="settlement",
            apartment_id=aid,
            edit_meta={"type": "info"},
        )

    rounding = round2(services_cost - services_posted)
    journal.add(
        date_str=f"{year}-12-31",
        doc_number=f"ID-VS{year}-000",
        description=f"Haléřové vyrovnání vyúčtování služeb za rok {year}",
        debit_acc="324" if rounding > 0 else "955",
        credit_acc="955" if rounding > 0 else "324",
        amount=abs(rounding),
        source_type="settlement",
        edit_meta={"type": "info"},
    )
    return receivable_change, credit_after
