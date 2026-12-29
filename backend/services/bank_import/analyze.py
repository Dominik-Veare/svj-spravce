"""Analýza a párování bankovních pohybů – náhled pro potvrzení předsedou.

Pořadí párování:
  1. uživatelská pravidla z tabulky bank_match_rules (podle priority),
  2. obecné párování – počáteční vklad v měsíci zahájení, symbol bytu (apartments.variable_symbol; hledá se
     ve variabilním i specifickém symbolu platby), účet vlastníka (apartments.owner_bank_account), příjmení
     vlastníka. Víc bytů se stejným symbolem nebo účtem se rozdělí podle předpisu, platba za víc měsíců
     (čtvrtletní, roční, doplacení) se rozepíše na nejstarší nezaplacené měsíce,
     dodavatelé ze svj_info.supplier_*, bankovní poplatek, proplacení výdaje předsedovi,
     (převody předsedy – služba services/chairman.py – jsou proplacení výdaje, resp. vratka přeplatku),
  3. neidentifikováno (provozní příjem / náklad s odhadem kategorie podle textu).
"""
import re
from datetime import datetime

from bank_accounts import match_account, symbol_list
from database import dict_from_row
from services.bank_rules import CATEGORY_NAMES, load_rules, rule_matches, rule_summary, strip_accents

from services import chairman
from services.balances import bank_balance
from services.debts import build_debts

from .categories import INITIAL_DEPOSIT_WORD, KW_BANK_FEE_DEBIT, Suppliers
from .common import PrescriptionLookup, parse_date
from .duplicates import DuplicateIndex


def _base_item(idx, tx, date_str, tx_year, tx_month):
    return {
        "index": idx,
        "date": date_str,
        "year": tx_year,
        "month": tx_month,
        "amount": float(tx.get("amount", 0.0)),
        "is_credit": bool(tx.get("is_credit", True)),
        "variable_symbol": str(tx.get("variable_symbol", "") or "").strip(),
        "specific_symbol": str(tx.get("specific_symbol", "") or "").strip(),
        "counter_account": (tx.get("counter_account", "") or "").strip(),
        "message": (tx.get("message", "") or "").strip(),
        "matched_type": "none",
        "apartment_id": None,
        "unit_number": None,
        "owner_name": None,
        "suggested_category": "other",
        "suggested_category_name": "Ostatní provozní náklady",
        "reimburse_expense_id": None,
        "return_expense_id": None,     # výdaj, jehož přeplatek se vratkou od předsedy vrací
        "status_text": "Nespárováno",
        "selected": True,
        "is_duplicate": False,
        "is_chairman_loan": False,
        "split_parts": [],
        "matched_rule_id": None,
        "matched_rule_name": None,
        "match_source": None,          # 'rule' | 'account' | 'vs' | 'name' | 'text' | 'supplier' | 'bank_fee' | 'reimbursement' | None
        "suggested_apartment_id": None,
        "allocation_key": None,
        "settlement_year": None,       # rok vyúčtování, jehož nedoplatek platba hradí
    }


def _apt_fields(item, apt):
    item["apartment_id"] = apt["id"] if apt else None
    item["unit_number"] = apt["unit_number"] if apt else None
    item["owner_name"] = apt["owner_name"] if apt else None


