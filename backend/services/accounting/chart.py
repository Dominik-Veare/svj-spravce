"""Účtová osnova SVJ (minimální zákonný rozsah dle vyhl. 504/2002 Sb.) a klasifikace nákladů na účty."""
from typing import Any, Dict, List

MONTH_NAMES_CS = [
    "", "Leden", "Únor", "Březen", "Duben", "Květen", "Červen",
    "Červenec", "Srpen", "Září", "Říjen", "Listopad", "Prosinec"
]

# ==========================================
# MINIMÁLNÍ ZÁKONNÝ ÚČTOVÝ ROZVRH (Vyhl. 504/2002 Sb.)
# ==========================================
CHART_OF_ACCOUNTS: List[Dict[str, Any]] = [
    {
        "code": "221",
        "name": "Běžný účet v bance",
        "type": "asset",
        "group": "22 – Účty v bankách",
        "bs_line": "AKTIVA B.III.2.",
        "description": "Peněžní prostředky SVJ na běžném bankovním účtu"
    },
    {
        "code": "311",
        "name": "Pohledávky za vlastníky jednotek (zálohy a příspěvky)",
        "type": "asset",
        "group": "31 – Pohledávky",
        "bs_line": "AKTIVA B.II. / PASIVA B.III.",
        "description": "Zúčtování předepsaných a uhrazených měsíčních příspěvků a záloh vlastníků (Byty 1–4)"
    },
    {
        "code": "314",
        "name": "Poskytnuté provozní zálohy dodavatelům energií a vody",
        "type": "asset",
        "group": "31 – Pohledávky",
        "bs_line": "AKTIVA B.II.",
        "description": "Poskytnuté provozní zálohy dodavatelům energií a vody pro společné prostory do doby vyúčtování"
    },
    {
        "code": "315",
        "name": "Ostatní pohledávky / Zúčtování služeb",
        "type": "asset",
        "group": "31 – Pohledávky",
        "bs_line": "AKTIVA B.II.5.",
        "description": "Ostatní pohledávky z hlavní činnosti a vyúčtování služeb"
    },
    {
        "code": "324",
        "name": "Přijaté krátkodobé zálohy na služby",
        "type": "liability",
        "group": "32 – Závazky",
        "bs_line": "PASIVA B.III.2.",
        "description": "Krátkodobé zálohy od vlastníků na služby spojené s užíváním bytů"
    },
    {
        "code": "325",
        "name": "Ostatní závazky (vůči předsedovi)",
        "type": "liability",
        "group": "32 – Závazky",
        "bs_line": "PASIVA B.III.5.",
        "description": "Závazky k proplacení předsedovi za hotovostní nákupy pro dům"
    },
    {
        "code": "501",
        "name": "Spotřeba materiálu a drobného vybavení",
        "type": "expense",
        "group": "50 – Spotřebované nákupy",
        "is_line": "NÁKLADY A.I.1.",
        "description": "Nákup drobného materiálu, čisticích prostředků, žárovek, prvků vybavení domu"
    },
    {
        "code": "502",
        "name": "Spotřeba energie a vody společných prostor",
        "type": "expense",
        "group": "50 – Spotřebované nákupy",
        "is_line": "NÁKLADY A.I.1.",
        "description": "Skutečná spotřeba elektrické energie a vodného/stočného ve společných prostorách dle konečné vyúčtovací faktury"
    },
    {
        "code": "511",
        "name": "Opravy a udržování společných částí",
        "type": "expense",
        "group": "51 – Služby",
        "is_line": "NÁKLADY A.I.2.",
        "description": "Opravy, elektroinstalace, stavební údržba a montážní práce ve společných prostorách"
    },
    {
        "code": "518",
        "name": "Ostatní služby (revize, posudky, správa)",
        "type": "expense",
        "group": "51 – Služby",
        "is_line": "NÁKLADY A.I.3.",
        "description": "Pravidelné revize, průkazy a posudky, odvoz odpadu/kontejner, externí služby"
    },
    {
        "code": "549",
        "name": "Jiné ostatní náklady (bankovní poplatky a pojištění)",
        "type": "expense",
        "group": "54 – Ostatní náklady",
        "is_line": "NÁKLADY A.IV.",
        "description": "Poplatky za vedení bankovního účtu a pojištění bytového domu"
    },
    {
        "code": "649",
        "name": "Zúčtování čerpání dlouhodobých záloh (výnosy správy)",
        "type": "revenue",
        "group": "64 – Ostatní výnosy",
        "is_line": "VÝNOSY B.II.",
        "description": "Krytí nákladů na správu domu (účty 501–549) z fondu oprav (účet 955) pro nulový HV"
    },
    {
        "code": "901",
        "name": "Vlastní jmění SVJ",
        "type": "liability",
        "group": "90 – Vlastní jmění",
        "bs_line": "PASIVA A.I.",
        "description": "Vlastní jmění účetní jednotky (případný počáteční rozdíl aktiv a dlouhodobých záloh)"
    },
    {
        "code": "955",
        "name": "Dlouhodobé přijaté zálohy (Fond oprav / správa domu)",
        "type": "liability",
        "group": "95 – Dlouhodobé závazky",
        "bs_line": "PASIVA B.II.",
        "description": "Tvorba a čerpání dlouhodobých záloh vlastníků na správu, opravy a údržbu domu"
    },
    {
        "code": "961",
        "name": "Počáteční účet rozvažný",
        "type": "closing",
        "group": "96 – Uzávěrkové účty",
        "bs_line": "UZÁVĚRKOVÝ",
        "description": "Otevření účetních knih k počátku účetního období"
    }
]

