"""Čtení výpisů v CSV z libovolné české banky.

Banky používají různé názvy, pořadí i počet sloupců. Sloupce se proto poznávají podle významu
hlavičky (bez diakritiky a velikosti písmen), ne podle konkrétní banky. Nad hlavičkou může být
úvodní blok s údaji o účtu. Řádky bez platného data nebo částky (součty) se přeskočí.
"""
import csv
import io
import re
import unicodedata
from datetime import date
from typing import Any, Dict, List, Optional

from bank_accounts import find_symbol, match_account, normalize_account

DATE_WORDS = ("datum", "date", "valuta", "splatnost")
AMOUNT_WORDS = ("castka", "objem", "amount", "suma", "obrat")
CREDIT_WORDS = ("kredit", "credit", "prijem", "prijmy", "pripsano", "ve prospech")
DEBIT_WORDS = ("debet", "debit", "vydej", "vydaj", "odepsano", "na vrub")
COUNTER_WORDS = ("protiucet", "protiuct", "protistran", "odesilatel", "platce", "partner", "counterparty", "prijemc", "payee", "payer")
ACCOUNT_WORDS = ("ucet", "uct", "konto", "cislo", "account", "iban")
NAME_WORDS = ("nazev", "jmeno", "majitel", "name", "obchodnik", "merchant")
TEXT_WORDS = ("zprava", "poznamka", "popis", "informace", "detail", "avizo", "ucel", "text", "sdeleni",
              "misto", "uzivatelska identifikace", "message", "description", "note", "reference")
OWN_WORDS = ("vlastni", "svj", "own")
# Které datum použít, když jich je víc (datum zaúčtování = datum na účtu)
DATE_PRIORITY = ("zauct", "book", "proved", "uskutec", "pohyb", "transak", "splatn")
DEBIT_VALUES = ("odchoz", "debet", "debit", "dbit", "vydej", "vydaj", "na vrub", "odepsan")


def plain(text: str) -> str:
    """Hlavička / hodnota bez diakritiky, malými písmeny, bez podtržítek a křížků."""
    s = "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c)).lower()
    return re.sub(r"[\s_#\"]+", " ", s).strip()


def has(text: str, words) -> bool:
    return any(w in text for w in words)


def parse_amount(raw: str) -> Optional[float]:
    """'10 760,60', '1.234,50 Kč', '+5000', '39,00-' → číslo. Běžný text (např. '1. vklad') → None."""
    s = re.sub(r"[\s\xa0\u202f\"']", "", raw or "").replace("\u2212", "-").replace("\u2013", "-")
    s = re.sub(r"^([+-]?)(?:CZK|Kč|EUR|USD)", r"\1", s, flags=re.IGNORECASE)
    s = re.sub(r"(?:CZK|Kč|EUR|USD)$", "", s, flags=re.IGNORECASE)
    if s.endswith("-"):
        s = "-" + s[:-1]
    elif s.endswith("+"):
        s = s[:-1]
    if "." in s and "," in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    else:
        s = s.replace(",", ".")
    return float(s) if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", s) else None


def parse_date(raw: str) -> str:
    """Datum v obvyklých zápisech → RRRR-MM-DD ('' = není to platné datum)."""
    text = (raw or "").strip()
    m = re.search(r"(?<!\d)(\d{1,2})[-./]\s*(\d{1,2})[-./]\s*(\d{4}|\d{2})(?!\d)", text)
    if m:
        d, mth, y = (int(x) for x in m.groups())
    else:
        m = re.search(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text) or re.match(r"(\d{4})(\d{2})(\d{2})(?!\d)", text)
        if not m:
            return ""
        y, mth, d = (int(x) for x in m.groups())
    try:
        return date(y + 2000 if y < 100 else y, mth, d).isoformat()
    except ValueError:
        return ""


_ACCOUNT_RE = re.compile(r"(?:\d{0,6}-)?\d{2,16}(?:/\d{3,4})?|[A-Z]{2}\d{2}[A-Z0-9]{10,30}", re.IGNORECASE)


