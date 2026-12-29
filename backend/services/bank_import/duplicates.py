"""Detekce duplicit proti již zaúčtovaným platbám a nákladům.

Každý existující záznam lze „spotřebovat“ jen jednou (`consume_*`), takže dva stejné pohyby
ve výpisu se proti jednomu záznamu v DB neoznačí oba jako duplicita."""
from datetime import date

from services.bank_rules import strip_accents


class DuplicateIndex:
    def __init__(self, payments, expenses, returns=()):
        self.payments = list(payments)
        # Výdaj předsedy se na účtu projeví až proplacením – s datem převodu a včetně přeplatku
        self.expenses = [e for e in expenses if e.get("payer") != "chairman" or e.get("chairman_reimbursed") == 1]
        self.returns = list(returns)

    @staticmethod
    def _date(e):
        return (e.get("reimbursement_date") or e.get("date")) if e.get("payer") == "chairman" else e.get("date")

    @staticmethod
    def _amount(e):
        return float(e.get("amount") or 0) + float(e.get("overpaid") or 0)

    @staticmethod
    def _near(a, b, days=10):
        try:
            return abs((date.fromisoformat(a) - date.fromisoformat(b)).days) <= days
        except (TypeError, ValueError):
            return False

    # ---------- Převody předsedy (ručně zapsané datum nemusí přesně sedět s výpisem) ----------
    def manual_reimbursement(self, date_str, amt):
        return next((e for e in self.expenses
                     if e.get("payer") == "chairman" and "import" not in (e.get("reimbursement_note") or "")
                     and abs(self._amount(e) - amt) < 0.01 and self._near(self._date(e), date_str)), None)

    def chairman_return(self, date_str, amt):
        same = [r for r in self.returns if abs(float(r["amount"]) - amt) < 0.01]
        return next((r for r in same if r["date"] == date_str), None) \
            or next((r for r in same if self._near(r["date"], date_str)), None)

    def consume_return(self, r):
        self.returns.remove(r)

    # ---------- Platby vlastníků ----------
    def payment(self, apt_id, date_str, amount, exclude=()):
        return next((
            p for p in self.payments
            if p.get("payment_date") == date_str and p.get("apartment_id") == apt_id
            and abs(float(p.get("amount") or 0) - amount) < 0.01 and not any(p is e for e in exclude)
        ), None)

    def payment_by_note(self, date_str, amount, msg_norm):
        """Platba se stejným datem a částkou, jejíž poznámka obsahuje začátek zprávy pohybu."""
        return next((
            p for p in self.payments
            if p.get("payment_date") == date_str and abs(float(p.get("amount") or 0) - amount) < 0.01
            and msg_norm and msg_norm[:12] in strip_accents(p.get("note") or "")
        ), None)

    def payment_group(self, apt_ids, date_str, amount):
        """Platba rozepsaná dřív na víc měsíců nebo bytů: záznamy ze stejného dne dávají dohromady její částku."""
        same_day = [p for p in self.payments if p.get("payment_date") == date_str and p.get("apartment_id") in apt_ids]
        total = sum(float(p.get("amount") or 0) for p in same_day)
        return same_day if len(same_day) > 1 and abs(total - amount) < 0.01 else []

    def consume_payment(self, p):
        self.payments.remove(p)

    # ---------- Náklady (kladné) a provozní příjmy (záporné částky v expenses) ----------
    def expense(self, date_str, amt, msg_norm):
        dup = next((e for e in self.expenses
                    if self._date(e) == date_str and abs(self._amount(e) - amt) < 0.01
                    and msg_norm and strip_accents(e.get("description") or "") == msg_norm), None)
        if not dup:
            dup = next((e for e in self.expenses
                        if self._date(e) == date_str and abs(self._amount(e) - amt) < 0.01), None)
        return dup

    def income(self, date_str, amt, msg_norm):
        return next((e for e in self.expenses
                     if self._date(e) == date_str and abs(self._amount(e) + amt) < 0.01
                     and (strip_accents(e.get("description") or "") == msg_norm or not msg_norm)), None) \
            or next((e for e in self.expenses
                     if self._date(e) == date_str and abs(self._amount(e) + amt) < 0.01), None)

    def consume_expense(self, e):
        self.expenses.remove(e)