class _Analyzer:
    """Stav jednoho náhledu: data z DB, obsazené měsíce bytů a fond záznamů pro detekci duplicit."""

    def __init__(self, conn, svj: dict, start=(0, 1)):
        self.start = start  # (rok, měsíc) zahájení hospodaření – dřívější měsíce se neplatí
        self.svj = svj
        self.apartments = [dict_from_row(a) for a in conn.execute("SELECT * FROM apartments ORDER BY unit_number ASC").fetchall()]
        self.apt_by_id = {a["id"]: a for a in self.apartments}
        self.rules = load_rules(conn, only_active=True)
        self.presc = PrescriptionLookup(conn)
        self.unreimbursed_expenses = [dict_from_row(e) for e in conn.execute("SELECT * FROM expenses WHERE payer='chairman' AND chairman_reimbursed=0").fetchall()]
        existing_payments = [dict_from_row(p) for p in conn.execute("SELECT * FROM payments ORDER BY payment_date ASC, id ASC").fetchall()]
        existing_expenses = [dict_from_row(e) for e in conn.execute("SELECT * FROM expenses ORDER BY date ASC, id ASC").fetchall()]
        existing_ignored = [dict_from_row(ig) for ig in conn.execute("SELECT apartment_id, year, month FROM payment_ignored_months").fetchall()]
        self.current_db_bank_balance = bank_balance(conn, as_of_year=9999)
        links = chairman.linked_entries(conn)
        for e in existing_expenses:
            link = links.get(e["id"], {"overpaid": 0.0, "returned": 0.0})
            e["overpaid"], e["overpaid_returned"] = link["overpaid"], link["returned"]
        returns = [dict_from_row(r) for r in conn.execute(
            "SELECT * FROM accounting_manual_entries WHERE kind = ? ORDER BY date, id", (chairman.RETURN,)).fetchall()]
        # Nabídka pro ruční přiřazení v náhledu
        self.chairman_expenses = [
            {k: e[k] for k in ("id", "date", "description", "amount", "payer", "chairman_reimbursed", "overpaid", "overpaid_returned")}
            for e in reversed(existing_expenses)
            if e["amount"] > 0 and (e["payer"] == "chairman" or e["category"] not in chairman.DIRECT_CATEGORIES)
        ]

        # Fond již zaúčtovaných záznamů pro detekci duplicit (každý záznam lze „spotřebovat“ jen jednou)
        self.dups = DuplicateIndex(existing_payments, existing_expenses, returns)
        self.has_existing_records = (len(existing_payments) > 0 or len(existing_expenses) > 0)
        self.initial_dup_matched = False

        # Obsazené měsíce (byt, rok) – již zaplacené i ignorované měsíce z DB
        self.allocated = {}
        for ep in existing_payments:
            if ep.get("apartment_id") and ep.get("month") and ep.get("year"):
                self.allocated.setdefault((ep["apartment_id"], int(ep["year"])), set()).add(int(ep["month"]))
        for ig in existing_ignored:
            if ig.get("apartment_id") and ig.get("month") and ig.get("year"):
                self.allocated.setdefault((ig["apartment_id"], int(ig["year"])), set()).add(int(ig["month"]))

        self.conn = conn
        self._deficits = None  # nedoplatky z vyúčtování (počítají se, až když je potřeba)

        # Dodavatelé a banka z nastavení SVJ
        self.sup = Suppliers(svj)

    # ---------- Obsazenost měsíců ----------
    def next_free_month(self, apt_id, year, month):
        used = self.allocated.setdefault((apt_id, year), set())
        m = month
        while m in used and m < 12:
            m += 1
        used.add(m)
        return m

    def month_is_free(self, apt_id, year, month):
        return month not in self.allocated.get((apt_id, year), set())

    def fits(self, item, apt) -> bool:
        """Částka odpovídá předpisu bytu (i za víc měsíců), nebo předpis není známý."""
        total = self.presc.total(apt["id"], item["year"], item["month"])
        return total <= 0 or abs(item["amount"] - total) < 0.01 or bool(self.month_plan([apt], item))

    def month_plan(self, apts, item):
        """Platba za 2–12 měsíců najednou: [(byt, částka, rok, měsíc), …], nebo None, když částka nesedí
        přesně na předpisy. Berou se nejstarší nezaplacené měsíce roku platby, pak měsíce následující."""
        amount, year = item["amount"], item["year"]
        first_month = self.start[1] if self.start[0] == year else 1
        plans = {}
        for a in apts:
            used_months = [(y, m) for y in (year, year + 1) for m in range(first_month if y == year else 1, 13)
                           if self.month_is_free(a["id"], y, m)]
            plans[a["id"]] = [(a, self.presc.total(a["id"], y, m), y, m) for y, m in used_months]
        for count in range(2, 13):
            parts = [p for a in apts for p in plans[a["id"]][:count]]
            if len(parts) < count * len(apts) or any(p[1] <= 0 for p in parts):
                return None
            total = sum(p[1] for p in parts)
            if abs(total - amount) < 0.01:
                return parts
            if total > amount:
                return None
        return None

    # ---------- Výsledné akce (sdílené pravidly i obecným párováním) ----------
    def set_initial_deposit(self, item, chairman_loan=False):
        amt = item["amount"]
        item["matched_type"] = "initial_deposit"
        item["is_chairman_loan"] = bool(chairman_loan)
        cur_init_bank = float(self.svj.get("initial_bank_balance") or 0.0)
        if not self.initial_dup_matched and self.has_existing_records and abs(cur_init_bank - amt) < 0.01:
            self.initial_dup_matched = True
            item["is_duplicate"] = True
            item["selected"] = False
            item["status_text"] = f"Duplicita – 1. vklad ({amt:g} Kč) je již zaúčtován v počátečním stavu"
        else:
            label = "Vklad předsedy (k vrácení)" if chairman_loan else "1. vklad při založení účtu"
            item["status_text"] = f"{label} ({item['message'] or 'Počáteční vklad'})"
            item["selected"] = True

    def set_single_payment(self, item, apt, reason):
        amt = item["amount"]
        date_str = item["date"]
        msg_norm = strip_accents(item["message"])
        dup = self.dups.payment(apt["id"], date_str, amt) if apt else None
        if not dup:
            dup = self.dups.payment_by_note(date_str, amt, msg_norm)
        if not dup and apt and self.mark_group_duplicate(item, [apt]):
            return
        item["matched_type"] = "apartment_payment"
        if dup:
            self.dups.consume_payment(dup)
            _apt_fields(item, self.apt_by_id.get(dup.get("apartment_id"), apt))
            item["month"] = int(dup.get("month") or item["month"])
            item["is_duplicate"] = True
            item["selected"] = False
            item["status_text"] = f"Duplicita – platba {amt:g} Kč ({date_str}, Byt {item['unit_number']}) je již v databázi"
        elif apt and self.set_months_payment(item, [apt], reason):
            return
        elif apt:
            _apt_fields(item, apt)
            item["month"] = self.next_free_month(apt["id"], item["year"], item["month"])
            item["selected"] = True
            item["status_text"] = f"Příspěvek {amt:g} Kč {reason} -> Byt {apt['unit_number']}"
        else:
            _apt_fields(item, None)
            item["selected"] = True
            item["status_text"] = f"Příspěvek {amt:g} Kč – vyberte byt"

    def mark_group_duplicate(self, item, apts) -> bool:
        """Platba už je v databázi rozepsaná na víc měsíců nebo bytů."""
        group = self.dups.payment_group({a["id"] for a in apts}, item["date"], item["amount"])
        if not group:
            return False
        item["matched_type"] = "split_payment"
        item["split_parts"] = []
        for p in group:
            self.dups.consume_payment(p)
            apt = self.apt_by_id[p["apartment_id"]]
            item["split_parts"].append({"apartment_id": apt["id"], "unit_number": apt["unit_number"], "owner_name": apt["owner_name"],
                                        "amount": float(p["amount"]), "month": int(p["month"]), "year": int(p["year"])})
        item["is_duplicate"] = True
        item["selected"] = False
        item["status_text"] = f"Duplicita – rozepsaná platba {item['amount']:g} Kč ({item['date']}) je již v databázi"
        return True

    def set_months_payment(self, item, apts, reason) -> bool:
        """Zapíše platbu za víc měsíců, pokud částka přesně odpovídá předpisům."""
        plan = self.month_plan(apts, item)
        if not plan:
            return False
        item["matched_type"] = "split_payment"
        item["split_parts"] = [{"apartment_id": a["id"], "unit_number": a["unit_number"], "owner_name": a["owner_name"],
                                "amount": amt, "month": m, "year": y} for a, amt, y, m in plan]
        for a, _, y, m in plan:
            self.allocated.setdefault((a["id"], y), set()).add(m)
        item["selected"] = True
        months = [f"{m}/{y}" for a, _, y, m in plan if a is plan[0][0]]
        units = ", ".join(str(a["unit_number"]) for a in apts)
        item["status_text"] = f"Platba za {len(months)} měs. ({months[0]}–{months[-1]}) {reason} -> Byt {units}"
        return True

    def try_settlement_payment(self, item, apts, reason) -> bool:
        """Částka přesně odpovídá neuhrazenému nedoplatku z vyúčtování některého z bytů."""
        if self._deficits is None:
            debts = build_debts(self.conn)["apartments"]
            self._deficits = [(a["apartment_id"], i["year"], i["outstanding"])
                              for a in debts for i in a["items"] if i["kind"] == "settlement"]
        for deficit in self._deficits:
            apt_id, year, outstanding = deficit
            apt = next((a for a in apts if a["id"] == apt_id), None)
            if not apt or abs(item["amount"] - outstanding) >= 0.01 or item["year"] <= year:
                continue
            self._deficits.remove(deficit)
            item["matched_type"] = "apartment_payment"
            item["settlement_year"] = year
            _apt_fields(item, apt)
            item["selected"] = True
            item["status_text"] = f"Nedoplatek z vyúčtování {year} {reason} -> Byt {apt['unit_number']}"
            return True
        return False

    def set_split_payment(self, item, parts, reason):
        """parts = [(apt, amount), ...] (≥ 2)."""
        date_str = item["date"]
        dups = []
        for apt, part_amt in parts:
            d = self.dups.payment(apt["id"], date_str, part_amt, exclude=dups)
            if not d:
                dups = None
                break
            dups.append(d)
        if not dups and self.mark_group_duplicate(item, [a for a, _ in parts]):
            return
        split_parts = []
        if dups:
            for d in dups:
                self.dups.consume_payment(d)
            for (apt, part_amt), d in zip(parts, dups):
                split_parts.append({"apartment_id": apt["id"], "unit_number": apt["unit_number"], "owner_name": apt["owner_name"],
                                    "amount": part_amt, "month": int(d.get("month") or item["month"]), "year": item["year"]})
            item["is_duplicate"] = True
            item["selected"] = False
            item["status_text"] = f"Duplicita – sloučená platba {item['amount']:g} Kč ({date_str}) je již v databázi"
        else:
            apts = [a for a, _ in parts]
            plan = self.month_plan(apts, item) if len({a["id"] for a in apts}) == len(apts) else None
            if plan and all(abs(sum(p[1] for p in plan if p[0] is a) - v) < 0.01 for a, v in parts):
                self.set_months_payment(item, apts, reason)
                return
            for apt, part_amt in parts:
                split_parts.append({"apartment_id": apt["id"], "unit_number": apt["unit_number"], "owner_name": apt["owner_name"],
                                    "amount": part_amt, "month": self.next_free_month(apt["id"], item["year"], item["month"]),
                                    "year": item["year"]})
            item["selected"] = True
            desc = " a ".join(f"Byt {apt['unit_number']} ({part_amt:g} Kč)" for apt, part_amt in parts)
            item["status_text"] = f"Příspěvky za víc bytů {reason}: {desc}"
        item["matched_type"] = "split_payment"
        item["split_parts"] = split_parts

    def set_owner_payment(self, item, parts, reason):
        if len(parts) == 1:
            self.set_single_payment(item, parts[0][0], reason)
        else:
            self.set_split_payment(item, parts, reason)

    def split_by_rule(self, amount, rule_parts, year, month):
        """Rozdělí částku podle definice pravidla. Části s `amount` jsou pevné, zbytek se dělí podle
        `share` (váhy), a pokud váhy chybí, podle předpisu bytů (při nulových předpisech rovným dílem)."""
        parts = [p for p in rule_parts if self.apt_by_id.get(int(p.get("apartment_id") or 0))]
        if not parts:
            return None
        fixed = [p for p in parts if p.get("amount")]
        free = [p for p in parts if not p.get("amount")]
        fixed_sum = sum(float(p["amount"]) for p in fixed)
        result = {}
        if not free:
            # Jen pevné částky – při nesouladu se součtem se rozdělí poměrně
            ratio = amount / fixed_sum if fixed_sum else 0
            for p in fixed:
                result[int(p["apartment_id"])] = float(p["amount"]) * ratio
        else:
            remaining = amount - fixed_sum
            if remaining < -0.005:
                return None
            for p in fixed:
                result[int(p["apartment_id"])] = float(p["amount"])
            if any(p.get("share") for p in free):
                weights = [float(p.get("share") or 1.0) for p in free]
            else:
                weights = [self.presc.total(int(p["apartment_id"]), year, month) for p in free]
                if sum(weights) <= 0:
                    weights = [1.0] * len(free)
            wsum = sum(weights)
            for p, w in zip(free, weights):
                result[int(p["apartment_id"])] = remaining * w / wsum
        # Zaokrouhlení na haléře, rozdíl do poslední části
        ids = [int(p["apartment_id"]) for p in parts]
        out, acc = [], 0.0
        for i, aid in enumerate(ids):
            val = round(amount - acc, 2) if i == len(ids) - 1 else round(result[aid], 2)
            acc += val
            out.append((self.apt_by_id[aid], val))
        return out

    def set_expense(self, item, category, allocation_key=None, supplier=None, status=None):
        amt = item["amount"]
        date_str = item["date"]
        msg_norm = strip_accents(item["message"])
        item["suggested_category"] = category
        item["suggested_category_name"] = CATEGORY_NAMES.get(category, CATEGORY_NAMES["other"])
        if allocation_key:
            item["allocation_key"] = allocation_key
        if item["is_credit"]:
            item["matched_type"] = "operational_income"
            item["description"] = item["message"] or f"Příjem v rámci provozních nákladů ({amt:g} Kč)"
            dup = self.dups.income(date_str, amt, msg_norm)
            if dup:
                self.dups.consume_expense(dup)
                item["is_duplicate"] = True
                item["selected"] = False
                item["status_text"] = f"Duplicita – příjem ({amt:g} Kč ze dne {date_str}) je již v databázi"
            else:
                item["selected"] = True
                item["status_text"] = status or f"Příjem: {item['message'] or 'Úhrada v rámci provozních nákladů'} ({amt:g} Kč)"
        else:
            item["matched_type"] = "supplier_expense"
            item["supplier"] = supplier or item["message"] or "Dodavatel / Provoz"
            item["status_text"] = status or f"Náklad SVJ ({item['suggested_category_name']})"
            self.mark_debit_duplicate(item)

    def mark_debit_duplicate(self, item, dup="lookup"):
        if dup == "lookup":
            dup = self.dups.expense(item["date"], item["amount"], strip_accents(item["message"]))
        if dup:
            self.dups.consume_expense(dup)
            item["is_duplicate"] = True
            item["selected"] = False
            item["status_text"] = f"Duplicita – výdaj ({item['amount']:g} Kč ze dne {item['date']}) je již v databázi"
        else:
            item["selected"] = True

    # ---------- Převody mezi účtem SVJ a předsedou ----------
    def is_chairman(self, item) -> bool:
        return chairman.is_chairman_transfer(self.svj, item["counter_account"], item["message"])

    def looks_like_contribution(self, item, apts) -> bool:
        """Částka je celý násobek předpisu některého z bytů, nebo jejich součtu (i doplacení více měsíců)."""
        totals = [self.presc.total(a["id"], item["year"], item["month"]) for a in apts]
        if not totals or any(t <= 0 for t in totals):
            return True  # předpisy nejsou známé – nelze posoudit
        return any(abs(item["amount"] - t * max(1, round(item["amount"] / t))) < 0.01 for t in totals + [sum(totals)])

    def set_chairman_return(self, item, tag=""):
        amt = item["amount"]
        item["matched_type"] = "chairman_return"
        _apt_fields(item, None)
        dup = self.dups.chairman_return(item["date"], amt)
        if dup:
            self.dups.consume_return(dup)
            item["is_duplicate"] = True
            item["selected"] = False
            item["status_text"] = f"Duplicita – vratka od předsedy {amt:g} Kč ({dup['date']}) je již v databázi"
            return
        # Přeplatek, který na vrácení čeká
        waiting = next((e for e in self.chairman_expenses
                        if abs(e["overpaid"] - e["overpaid_returned"] - amt) < 0.01), None)
        item["return_expense_id"] = waiting["id"] if waiting else None
        item["selected"] = True
        item["status_text"] = (f"Vratka přeplatku od předsedy: {waiting['description']}" if waiting
                               else f"Vratka od předsedy {amt:g} Kč – neodpovídá příspěvku, vyberte výdaj, ke kterému patří") + tag

    def try_chairman_return(self, item, apts) -> bool:
        """Příchozí platba z účtu předsedy, která neodpovídá předpisu jeho bytů, není příspěvek."""
        amt = item["amount"]
        if not self.is_chairman(item) or INITIAL_DEPOSIT_WORD in strip_accents(item["message"]):
            return False
        known = self.dups.chairman_return(item["date"], amt)
        if not known:
            if self.looks_like_contribution(item, apts or self.apartments):
                return False
            if self.dups.income(item["date"], amt, strip_accents(item["message"])):
                self.set_expense(item, "other")  # už zapsáno jako provozní příjem → označí se jako duplicita
                return True
            if self.try_settlement_payment(item, apts or self.apartments, "od předsedy"):
                item["match_source"] = "account"
                return True
        item["match_source"] = "chairman"
        self.set_chairman_return(item)
        return True

    def set_chairman_reimbursement(self, item, category, allocation_key=None, tag=""):
        """Odchozí převod předsedovi = proplacení výdaje, který za dům zaplatil ze svého."""
        amt = item["amount"]
        item["matched_type"] = "chairman_reimbursement"
        item["suggested_category"] = category
        item["suggested_category_name"] = CATEGORY_NAMES.get(category, CATEGORY_NAMES["other"])
        if allocation_key:
            item["allocation_key"] = allocation_key
        dup = (self.dups.expense(item["date"], amt, strip_accents(item["message"]))
               or self.dups.manual_reimbursement(item["date"], amt))
        if dup:
            self.mark_debit_duplicate(item, dup)
            return
        exp = self.take_unreimbursed(amt)
        if exp:
            item["reimburse_expense_id"] = exp["id"]
            item["status_text"] = f"Proplacení předsedovi: {exp['description']}{tag}"
        else:
            item["status_text"] = f"Proplacení předsedovi ({item['suggested_category_name']}){tag}"
            if self.unreimbursed_expenses:
                rest = sum(float(e["amount"] or 0) for e in self.unreimbursed_expenses)
                item["status_text"] += f" – na proplacení čeká {rest:g} Kč, ověřte, zda k tomu převod nepatří"
        item["selected"] = True

    def take_unreimbursed(self, amt):
        exp = next((e for e in self.unreimbursed_expenses if abs(float(e["amount"] or 0) - amt) < 0.01), None)
        if exp:
            self.unreimbursed_expenses.remove(exp)
        return exp

    def debit_category(self, text_norm):
        cat = self.sup.guess_category(text_norm, credit=False)
        return "repair_maintenance" if cat in ("electricity", "water", "bank_fee") else cat

    # ---------- 1) Uživatelská pravidla ----------
    def apply_rule(self, item, rule) -> bool:
        """Provede akci pravidla. Vrací False, pokud akci nelze použít (pak pokračuje obecné párování)."""
        action = rule["action"]
        item.update(rule_summary(rule))
        item["match_source"] = "rule"
        tag = f"(pravidlo „{rule['name']}“)"
        if action == "ignore":
            item["matched_type"] = "ignored"
            item["selected"] = False
            item["status_text"] = f"Ignorováno {tag}"
            return True
        if action == "chairman_reimbursement" and not item["is_credit"]:
            self.set_chairman_reimbursement(item, rule.get("expense_category") or "other",
                                            rule.get("expense_allocation_key") or None, f" {tag}")
            return True
        if action == "expense" and not item["is_credit"] and self.is_chairman(item):
            self.set_chairman_reimbursement(item, rule.get("expense_category") or "other",
                                            rule.get("expense_allocation_key") or None, f" {tag}")
            return True
        if action == "expense":
            self.set_expense(item, rule.get("expense_category") or "other", rule.get("expense_allocation_key") or None,
                             status=f"{CATEGORY_NAMES.get(rule.get('expense_category') or 'other')} {tag}")
            return True
        if not item["is_credit"]:
            # owner_payment / vklad dávají smysl jen pro příchozí platby
            item.update(rule_summary(None))
            item["match_source"] = None
            return False
        if action == "chairman_return":
            self.set_chairman_return(item, f" {tag}")
            return True
        if action in ("initial_deposit", "chairman_loan"):
            self.set_initial_deposit(item, chairman_loan=(action == "chairman_loan"))
            if not item["is_duplicate"]:
                item["status_text"] += f" {tag}"
            return True
        if action == "owner_payment":
            parts = self.split_by_rule(item["amount"], rule.get("split_json") or [], item["year"], item["month"])
            if not parts:
                item["matched_type"] = "apartment_payment"
                item["status_text"] = f"Pravidlo „{rule['name']}“ nelze použít (neplatné rozdělení) – vyberte byt"
                return True
            # Pravidlo podle účtu předsedy nesmí jako příspěvek zapsat i jeho vratku
            fixed = rule.get("match_amount") is not None or any(p.get("amount") for p in rule.get("split_json") or [])
            booked = all(self.dups.payment(a["id"], item["date"], v) for a, v in parts)
            if not fixed and not booked and self.try_chairman_return(item, [a for a, _ in parts]):
                item.update(rule_summary(None))
                return True
            self.set_owner_payment(item, parts, tag)
            return True
        item.update(rule_summary(None))
        item["match_source"] = None
        return False

    # ---------- Symbol bytu a skupiny bytů ----------
    def apartments_by_symbol(self, item) -> list:
        """Byty, jejichž symbol platba uvádí. Bez shody se zkusí číslo jednotky – to jen u bytu bez
        vyplněného symbolu, nebo když částka odpovídá jeho předpisu."""
        symbols = [s.lstrip("0") for s in (item["variable_symbol"], item["specific_symbol"]) if s.lstrip("0")]
        for symbol in symbols:
            found = [a for a in self.apartments if symbol in symbol_list(a.get("variable_symbol"))]
            if found:
                return found
        for symbol in symbols[:1]:
            for a in self.apartments:
                if symbol == str(a["unit_number"]) and (not symbol_list(a.get("variable_symbol")) or self.fits(item, a)):
                    return [a]
        return []

    def prefer_account(self, item, vs_apts, account_apts) -> bool:
        """Symbol má přednost před účtem. Výjimky: platba je už zapsaná u bytu podle účtu, jedna platba
        pokrývá všechny byty na účtu, nebo částka sedí jen na byt podle účtu (překlep v symbolu)."""
        if not account_apts:
            return False
        vs_ids, acc_ids = {a["id"] for a in vs_apts}, {a["id"] for a in account_apts}
        if vs_ids == acc_ids:
            return False
        amt = item["amount"]
        if any(self.dups.payment(a["id"], item["date"], amt) for a in account_apts if a["id"] not in vs_ids):
            return True
        totals = [self.presc.total(a["id"], item["year"], item["month"]) for a in account_apts]
        if vs_ids < acc_ids:
            return all(t > 0 for t in totals) and (abs(amt - sum(totals)) < 0.01 or bool(self.month_plan(account_apts, item)))
        return not (vs_ids & acc_ids) and any(t > 0 and abs(amt - t) < 0.01 for t in totals) \
            and not any(self.fits(item, a) for a in vs_apts)

    def match_group(self, item, apts, reason) -> bool:
        """Víc bytů se stejným účtem nebo symbolem: platba za všechny, za jeden z nich, nebo nic."""
        amt, year, month = item["amount"], item["year"], item["month"]
        totals = [self.presc.total(a["id"], year, month) for a in apts]
        if all(t > 0 for t in totals) and abs(amt - sum(totals)) < 0.01:
            self.set_split_payment(item, list(zip(apts, totals)), reason)
            return True
        if all(t <= 0 for t in totals):
            # Předpisy nejsou známé → rovným dílem
            equal = self.split_by_rule(amt, [{"apartment_id": a["id"], "share": 1} for a in apts], year, month)
            self.set_split_payment(item, equal, f"{reason}, rovným dílem")
            return True
        candidates = [a for a, t in zip(apts, totals) if t <= 0 or abs(amt - t) < 0.01]
        if not candidates:
            if self.set_months_payment(item, apts, reason):
                return True
            candidates = [a for a in apts if self.month_plan([a], item)]
        if not candidates:
            return False
        msg_norm = strip_accents(item["message"])
        chosen = next((a for a in candidates if re.search(rf"\bbyt\s*(c\.?\s*)?{a['unit_number']}\b", msg_norm)), None)
        if chosen:
            reason = "dle textu zprávy"
        else:
            chosen = next((a for a in candidates if self.month_is_free(a["id"], year, month)), candidates[0])
        self.set_single_payment(item, chosen, reason)
        return True

    # ---------- 2a–3b) Příchozí platba (kredit) ----------
    def match_credit(self, item, ops_year, ops_month):
        counter_acc = item["counter_account"]
        msg = item["message"]
        msg_norm = strip_accents(msg)
        amt = item["amount"]
        vs = item["variable_symbol"]
        tx_year, tx_month = item["year"], item["month"]
        apartments = self.apartments
        matching_apts = [a for a in apartments if counter_acc and match_account(counter_acc, a.get("owner_bank_account") or "")]

        # 2a) Vklad v měsíci zahájení hospodaření (bez ohledu na částku)
        if not matching_apts and INITIAL_DEPOSIT_WORD in msg_norm and (tx_year, tx_month) == (ops_year, ops_month):
            item["match_source"] = "text"
            self.set_initial_deposit(item)
            return

        def p_of(a):
            return self.presc.total(a["id"], tx_year, tx_month)

        # 2a') Vratka od předsedy (jeho převod, který není příspěvkem ani už zapsanou platbou)
        if (not vs and not any(self.dups.payment(a["id"], item["date"], amt) for a in apartments)
                and self.try_chairman_return(item, matching_apts)):
            return

        # 2b) Podle symbolu bytu nebo účtu vlastníka
        vs_apts = self.apartments_by_symbol(item)
        for apts, source in ((vs_apts, "vs"), (matching_apts, "account")):
            single = any(self.dups.payment(a["id"], item["date"], amt) for a in apts)
            if apts and not single and self.mark_group_duplicate(item, apts):
                item["match_source"] = source
                return
        if vs_apts and not self.prefer_account(item, vs_apts, matching_apts):
            item["match_source"] = "vs"
            reason = f"dle VS {vs}" if vs else f"dle SS {item['specific_symbol']}"
            booked = any(self.dups.payment(a["id"], item["date"], amt) for a in vs_apts)
            if not booked and not any(abs(amt - p_of(a)) < 0.01 for a in vs_apts) and self.try_settlement_payment(item, vs_apts, reason):
                return
            if len(vs_apts) == 1:
                self.set_single_payment(item, vs_apts[0], reason)
            elif not self.match_group(item, vs_apts, reason):
                self.set_single_payment(item, None, "")
                item["status_text"] = f"Symbol mají byty {', '.join(str(a['unit_number']) for a in vs_apts)} – vyberte byt nebo platbu rozdělte"
            return

        if matching_apts:
            reason = f"dle účtu ({counter_acc})"
            item["match_source"] = "account"
            if len(matching_apts) == 1:
                a = matching_apts[0]
                if self.dups.payment(a["id"], item["date"], amt) or self.fits(item, a):
                    self.set_single_payment(item, a, reason)
                    return
            elif self.match_group(item, matching_apts, reason):
                return
            if self.try_settlement_payment(item, matching_apts, reason):
                return
            item["match_source"] = None

        # 2d) Podle příjmení vlastníka (jen jednoznačná shoda a částka odpovídající předpisu)
        if msg_norm:
            by_name = []
            for a in apartments:
                owner = strip_accents((a.get("owner_name") or "").strip())
                last = owner.split()[-1] if owner else ""
                if len(last) >= 4 and re.search(rf"\b{re.escape(last)}\b", msg_norm) and (p_of(a) <= 0 or abs(amt - p_of(a)) < 0.01):
                    by_name.append(a)
            if len(by_name) == 1:
                item["match_source"] = "name"
                self.set_single_payment(item, by_name[0], "dle jména")
                return

        # 3) Neidentifikováno – částka odpovídá předpisu nějakého bytu → platba, byt vybere uživatel
        if not matching_apts and any(abs(amt - p_of(a)) < 0.01 for a in apartments if p_of(a) > 0):
            self.set_single_payment(item, None, "")
            return

        # 3b) Ostatní příchozí platby → provozní příjem
        category = self.sup.guess_category(strip_accents(msg + " " + counter_acc), credit=True)
        self.set_expense(item, category)
        if matching_apts and not item["is_duplicate"]:
            item["suggested_apartment_id"] = matching_apts[0]["id"]
            item["status_text"] += f" – z účtu vlastníka bytu {', '.join(str(a['unit_number']) for a in matching_apts)}, částka neodpovídá předpisu"

    # ---------- Odchozí platba (debet) ----------
    def match_debit(self, item):
        counter_acc = item["counter_account"]
        msg = item["message"]
        amt = item["amount"]
        sup = self.sup
        dup_exp = self.dups.expense(item["date"], amt, strip_accents(msg))
        supplier_acc = any(acc and match_account(counter_acc, acc) for acc in (sup.elec_acc, sup.water_acc))
        if not dup_exp and not supplier_acc and self.is_chairman(item):
            item["match_source"] = "chairman"
            self.set_chairman_reimbursement(item, self.debit_category(strip_accents(msg)))
            return
        matched_exp = None
        if not dup_exp:
            matched_exp = self.take_unreimbursed(amt)

        if matched_exp:
            item["matched_type"] = "chairman_reimbursement"
            item["match_source"] = "reimbursement"
            item["reimburse_expense_id"] = matched_exp["id"]
            item["status_text"] = f"Proplacení předsedovi: {matched_exp['description']}"
            item["selected"] = True
            return

        text_norm = strip_accents(msg + " " + counter_acc)
        item["matched_type"] = "supplier_expense"
        if (sup.elec_acc and match_account(counter_acc, sup.elec_acc)) or any(k in text_norm for k in sup.elec_kw):
            item["match_source"] = "supplier"
            item["suggested_category"] = "electricity"
            item["suggested_category_name"] = CATEGORY_NAMES["electricity"]
            item["supplier"] = sup.elec_name
            item["status_text"] = f"Elektřina – {sup.elec_name}" + (f" ({sup.elec_acc})" if sup.elec_acc else "")
        elif (sup.water_acc and match_account(counter_acc, sup.water_acc)) or any(k in text_norm for k in sup.water_kw + ["vodne", "stocne", "vodovody"]):
            item["match_source"] = "supplier"
            item["suggested_category"] = "water"
            item["suggested_category_name"] = CATEGORY_NAMES["water"]
            item["supplier"] = sup.water_name
            item["status_text"] = f"Vodné a stočné – {sup.water_name}" + (f" ({sup.water_acc})" if sup.water_acc else "")
        elif (sup.bank_fee > 0 and abs(amt - sup.bank_fee) < 0.01) or any(k in text_norm for k in KW_BANK_FEE_DEBIT):
            item["match_source"] = "bank_fee"
            item["suggested_category"] = "bank_fee"
            item["suggested_category_name"] = f"Vedení účtu ({sup.bank_name})"
            item["supplier"] = sup.bank_name
            item["status_text"] = f"Poplatek za vedení účtu ({amt:g} Kč)"
        else:
            cat = self.debit_category(text_norm)
            item["suggested_category"] = cat
            item["suggested_category_name"] = CATEGORY_NAMES[cat]
            item["supplier"] = msg or "Dodavatel / Provoz"
            item["status_text"] = f"Náklad SVJ ({item['suggested_category_name']})"
        self.mark_debit_duplicate(item, dup_exp)