def looks_like_account(value: str) -> bool:
    v = re.sub(r"\s", "", value or "")
    return bool(_ACCOUNT_RE.fullmatch(v)) and bool(re.search(r"[1-9]", v))


def _detect_delimiter(content: str) -> str:
    lines = [line for line in content[:8000].splitlines() if line.strip()][:40]
    headers = [line for line in lines if has(plain(line), DATE_WORDS) and has(plain(line), AMOUNT_WORDS + CREDIT_WORDS)]
    counts = {d: max((line.count(d) for line in (headers or lines[:10])), default=0) for d in (";", "\t", "|", ",")}
    return next((d for d in (";", "\t", "|", ",") if counts[d] >= 2), ";")


class _Columns:
    """Význam sloupců podle hlavičky (seznamy indexů v pořadí, v jakém se mají zkoušet)."""

    def __init__(self, header: List[str]):
        h = list(enumerate(header))

        def date_rank(name):
            return next((i for i, w in enumerate(DATE_PRIORITY) if w in name), len(DATE_PRIORITY))

        dates = [(i, k) for i, k in h if has(k, DATE_WORDS)]
        self.date = [i for i, k in sorted(dates, key=lambda x: (date_rank(x[1]), x[0]))]

        amounts = [(i, k) for i, k in h if has(k, AMOUNT_WORDS) and not has(k, (
            "poplat", "fee", "zustat", "balance", "puvodni", "original", "cizi", "kurz", "mene obchodu", "mene transakce"))]
        main = ("castka", "objem", "suma", "amount", "castka v mene uctu", "zauctovana castka", "castka (czk)", "castka czk")
        self.amount = [i for i, k in sorted(amounts, key=lambda x: (x[1] not in main, x[0]))]
        text_like = ("prijemc", "zprava", "nazev", "jmeno", "uct", "ucet", "popis", "datum", "/")
        self.credit = [i for i, k in h if has(k, CREDIT_WORDS) and not has(k, text_like)]
        self.debit = [i for i, k in h if has(k, DEBIT_WORDS) and not has(k, text_like)]
        self.direction = [i for i, k in h if "smer" in k.split() or "direction" in k or k in (
            "d/k", "kod uctovani", "typ pohybu", "strana", "debet/kredit", "kredit/debet", "credit/debit")]

        self.vs = [i for i, k in h if "variabil" in k or "variable" in k or "vs" in k.split()]
        self.ss = [i for i, k in h if "specific" in k or "ss" in k.split()]

        bank = [(i, k) for i, k in h if has(k, ("kod banky", "bank code", "smerovy kod")) or (
            "banka" in k.split() and has(k, COUNTER_WORDS) and "nazev" not in k)]
        self.bank = [i for i, _ in bank]
        skip = set(self.bank) | set(self.date) | set(self.amount)
        counter = [(i, k) for i, k in h if i not in skip and has(k, COUNTER_WORDS) and not has(k, OWN_WORDS)]
        self.account = [i for i, k in counter if not has(k, NAME_WORDS + TEXT_WORDS) or "iban" in k]
        # Hlavička „Číslo účtu“ bez upřesnění: může být vlastní i cizí – rozhodne se podle obsahu
        self.maybe_account = [i for i, k in h if i not in skip and i not in self.account and has(k, ACCOUNT_WORDS)
                              and not has(k, NAME_WORDS + TEXT_WORDS + OWN_WORDS + ("mena", "typ", "zustat"))]
        self.name = [i for i, k in counter if has(k, NAME_WORDS) and not has(k, ("banky", "bank name"))]
        self.name += [i for i in self.account if not has(header[i], ("cislo", "iban", "number"))]
        self.name += [i for i, k in h if has(k, ("obchodnik", "merchant")) and i not in self.name]
        self.text = [i for i, k in h if has(k, TEXT_WORDS) and "system" not in k and i not in self.name
                     and i not in skip and i not in self.account]
        self.type = [i for i, k in h if has(k, ("systemovy popis", "oznaceni operace")) or k == "typ" or k.startswith((
            "typ transakce", "typ uhrady", "typ operace", "typ platby"))]


