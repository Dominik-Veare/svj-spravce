"""Počáteční stavy účetního období (převod konečných zůstatků z předchozího roku)."""
from .chart import ACCOUNT_MAP
from .journal import Journal


def post_opening_balances(journal: Journal, svj: dict, year: int, start_date: str, previous: dict = None):
    """Zapíše počáteční stavy proti účtu 961 (počáteční účet rozvažný).

    Rok zahájení (`previous` = None): banka a fond oprav z Nastavení, rozdíl na vlastní jmění (901).
    Další roky: konečné zůstatky VŠECH rozvahových účtů předchozího roku (`previous` = výsledek
    `year_books` předchozího roku); účet 311 po jednotlivých bytech, výsledek hospodaření
    (účty 5xx a 6xx) přechází na vlastní jmění (901)."""
    if previous is None:
        note = "Počáteční stav při zahájení účtování SVJ"
        meta = {
            "type": "opening",
            "initial_bank_balance": round(float(svj.get("initial_bank_balance") or 0.0), 2),
            "initial_repair_fund": round(float(svj.get("initial_repair_fund") or 0.0), 2),
            "operations_start_date": start_date
        }
    else:
        note = f"Počáteční stav k 1. 1. {year} (konečný stav roku {year - 1})"
        # Převzatý zůstatek se needituje – mění se opravou dokladů předchozího roku
        meta = {"type": "info"}
    counter = 0

    def add(code, net_debit, label, apartment_id=None):
        """net_debit > 0 → strana MD účtu, < 0 → strana D."""
        nonlocal counter
        amount = round(abs(net_debit), 2)
        if amount < 0.005:
            return
        counter += 1
        journal.add(
            date_str=start_date,
            doc_number=f"PS-{year}-{counter:03d}",
            description=f"{note} – {label}",
            debit_acc=code if net_debit > 0 else "961",
            credit_acc="961" if net_debit > 0 else code,
            amount=amount,
            source_type="opening",
            apartment_id=apartment_id,
            is_opening=True,
            edit_meta=meta
        )

    if previous is None:
        bank, fund = meta["initial_bank_balance"], meta["initial_repair_fund"]
        add("221", bank, "Běžný účet v bance")
        add("955", -fund, "Dlouhodobé zálohy (Fond oprav)")
        add("901", round(fund - bank, 2), "Vyrovnání vlastního jmění SVJ")
        return

    equity = 0.0  # 901 + výsledek hospodaření předchozího roku (kladné = strana MD)
    for row in previous["ledger_list"]:
        code = row["code"]
        net = round(row["total_debit"] - row["total_credit"], 2)
        if code == "961":
            continue
        if code == "901" or code[:1] in ("5", "6"):
            equity = round(equity + net, 2)
        elif code == "311":
            rest = net
            for a in previous["apartments_analytical"]:
                add("311", a["balance"], f"{ACCOUNT_MAP['311']['name']}, byt č. {a['unit_number']} ({a['owner_name']})",
                    a["apartment_id"])
                rest = round(rest - a["balance"], 2)
            add("311", rest, "Ostatní pohledávky za vlastníky (ruční doklady)")
        else:
            add(code, net, row["name"])
    add("901", equity, ACCOUNT_MAP["901"]["name"])
