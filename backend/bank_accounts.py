"""Čísla účtů a platební symboly – společné pro čtení výpisů i párování plateb."""
import re


def find_symbol(text: str, kind: str) -> str:
    """Symbol zapsaný v textu platby: 'VS:101', 'VS 0101', '/VS/101/SS/…' → '101' ('' = není)."""
    m = re.search(rf"(?<![A-Za-z]){kind}\s*[:/.]?\s*0*([1-9]\d{{0,9}})(?!\d)", text or "", re.IGNORECASE)
    return m.group(1) if m else ""


def symbol_list(text: str) -> list:
    """Symboly zadané u bytu ('0101, 2024005') bez úvodních nul – jeden byt jich může mít víc."""
    return [d for d in (re.sub(r"\D", "", p).lstrip("0") for p in re.split(r"[,;]", text or "")) if d]


def primary_symbol(text: str) -> str:
    """Symbol pro QR platbu, výzvy a doklady: první ze zadaných, přesně jak je zapsaný (i s nulami)."""
    return next((p.strip() for p in re.split(r"[,;]", text or "") if p.strip()), "")


def normalize_account(acc: str) -> str:
    """
    Normalizuje české číslo bankovního účtu:
    - Odstraní úvodní nuly z předčíslí i čísla účtu (např. 000000-0123456789/0100 -> 123456789/0100)
    - Převede IBAN na standardní formát (předčíslí-číslo/kód_banky)
    - Odstraní mezery a nedělitelné mezery
    - Nečíselné texty (jména, popisky) vrátí jako prázdný řetězec
    """
    if not acc:
        return ""
    clean = acc.strip().replace(" ", "").replace("\xa0", "")
    
    # 1. Detekce českého IBANu (CZkk bbbb pppppp aaaaaaaaaa)
    if re.match(r'^CZ\d{22}$', clean, re.IGNORECASE):
        clean = clean.upper()
        bank_code = clean[4:8]
        prefix = clean[8:14].lstrip('0')
        base = clean[14:24].lstrip('0')
        return f"{prefix}-{base}/{bank_code}" if prefix else f"{base}/{bank_code}"
        
    # 2. Musí obsahovat číslice (jinak to není číslo účtu)
    if not re.search(r'\d', clean):
        return ""
        
    bank_code = ""
    if "/" in clean:
        parts = clean.split("/", 1)
        acc_num = parts[0]
        bank_code = parts[1].strip()
    else:
        acc_num = clean
        
    prefix = ""
    if "-" in acc_num:
        num_parts = acc_num.split("-", 1)
        prefix = num_parts[0].lstrip("0")
        base = num_parts[1].lstrip("0")
    else:
        base = acc_num.lstrip("0")
        
    if not re.search(r'\d', base) and not re.search(r'\d', prefix):
        return ""
        
    if not base or base == "":
        base = "0"
        
    res = f"{prefix}-{base}" if prefix else base
    if bank_code:
        res = f"{res}/{bank_code}"
    return res

def match_account(acc1: str, acc2: str) -> bool:
    """
    Porovná dvě čísla účtů s ohledem na normalizaci a možnost více účtů oddělených čárkou.
    """
    if not acc1 or not acc2:
        return False
    norm1 = normalize_account(acc1)
    if not norm1 or norm1 == "0":
        return False
        
    # acc2 může obsahovat více účtů (např. "123456789/0100, 19-987654321/0800")
    parts2 = [normalize_account(p) for p in re.split(r'[,;]', acc2) if p.strip()]
    for norm2 in parts2:
        if not norm2 or norm2 == "0":
            continue
        if norm1 == norm2:
            return True
        # Pokud u jednoho chybí kód banky, porovnáme základní číslo účtu
        base1 = norm1.split('/')[0]
        base2 = norm2.split('/')[0]
        if base1 == base2 and len(base1) >= 4:
            return True
            
    return False