def _is_header(cells: List[str]) -> bool:
    return (len([c for c in cells if c]) >= 3 and any(has(c, DATE_WORDS) for c in cells)
            and any(has(c, AMOUNT_WORDS + CREDIT_WORDS + DEBIT_WORDS) for c in cells))


def _clean_cell(cell: Optional[str]) -> str:
    """Odstraní i zápis ="00123", kterým banky brání Excelu mazat úvodní nuly."""
    c = (cell or "").strip()
    m = re.fullmatch(r'="?(.*?)"?', c)
    return (m.group(1) if m else c).strip("' ")


def parse_csv(content: str, own_account: str = "") -> List[Dict[str, Any]]:
    """Pohyby z CSV. Vrací [], pokud soubor nemá hlavičku s datem a částkou."""
    clean = content.lstrip("\ufeff").strip()
    rows, header, cols = [], None, None
    for raw in csv.reader(io.StringIO(clean), delimiter=_detect_delimiter(clean)):
        row = [_clean_cell(c) for c in raw]
        if header is None:
            cells = [plain(c) for c in row]
            if _is_header(cells):
                header, cols = cells, _Columns(cells)
        elif any(row):
            rows.append(row)
    if not header:
        return []

    def is_own(value):
        return bool(own_account) and match_account(value, own_account)

    # Nejednoznačné „Číslo účtu“: u víc řádků pořád stejná hodnota = vlastní účet SVJ
    maybe = []
    for i in cols.maybe_account:
        values = {r[i] for r in rows if i < len(r) and r[i]}
        if len(values) > 1 or (values and not cols.account and not is_own(next(iter(values))) and len(rows) == 1):
            maybe.append(i)

    out = []
    for row in rows:
        def cell(i):
            return row[i] if i < len(row) else ""

        def first(indexes):
            return next((cell(i) for i in indexes if cell(i)), "")

        day = next((d for d in (parse_date(cell(i)) for i in cols.date) if d), "")
        if not day:
            continue

        amount, credit, signed = 0.0, True, False
        for i in cols.amount:
            value = parse_amount(cell(i))
            if value:
                amount, credit = abs(value), value > 0
                signed = value < 0 or "+" in cell(i)
                break
        if not amount:
            for indexes, is_credit in ((cols.credit, True), (cols.debit, False)):
                value = parse_amount(first(indexes))
                if value and not amount:
                    amount, credit, signed = abs(value), is_credit, True
        if not amount:
            continue
        if not signed:
            direction = plain(first(cols.direction))
            if direction in ("d", "-", "1") or direction.startswith(DEBIT_VALUES):
                credit = False

        account = next((cell(i) for i in cols.account + maybe if looks_like_account(cell(i)) and not is_own(cell(i))), "")
        if account and "/" not in account and not re.match(r"[A-Za-z]", account):
            code = first(cols.bank)
            if re.fullmatch(r"\d{1,4}", code) and int(code):
                account = f"{account}/{code.zfill(4)}"
        if not account:
            # Účet uvedený jen v textu některé buňky
            for c in row:
                m = re.search(r"(?<![\d/-])(?:\d{1,6}-)?\d{2,10}/\d{4}(?!\d)|\bCZ\d{22}\b", c, re.IGNORECASE)
                if m and not is_own(m.group(0)):
                    account = m.group(0)
                    break

        parts: List[str] = []
        for i in cols.name + cols.text:
            value = cell(i)
            if value and value not in parts and not (i in cols.account and looks_like_account(value)):
                parts.append(value)
        if not parts and first(cols.type):
            parts.append(first(cols.type))
        message = " - ".join(parts)

        vs = re.sub(r"\D", "", first(cols.vs)).lstrip("0") or find_symbol(message, "VS")
        ss = re.sub(r"\D", "", first(cols.ss)).lstrip("0") or find_symbol(message, "SS")
        out.append({
            "date": day,
            "amount": round(amount, 2),
            "is_credit": credit,
            "variable_symbol": vs,
            "specific_symbol": ss,
            "counter_account": normalize_account(account),
            "message": message.strip(),
        })
    return out
