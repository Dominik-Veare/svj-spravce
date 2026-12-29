"""Import bankovních výpisů (GPC, CSV, XML camt.053, MT940, vložený text) – náhled, zaúčtování a pravidla párování.
Párovací a zaúčtovací logika je v balíčku services/bank_import/, pravidla v services/bank_rules.py,
parser výpisů v bank_parser.py."""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException

from bank_parser import parse_bank_file
from database import db_dep, dict_from_row
from models import BankPreviewInput, BankConfirmItem, BankConfirmInput, OptInt
from services.bank_import import UnsupportedStatement, decode_statement_content, analyze_bank_transactions, commit_bank_items
from services.bank_rules import (
    BankRuleFromTransactionInput, BankRuleInput, create_rules_table, insert_rule, load_rules,
    rule_draft_from_item, rule_to_dict, update_rule,
)

router = APIRouter(prefix="/api/bank", tags=["Banka"])


class BankConfirmItemExt(BankConfirmItem):
    """Položka náhledu rozšířená o pole přidaná s pravidly párování (zpětně kompatibilní)."""
    allocation_key: Optional[str] = None
    matched_rule_id: OptInt = None
    matched_rule_name: Optional[str] = None


class BankConfirmInputExt(BankConfirmInput):
    items: List[BankConfirmItemExt] = []


def _own_account(conn) -> str:
    row = conn.execute("SELECT bank_account FROM svj_info WHERE id = 1").fetchone()
    return (row["bank_account"] if row else "") or ""


@router.post("/preview")
def bank_preview(payload: BankPreviewInput, conn=Depends(db_dep)):
    """
    Načte obsah bankovního výpisu (formáty viz bank_parser.py),
    spáruje platby (uživatelská pravidla → účet/VS vlastníka, dodavatelé → neidentifikováno)
    a vrátí náhled pro potvrzení předsedou. Každá položka nese matched_rule_id / matched_rule_name.
    """
    try:
        content = decode_statement_content(payload.content, payload.base64_content)
    except UnsupportedStatement as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not content:
        raise HTTPException(status_code=400, detail="Obsah výpisu je prázdný")

    filename = payload.filename or ""
    transactions = parse_bank_file(content, filename, own_account=_own_account(conn))
    if not transactions:
        raise HTTPException(status_code=400, detail=(
            "Ve výpisu nebyly nalezeny žádné pohyby. Zkuste z banky stáhnout formát GPC (ABO) nebo XML (camt.053); "
            "u CSV musí mít první řádek tabulky názvy sloupců včetně data a částky."))

    return analyze_bank_transactions(conn, transactions, payload.filename)


@router.post("/confirm")
def bank_confirm(payload: BankConfirmInputExt, conn=Depends(db_dep)):
    """
    Hromadně zaúčtuje schválené bankovní pohyby do databáze,
    hlídá duplicity proti již uloženým záznamům,
    přiřadí a trvale uloží čísla bankovních účtů k bytům (i když 1 účet platí za více bytů),
    aktualizuje počátek účtování a nastaví předpisy, pokud byly dosud nulové.
    """
    if not payload.items:
        raise HTTPException(status_code=400, detail="Žádné položky k zaúčtování")
    # exclude_unset: zachová rozlišení „pole chybí“ (→ výchozí hodnota v .get) vs. „pole je null“
    items = [item.model_dump(exclude_unset=True) for item in payload.items]
    return commit_bank_items(conn, items)


# ==========================================
# PRAVIDLA PÁROVÁNÍ
# ==========================================
def _ensure_table(conn):
    create_rules_table(conn.cursor())


def _get_rule_or_404(conn, rule_id: int) -> dict:
    row = conn.execute("SELECT * FROM bank_match_rules WHERE id = ?", (rule_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Pravidlo nenalezeno")
    return rule_to_dict(row)


def _validate_apartments(conn, data: dict):
    if data.get("action") != "owner_payment":
        return
    ids = {r["id"] for r in conn.execute("SELECT id FROM apartments").fetchall()}
    for part in data.get("split_json") or []:
        apt_id = part["apartment_id"] if isinstance(part, dict) else part.apartment_id
        if apt_id not in ids:
            raise HTTPException(status_code=400, detail=f"Byt s id {apt_id} neexistuje")


@router.get("/rules")
def list_rules(conn=Depends(db_dep)):
    """Seznam pravidel párování seřazený podle priority (nižší číslo = vyhodnotí se dříve)."""
    _ensure_table(conn)
    return load_rules(conn)


@router.post("/rules")
def create_rule(payload: BankRuleInput, conn=Depends(db_dep)):
    _ensure_table(conn)
    data = payload.model_dump()
    _validate_apartments(conn, data)
    rule_id = insert_rule(conn.cursor(), data)
    conn.commit()
    return _get_rule_or_404(conn, rule_id)


@router.post("/rules/from-transaction")
def create_rule_from_transaction(payload: BankRuleFromTransactionInput, conn=Depends(db_dep)):
    """Vytvoří pravidlo z položky náhledu (např. po ručním přiřazení bytu nebo kategorie).
    S `save: false` jen vrátí návrh pravidla (pro předvyplnění formuláře)."""
    _ensure_table(conn)
    apartments = [dict_from_row(a) for a in conn.execute("SELECT * FROM apartments").fetchall()]
    draft = rule_draft_from_item(payload.item or {}, payload, apartments)
    try:
        validated = BankRuleInput(**draft).model_dump()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Z transakce nelze sestavit pravidlo: {e}")
    _validate_apartments(conn, validated)
    if not payload.save:
        return {"saved": False, "rule": validated}
    rule_id = insert_rule(conn.cursor(), validated)
    conn.commit()
    return {"saved": True, "rule": _get_rule_or_404(conn, rule_id)}


@router.put("/rules/{rule_id}")
def update_rule_endpoint(rule_id: int, payload: BankRuleInput, conn=Depends(db_dep)):
    _ensure_table(conn)
    _get_rule_or_404(conn, rule_id)
    data = payload.model_dump()
    _validate_apartments(conn, data)
    update_rule(conn.cursor(), rule_id, data)
    conn.commit()
    return _get_rule_or_404(conn, rule_id)


@router.delete("/rules/{rule_id}")
def delete_rule(rule_id: int, conn=Depends(db_dep)):
    _ensure_table(conn)
    _get_rule_or_404(conn, rule_id)
    conn.execute("DELETE FROM bank_match_rules WHERE id = ?", (rule_id,))
    conn.commit()
    return {"status": "ok", "deleted_id": rule_id}
