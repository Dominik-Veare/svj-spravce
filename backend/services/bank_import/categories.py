"""Odhad kategorie nákladu / příjmu z textu pohybu a klíčová slova dodavatelů ze svj_info."""
from bank_parser import normalize_account
from services.bank_rules import strip_accents

# Obecná klíčová slova kategorií (bez diakritiky) – nejsou vázaná na konkrétní osoby ani dodavatele
KW_ELECTRICITY = ["elektr"]
KW_WATER = ["vodne", "stocne", "vodovody", "vodn", "stocn", "voda"]
KW_BANK_FEE_DEBIT = ["vedeni uctu", "poplatek za vedeni", "cena za vedeni"]
KW_BANK_FEE_CREDIT = ["poplat", "vedeni uctu"]
KW_INSURANCE = ["pojist"]
KW_INSPECTION = ["reviz", "posudek", "prukaz", "komin", "hasic"]
KW_SERVICES = ["kontejner", "uklid", "sprava"]
KW_MATERIAL = ["nakup", "naradi", "pisek", "kabel", "tabulka", "hydrant", "zarovk", "sul", "cistic"]
INITIAL_DEPOSIT_WORD = "vklad"
_GENERIC_NAME_WORDS = {"sro", "s.r.o", "s.r.o.", "as", "a.s", "a.s.", "spol", "prodej", "akciova", "spolecnost", "company"}


def name_keywords(name: str) -> list:
    """Z názvu dodavatele (např. „ČEZ PRODEJ, A.S.“) vybere hledaná slova bez diakritiky („cez“)."""
    words = [w.strip(".,;:-") for w in strip_accents(name or "").replace(",", " ").split()]
    words = [w for w in words if len(w) >= 3 and w not in _GENERIC_NAME_WORDS]
    return words[:1]


def account_keywords(acc: str) -> list:
    """Základní číslo účtu dodavatele (bez předčíslí a kódu banky) – hledá se i ve zprávě."""
    norm = normalize_account(acc or "")
    base = norm.split("/")[0].split("-")[-1] if norm else ""
    return [base] if len(base) >= 5 else []


class Suppliers:
    """Dodavatelé energií a banka z nastavení SVJ (svj_info.supplier_*, bank_*)."""

    def __init__(self, svj: dict):
        self.elec_acc = svj.get("supplier_electricity_account") or ""
        self.elec_name = svj.get("supplier_electricity_name") or "Dodavatel elektřiny"
        self.water_acc = svj.get("supplier_water_account") or ""
        self.water_name = svj.get("supplier_water_name") or "Dodavatel vody"
        self.bank_fee = float(svj.get("bank_monthly_fee") or 0.0)
        self.bank_name = svj.get("bank_name") or "Banka"
        self.elec_kw = name_keywords(self.elec_name) + account_keywords(self.elec_acc)
        self.water_kw = name_keywords(self.water_name) + account_keywords(self.water_acc)
        self.bank_kw = name_keywords(self.bank_name)

    def guess_category(self, text_norm: str, credit: bool) -> str:
        if any(k in text_norm for k in self.elec_kw + KW_ELECTRICITY):
            return "electricity"
        if any(k in text_norm for k in self.water_kw + KW_WATER):
            return "water"
        if any(k in text_norm for k in (KW_BANK_FEE_CREDIT + self.bank_kw if credit else KW_BANK_FEE_DEBIT)):
            return "bank_fee"
        if any(k in text_norm for k in KW_INSURANCE):
            return "insurance"
        if any(k in text_norm for k in KW_INSPECTION):
            return "inspection"
        if any(k in text_norm for k in KW_SERVICES):
            return "services"
        if any(k in text_norm for k in KW_MATERIAL):
            return "material"
        return "repair_maintenance"