def analyze_bank_transactions(conn, transactions: list, filename) -> dict:
    """Spáruje bankovní pohyby s byty, náklady a výdaji předsedy a vrátí náhled pro potvrzení."""
    svj = dict(conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone())
    # Počátek plateb: nejstarší pohyb ve výpisu (pro náhled) a datum zahájení hospodaření z nastavení SVJ
    all_dates = [t["date"] for t in transactions if parse_date(t.get("date"))]
    ops_start_dt = parse_date(svj.get("operations_start_date"))
    earliest_date = min(all_dates) if all_dates else (svj.get("operations_start_date") or datetime.now().strftime("%Y-%m-%d"))
    earliest_dt = parse_date(earliest_date) or ops_start_dt or datetime.now()
    start_month, start_year = earliest_dt.month, earliest_dt.year
    # Měsíc zahájení hospodaření (rozhoduje o rozpoznání „vkladu“ bez explicitního textu 1. vklad)
    ops_dt = ops_start_dt or earliest_dt
    ops_year, ops_month = ops_dt.year, ops_dt.month
    an = _Analyzer(conn, svj, start=(ops_year, ops_month))

    analyzed_items = []
    for idx, tx in enumerate(transactions):
        date_str = tx.get("date") or earliest_date
        dt = parse_date(date_str)
        tx_year, tx_month = (dt.year, dt.month) if dt else (start_year, start_month)
        item = _base_item(idx, tx, date_str, tx_year, tx_month)

        # 1) Uživatelská pravidla
        tx_view = {"amount": item["amount"], "is_credit": item["is_credit"], "counter_account": item["counter_account"],
                   "message": item["message"], "variable_symbol": item["variable_symbol"]}
        rule = next((r for r in an.rules if rule_matches(r, tx_view)
                     and (item["is_credit"] or r["action"] in ("expense", "chairman_reimbursement", "ignore"))), None)
        if not (rule and an.apply_rule(item, rule)):
            if item["is_credit"]:
                an.match_credit(item, ops_year, ops_month)
            else:
                an.match_debit(item)
        analyzed_items.append(item)

    # Souhrn zůstatku z výpisu pro okamžitou vizuální kontrolu
    init_in_file = sum(i["amount"] for i in analyzed_items if i["matched_type"] == "initial_deposit")
    credits_in_file = sum(i["amount"] for i in analyzed_items if i["is_credit"] and i["matched_type"] != "initial_deposit")
    debits_in_file = sum(i["amount"] for i in analyzed_items if not i["is_credit"])
    base_init = init_in_file if init_in_file > 0 else float(svj.get("initial_bank_balance") or 0.0)
    statement_final_balance = round(base_init + credits_in_file - debits_in_file, 2)
    duplicates_count = sum(1 for i in analyzed_items if i.get("is_duplicate"))

    return {
        "filename": filename,
        "total_items": len(analyzed_items),
        "duplicates_count": duplicates_count,
        "detected_start_date": earliest_date,
        "detected_start_month": start_month,
        "operations_start_date": svj.get("operations_start_date"),
        "rules_count": len(an.rules),
        "rules_matched_count": sum(1 for i in analyzed_items if i.get("matched_rule_id")),
        "statement_summary": {
            "initial_deposit": round(base_init, 2),
            "total_credits": round(credits_in_file, 2),
            "total_debits": round(debits_in_file, 2),
            "statement_final_balance": statement_final_balance,
            "current_db_bank_balance": an.current_db_bank_balance
        },
        "chairman_expenses": an.chairman_expenses,
        "items": analyzed_items
    }