ACCOUNT_MAP = {a["code"]: a for a in CHART_OF_ACCOUNTS}


def classify_expense_account(exp: Dict[str, Any]) -> str:
    """
    Přiřadí nákladu ze stávající tabulky expenses syntetický účet dle vyhlášky č. 504/2002 Sb.
    Zvolený typ / kategorie nákladu má vždy absolutní přednost před textem popisu:
    - Provozní zálohy dodavatelům energií a vody pro společné prostory -> 314 (Poskytnuté provozní zálohy)
    - Materiál a drobné nákupy -> 501 (Spotřeba materiálu)
    - Skutečná spotřeba energie a vody dle vyúčtovací faktury -> 502 (Spotřeba energie)
    - Opravy a údržba -> 511 (Opravy a udržování)
    - Revize, posudky, úklid, ostatní služby -> 518 (Ostatní služby)
    - Bankovní poplatky a pojištění -> 549 (Jiné ostatní náklady)
    """
    cat = (exp.get("category") or "").strip().lower()

    # 1. Explicitní mapování podle kategorie (zvolené uživatelem) – nikdy se nepřepisuje popisem!
    explicit_map = {
        "electricity": "314",
        "water": "314",
        "314": "314",
        "315": "314",
        "material": "501",
        "501": "501",
        "energy_settlement": "502",
        "502": "502",
        "repair_maintenance": "511",
        "repairs": "511",
        "511": "511",
        "inspection": "518",
        "cleaning": "518",
        "services": "518",
        "other_services": "518",
        "518": "518",
        "bank_fee": "549",
        "insurance": "549",
        "549": "549",
    }
    if cat in explicit_map:
        return explicit_map[cat]

    # 2. Pouze pro starší nespecifikovanou kategorii ('other' nebo prázdnou) odhadneme účet z popisu
    desc = ((exp.get("description") or "") + " " + (exp.get("category_name") or "")).lower()

    if any(k in desc for k in ["vedení účtu", "komerční banka", "poplat", "pojišt", "pojist"]):
        return "549"

    if any(k in desc for k in ["reviz", "posudek", "průkaz", "prukaz", "kontejner", "komin", "hasič", "úklid", "uklid"]):
        return "518"

    if any(k in desc for k in ["nákup", "nakup", "nářadí", "naradi", "písek", "pisek", "kabel", "tabulka", "hydrant", "žárovk", "sůl", "čistic"]):
        return "501"

    if cat == "other":
        return "518"

    return "511"
