"""Čtení bankovních výpisů. Hlavní vstup je `parse_bank_file`, který sám pozná formát:

- ABO / GPC      – tento soubor (nabízí ho prakticky všechny české banky),
- CSV            – bank_csv.py (sloupce se poznávají podle významu, ne podle banky),
- camt.053, MT940 – bank_xml_mt.py,
- vložený text z internetového bankovnictví – tento soubor.
"""
import re
from datetime import datetime
from typing import List, Dict, Any

from bank_accounts import find_symbol, match_account, normalize_account  # noqa: F401 (používají i ostatní moduly)
from bank_csv import parse_amount as _parse_amount_cell, parse_csv
from bank_xml_mt import is_camt, is_mt940, parse_camt, parse_mt940


def _mod11_ok(prefix: str, number: str) -> bool:
    """Kontrola čísla českého účtu (vážený součet předčíslí i čísla musí být dělitelný 11)."""
    weights = (6, 3, 7, 9, 10, 5, 8, 4, 2, 1)
    return int(number) > 0 and all(
        sum(w * int(d) for w, d in zip(weights[-len(part):], part)) % 11 == 0 for part in (prefix, number))


# Vnitřní formát čísla účtu, který část bank (např. KB) v ABO používá: na pozici i je číslice N(x) běžného zápisu
# (N1–N6 předčíslí, N7–N16 číslo). Ostatní banky (např. Fio) zapisují účet běžně.
_ABO_INTERNAL_ORDER = (16, 14, 15, 12, 7, 8, 9, 10, 11, 13, 1, 2, 3, 4, 5, 6)


def _abo_account(raw: str, internal: bool):
    """16 číslic ze záznamu → (předčíslí, číslo účtu)."""
    if internal:
        digits = [""] * 16
        for ch, pos in zip(raw, _ABO_INTERNAL_ORDER):
            digits[pos - 1] = ch
        raw = "".join(digits)
    return raw[:6], raw[6:]


def _abo_uses_internal_format(lines: List[str]) -> bool:
    """Pozná zápis účtů podle toho, který výklad dává více platných čísel (mod 11)."""
    accounts = {l[3:19] for l in lines if l[:3] in ("074", "075")} | {l[19:35] for l in lines if l[:3] == "075"}
    accounts = [a for a in accounts if re.fullmatch(r"\d{16}", a) and int(a) > 0]
    plain = sum(_mod11_ok(*_abo_account(a, False)) for a in accounts)
    internal = sum(_mod11_ok(*_abo_account(a, True)) for a in accounts)
    return internal > plain


def _abo_date(raw: str) -> str:
    """DDMMRR → RRRR-MM-DD ('' = nevyplněno / neplatné)."""
    try:
        return datetime.strptime(raw, "%d%m%y").strftime("%Y-%m-%d")
    except ValueError:
        return ""


def parse_abo_gpc(content: str) -> List[Dict[str, Any]]:
    """
    Výpis ve formátu ABO / GPC (české banky), záznamy s pevnou délkou:
    074 = obratová věta (účet, datum účtování), 075 = pohyb, 078 / 079 = text zprávy (AV pole).
    Pozice v komentářích jsou od 1 jako v dokumentaci bank.
    """
    transactions = []
    lines = [l.rstrip("\r\n") for l in content.lstrip("\ufeff").splitlines()]
    internal = _abo_uses_internal_format(lines)
    statement_date = ""
    current_tx = None

    for line in lines:
        kind = line[:3]
        if kind == "074":
            statement_date = _abo_date(line[108:114])          # 109–114 datum účtování
            current_tx = None
        elif kind == "075":
            current_tx = None
            amount_raw, code = line[48:60], line[60:61]        # 49–60 částka v haléřích, 61 kód účtování
            if not amount_raw.isdigit() or code not in ("1", "2", "4", "5"):
                continue
            vs = line[61:71].strip().lstrip("0")               # 62–71 variabilní symbol
            counter_account = ""
            raw_acc, bank_code = line[19:35], line[73:77]      # 20–35 protiúčet, 74–77 kód banky
            if raw_acc.isdigit() and int(raw_acc) > 0:
                prefix, number = (p.lstrip("0") for p in _abo_account(raw_acc, internal))
                counter_account = f"{prefix}-{number}" if prefix else number
                if bank_code.isdigit() and int(bank_code) > 0:
                    counter_account += f"/{bank_code}"
            current_tx = {
                # 123–128 datum odepsání / splatnosti, 92–97 valuta, jinak datum výpisu
                "date": (_abo_date(line[122:128]) or _abo_date(line[91:97]) or statement_date
                         or datetime.now().strftime("%Y-%m-%d")),
                "amount": round(int(amount_raw) / 100.0, 2),
                # 1 debet, 2 kredit, 4 storno debetu (peníze zpět), 5 storno kreditu
                "is_credit": code in ("2", "4"),
                "variable_symbol": vs,
                "specific_symbol": line[81:91].strip().lstrip("0"),  # 82–91 specifický symbol
                "counter_account": normalize_account(counter_account),
                "message": line[97:117].strip(),               # 98–117 název protistrany
                "raw_type": code,
            }
            if code in ("4", "5"):
                current_tx["message"] = f"STORNO {current_tx['message']}".strip()
            transactions.append(current_tx)
        elif kind in ("078", "079") and current_tx:
            text = " ".join(line[3:].split())
            if text:
                current_tx["message"] = f"{current_tx['message']} {text}".strip()

    return transactions

def parse_text(content: str) -> List[Dict[str, Any]]:
    """
    Inteligentní parser pro text zkopírovaný z internetového bankovnictví (web / mobil).
    Podporuje jak jednořádkové tabulkové výpisy, tak víceřádkové bloky (karty plateb).
    """
    clean = content.lstrip('\ufeff').strip()
    lines = [l.strip() for l in clean.splitlines() if l.strip()]
    if not lines:
        return []

    # 1. Nejprve zkontrolujeme, zda jde o jednořádkové záznamy (datum a částka na stejném řádku)
    single_line_txs = []
    for line in lines:
        d_m = re.search(r'\b(\d{1,2})\.\s*(\d{1,2})\.(?:\s*(\d{4}))?', line)
        if not d_m:
            continue

        # Číslo účtu
        acc_m = re.search(r'(\b\d{0,6}-?\d{2,10}\/\d{4}\b)', line)
        if not acc_m:
            acc_m = re.search(r'\b(CZ\d{22})\b', line, re.IGNORECASE)
        counter_acc = normalize_account(acc_m.group(1)) if acc_m else ""

        # Pracovní kopie řádku bez data a čísla účtu pro bezpečné hledání částky
        line_clean = line.replace(d_m.group(0), ' ')
        if acc_m:
            line_clean = line_clean.replace(acc_m.group(0), ' ')

        # Hledáme částku (podpora 1 i 2 desetinných míst, např. 10760,6 nebo 10 760,60 Kč)
        # Ignorujeme řadové číslovky jako "1. vklad"
        a_m = re.search(r'([+-]?\s*\d+(?:[\s\xa0]\d{3})*(?:[,\.]\d{1,2})?)\s*(?:CZK|Kč)\b', line_clean, re.IGNORECASE)
        if not a_m:
            a_m = re.search(r'(?<![\d\.])([+-]?\d+(?:[\s\xa0]\d{3})*[,\.]\d{1,2})(?!\s*\.\s*\w|[,\.\d])', line_clean)
        if not a_m:
            a_m = re.search(r'(?:^|\t|;)([+-]?\s*\d+(?:[\s\xa0]\d{3})*(?:[,\.]\d{1,2})?)\s*$', line_clean)

        if d_m and a_m:
            d = d_m.group(1).zfill(2)
            m = d_m.group(2).zfill(2)
            y = d_m.group(3) if d_m.group(3) else str(datetime.now().year)
            date_str = f"{y}-{m}-{d}"
            
            amt_val = 0.0
            is_credit = True
            parsed_num = _parse_amount_cell(a_m.group(1))
            if parsed_num is not None:
                amt_val = abs(parsed_num)
                is_credit = ('-' not in a_m.group(1))
                
            # VS a zpráva
            text_rem = line_clean.replace(a_m.group(0), ' ')
            text_rem = re.sub(r'\b(?:CZK|Kč)\b', ' ', text_rem, flags=re.IGNORECASE)
            
            vs = ""
            vs_m = re.search(r'(?:vs|variabilní\s*symbol)[:\s]*(\d+)', text_rem, re.IGNORECASE)
            if vs_m:
                vs = vs_m.group(1).lstrip('0')
                text_rem = text_rem.replace(vs_m.group(0), ' ')
                
            msg = re.sub(r'\s+', ' ', text_rem).strip(' -;\t')
            
            if amt_val > 0:
                single_line_txs.append({
                    "date": date_str,
                    "amount": round(amt_val, 2),
                    "is_credit": is_credit,
                    "variable_symbol": vs,
                    "counter_account": counter_acc,
                    "message": msg
                })

    if len(single_line_txs) > 0:
        return single_line_txs

    # 2. Víceřádkové bloky (karty plateb)
    transactions = []
    current_tx = None
    
    for line in lines:
        # Hledáme řádek s datem oddělující transakce (např. "10. 3.", "10.03.2026", "10. 3. 2026")
        date_match = re.match(r'^(\d{1,2})\.\s*(\d{1,2})\.(?:\s*(\d{4}))?$', line)
        if not date_match and len(line) <= 20:
            date_match = re.search(r'^(\d{1,2})\.\s*(\d{1,2})\.(?:\s*(\d{4}))?$', line.strip())
            
        if date_match and (current_tx is None or current_tx.get("amount", 0) > 0 or len(line) <= 15):
            if current_tx and current_tx.get("amount", 0) > 0:
                transactions.append(current_tx)
                
            d = date_match.group(1).zfill(2)
            m = date_match.group(2).zfill(2)
            y = date_match.group(3) if date_match.group(3) else str(datetime.now().year)
            date_formatted = f"{y}-{m}-{d}"
            
            current_tx = {
                "date": date_formatted,
                "amount": 0.0,
                "is_credit": True,
                "variable_symbol": "",
                "counter_account": "",
                "message": ""
            }
            continue
            
        if not current_tx:
            current_tx = {
                "date": datetime.now().strftime("%Y-%m-%d"),
                "amount": 0.0,
                "is_credit": True,
                "variable_symbol": "",
                "counter_account": "",
                "message": ""
            }
            
        # 1. Hledáme číslo účtu NEJPRVE (aby pomlčka v předčíslí např. 19-987654321/0800 nebyla považována za znaménko mínus)
        acc_match = re.search(r'(\b\d{0,6}-?\d{2,10}\/\d{4}\b)', line)
        if not acc_match:
            acc_match = re.search(r'\b(CZ\d{22})\b', line, re.IGNORECASE)
        if acc_match and not current_tx["counter_account"]:
            current_tx["counter_account"] = normalize_account(acc_match.group(1))
            line = line.replace(acc_match.group(1), '').strip()
            if not line:
                continue

        # 2. Hledáme částku (např. "+10 760,60 CZK", "10760,6 Kč", "-1250,50", "+5 000,00")
        # Řádek s textem jako "JAN VZOROVÝ - 1. vklad" NESMÍ být vyhodnocen jako částka -1 Kč!
        amt_match = re.match(r'^\s*([+-]?)\s*(\d+(?:[\s\xa0]\d{3})*(?:[,\.]\d{1,2})?)\s*(?:CZK|Kč)?\s*$', line, re.IGNORECASE)
        if not amt_match and ('czk' in line.lower() or 'kč' in line.lower()):
            amt_match = re.search(r'([+-]?)\s*(\d+(?:[\s\xa0]\d{3})*(?:[,\.]\d{1,2})?)\s*(?:CZK|Kč)\b', line, re.IGNORECASE)

        if amt_match:
            sign = amt_match.group(1)
            raw_num_str = (sign or '') + amt_match.group(2)
            has_currency_or_decimal_or_sign = (
                bool(sign) or ',' in amt_match.group(2) or '.' in amt_match.group(2)
                or 'czk' in line.lower() or 'kč' in line.lower()
            )
            parsed_val = _parse_amount_cell(raw_num_str)
            if parsed_val is not None and abs(parsed_val) > 0 and (has_currency_or_decimal_or_sign or current_tx["amount"] == 0):
                current_tx["amount"] = abs(parsed_val)
                current_tx["is_credit"] = (sign != '-')
                continue
            
        # Variabilní symbol
        vs_match = re.search(r'(?:vs|variabilní\s*symbol)[:\s]*(\d+)', line, re.IGNORECASE)
        if vs_match:
            current_tx["variable_symbol"] = vs_match.group(1).lstrip('0')
            line = line.replace(vs_match.group(0), '').strip()
            if not line:
                continue
            
        # Ostatní řádky -> Zpráva / Jméno
        if len(line) > 1 and line not in ["D", "K", "CZK", "Kč", "Příchozí úhrada", "Příchozí platba", "Odchozí úhrada"]:
            if current_tx["message"]:
                current_tx["message"] += " " + line
            else:
                current_tx["message"] = line
                
    if current_tx and current_tx.get("amount", 0) > 0:
        transactions.append(current_tx)
        
    return transactions

def parse_bank_file(content: str, filename: str = "", own_account: str = "") -> List[Dict[str, Any]]:
    """Pozná formát podle obsahu (případně přípony) a vrátí pohyby od nejstaršího po nejnovější."""
    clean = content.lstrip('\ufeff').strip()
    fn_lower = (filename or "").lower()  # filename může přijít jako null

    if is_camt(clean):
        txs = parse_camt(clean)
    elif is_mt940(clean):
        txs = parse_mt940(clean)
    elif fn_lower.endswith(('.gpc', '.abo')) or clean.startswith(('074', '075')) or '\n075' in clean:
        txs = parse_abo_gpc(clean)
    else:
        # CSV se pozná podle hlavičky s datem a částkou, jinak jde o vložený text
        txs = parse_csv(clean, own_account) or parse_text(clean)
    for tx in txs:
        tx.setdefault("specific_symbol", "")
    return sorted(txs, key=lambda x: x.get("date", ""))
