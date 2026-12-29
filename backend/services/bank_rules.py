"""Uživatelská pravidla pro párování bankovních pohybů (tabulka bank_match_rules).

Pravidlo = podmínky (účet protistrany, text ve zprávě/jménu, částka, VS, směr platby)
+ akce (platba vlastníka s rozdělením na byty, náklad, počáteční vklad, půjčka předsedy, ignorovat).
Pravidla se vyhodnocují podle `priority` vzestupně (nižší číslo = dříve), při shodě podle `id`.
"""
import json
import re
import unicodedata
from typing import List, Optional, Union

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from bank_parser import normalize_account, match_account

RULE_ACTIONS = ("owner_payment", "expense", "initial_deposit", "chairman_loan",
                "chairman_reimbursement", "chairman_return", "ignore")
RULE_DIRECTIONS = ("", "credit", "debit")
ALLOCATION_KEYS = ("", "area_sqm", "share", "persons", "equal", "repair_fund")

CATEGORY_NAMES = {
    "electricity": "Elektřina společné prostory",
    "water": "Vodné a stočné",
    "bank_fee": "Bankovní poplatky",
    "insurance": "Pojištění bytového domu",
    "inspection": "Revize a zákonné kontroly",
    "services": "Ostatní služby (posudky, úklid, správa)",
    "material": "Spotřeba materiálu a drobného vybavení",
    "repair_maintenance": "Opravy a udržování společných částí",
    "repairs": "Opravy (fond oprav)",
    "other": "Ostatní provozní náklady",
}

# Texty, podle kterých se pozná 1. vklad při založení účtu (výchozí obecné pravidlo z migrace).
INITIAL_DEPOSIT_TEXTS = ["1. vklad", "1.vklad", "prvni vklad", "zalozeni uctu", "pocatecni vklad"]


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c)).lower()


def default_allocation_key(category: str) -> str:
    """Výchozí klíč: voda dle osob, elektřina dle plochy, ostatní náklady správy z fondu oprav
    (stejně jako CATEGORIES ve frontend/src/components/ExpensesView.jsx)."""
    return {"water": "persons", "electricity": "area_sqm"}.get(category, "repair_fund")


# ==========================================
# SCHÉMA (volá migrace v database.py)
# ==========================================
def create_rules_table(cur):
    cur.execute("""
    CREATE TABLE IF NOT EXISTS bank_match_rules (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1,
        priority INTEGER NOT NULL DEFAULT 100,
        match_direction TEXT DEFAULT '',
        match_account TEXT DEFAULT '',
        match_text TEXT DEFAULT '',
        match_amount REAL DEFAULT NULL,
        match_vs TEXT DEFAULT '',
        action TEXT NOT NULL,
        split_json TEXT DEFAULT '',
        expense_category TEXT DEFAULT '',
        expense_allocation_key TEXT DEFAULT '',
        note TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_bank_rules_priority ON bank_match_rules(active, priority, id)")


_MERGED_NOTE_RE = re.compile(r"z\s+[uú][cč]tu\s+([0-9][0-9\-/ ]*[0-9])", re.IGNORECASE)


def derive_default_rules(cur) -> List[dict]:
    """Odvodí výchozí pravidla z dat v DB (žádná jména ani čísla napevno v kódu).

    1) Obecné textové pravidlo „1. vklad / založení účtu“ → initial_deposit.
    2) Sloučené platby: pokud v historii existují platby ≥ 2 bytů se stejným datem a stejnou
       poznámkou (import jedné příchozí platby rozdělené na více bytů), vznikne pravidlo
       „účet protistrany → owner_payment rozdělené podle předpisu“ pro tyto byty.
       Účet se bere z poznámky („… z účtu X …“), jinak ze společného `owner_bank_account` bytů.
    """
    rules = [{
        "name": "1. vklad při založení účtu",
        "priority": 10,
        "match_direction": "credit",
        "match_text": "|".join(INITIAL_DEPOSIT_TEXTS),
        "action": "initial_deposit",
        "note": "Výchozí obecné pravidlo (migrace). Text lze oddělit znakem | (nebo).",
    }]

    try:
        apts = {r[0]: {"id": r[0], "unit_number": r[1], "account": r[2] or ""}
                for r in cur.execute("SELECT id, unit_number, owner_bank_account FROM apartments").fetchall()}
        rows = cur.execute("""
            SELECT payment_date, COALESCE(note, '') AS note, GROUP_CONCAT(DISTINCT apartment_id) AS apts, COUNT(*) AS cnt
            FROM payments
            WHERE COALESCE(note, '') <> ''
            GROUP BY payment_date, note
            HAVING COUNT(DISTINCT apartment_id) >= 2
        """).fetchall()
    except Exception:
        return rules

    found = {}  # (account, apt_ids) -> počet výskytů
    for r in rows:
        apt_ids = tuple(sorted(int(x) for x in str(r[2]).split(",") if x and int(x) in apts))
        if len(apt_ids) < 2:
            continue
        acc = ""
        m = _MERGED_NOTE_RE.search(r[1])
        if m:
            acc = normalize_account(m.group(1).replace(" ", ""))
        if not acc:
            # Společný účet všech bytů ze skupiny
            first = [normalize_account(p) for p in re.split(r"[,;]", apts[apt_ids[0]]["account"]) if p.strip()]
            for cand in first:
                if cand and all(match_account(cand, apts[a]["account"]) for a in apt_ids[1:]):
                    acc = cand
                    break
        if not acc:
            continue
        found[(acc, apt_ids)] = found.get((acc, apt_ids), 0) + 1

    prio = 50
    for (acc, apt_ids), cnt in sorted(found.items(), key=lambda kv: -kv[1]):
        units = ", ".join(str(apts[a]["unit_number"]) for a in apt_ids)
        rules.append({
            "name": f"Sloučená platba z účtu {acc} (byty {units})",
            "priority": prio,
            "match_direction": "credit",
            "match_account": acc,
            "action": "owner_payment",
            "split_json": [{"apartment_id": a} for a in apt_ids],
            "note": f"Odvozeno z historie plateb ({cnt}× rozdělená platba). Rozdělení podle předpisu bytů.",
        })
        prio += 1
    return rules


def migrate_bank_rules(cur):
    """Migrace: tabulka pravidel + výchozí pravidla odvozená z dat."""
    create_rules_table(cur)
    if cur.execute("SELECT COUNT(*) FROM bank_match_rules").fetchone()[0] > 0:
        return
    for r in derive_default_rules(cur):
        insert_rule(cur, r)


# ==========================================
# PYDANTIC MODELY (API)
# ==========================================
class BankSplitRulePart(BaseModel):
    model_config = ConfigDict(extra="ignore")
    apartment_id: int
    share: Optional[float] = None    # váha (poměr) – např. 1 a 1 = půl na půl
    amount: Optional[float] = None   # pevná částka

    @field_validator("share", "amount")
    @classmethod
    def _positive(cls, v):
        if v is not None and v <= 0:
            raise ValueError("musí být kladné číslo")
        return v


class BankRuleInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    active: bool = True
    priority: int = 100
    match_direction: Optional[str] = ""
    match_account: Optional[str] = ""
    match_text: Optional[str] = ""
    match_amount: Optional[float] = None
    match_vs: Optional[str] = ""
    action: str
    split_json: Optional[Union[List[BankSplitRulePart], str]] = None
    expense_category: Optional[str] = ""
    expense_allocation_key: Optional[str] = ""
    note: Optional[str] = ""

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("Název pravidla je povinný")
        return v

    @field_validator("match_vs", "match_text", "match_account", "match_direction",
                     "expense_category", "expense_allocation_key", "note", mode="before")
    @classmethod
    def _str(cls, v):
        return "" if v is None else str(v).strip()

    @field_validator("split_json", mode="before")
    @classmethod
    def _split(cls, v):
        if v is None or v == "":
            return None
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except Exception:
                raise ValueError("split_json není platný JSON")
        return v

    @model_validator(mode="after")
    def _check(self):
        if self.action not in RULE_ACTIONS:
            raise ValueError(f"Neznámá akce '{self.action}' (povoleno: {', '.join(RULE_ACTIONS)})")
        if self.match_direction not in RULE_DIRECTIONS:
            raise ValueError("match_direction musí být '', 'credit' nebo 'debit'")
        if self.match_account:
            norm = normalize_account(self.match_account)
            if not norm or norm == "0":
                raise ValueError("match_account není platné číslo účtu")
            self.match_account = norm
        if self.match_vs:
            self.match_vs = self.match_vs.lstrip("0") or "0"
        if not (self.match_account or self.match_text or self.match_amount is not None or self.match_vs):
            raise ValueError("Pravidlo musí mít alespoň jednu podmínku (účet, text, částka nebo VS)")
        if self.match_amount is not None:
            self.match_amount = abs(float(self.match_amount))
        if self.action == "owner_payment":
            if not self.split_json:
                raise ValueError("Pro platbu vlastníka zadejte alespoň jeden byt (split_json)")
        else:
            self.split_json = None
        if self.action == "chairman_return":
            self.match_direction = "credit"
        if self.action == "chairman_reimbursement":
            self.match_direction = "debit"
        if self.action in ("expense", "chairman_reimbursement"):
            if not self.expense_category:
                self.expense_category = "other"
            if self.expense_category not in CATEGORY_NAMES:
                raise ValueError(f"Neznámá kategorie nákladu '{self.expense_category}'")
            if self.expense_allocation_key not in ALLOCATION_KEYS:
                raise ValueError(f"Neznámý rozúčtovací klíč '{self.expense_allocation_key}'")
        return self


class BankRuleFromTransactionInput(BaseModel):
    """Vytvoření pravidla z položky náhledu (/api/bank/preview, případně upravené uživatelem)."""
    model_config = ConfigDict(extra="ignore")
    item: dict
    name: Optional[str] = None
    priority: Optional[int] = None
    match_by: Optional[str] = None      # 'account' | 'text' | 'vs' (výchozí: účet, jinak text)
    match_text: Optional[str] = None     # přepsání textu (jinak zpráva transakce)
    include_amount: bool = False         # přidat podmínku na přesnou částku
    save: bool = True                    # False = jen vrátit návrh pravidla (k úpravě ve formuláři)


# ==========================================
# CRUD
# ==========================================
def _rule_values(data: dict) -> dict:
    split = data.get("split_json")
    if split is not None and not isinstance(split, str):
        parts = [p if isinstance(p, dict) else p.model_dump() for p in split]
        split = json.dumps([{k: v for k, v in p.items() if v is not None} for p in parts], ensure_ascii=False)
    return {
        "name": data.get("name") or "Pravidlo",
        "active": 1 if data.get("active", True) else 0,
        "priority": int(data.get("priority") if data.get("priority") is not None else 100),
        "match_direction": data.get("match_direction") or "",
        "match_account": data.get("match_account") or "",
        "match_text": data.get("match_text") or "",
        "match_amount": data.get("match_amount"),
        "match_vs": data.get("match_vs") or "",
        "action": data["action"],
        "split_json": split or "",
        "expense_category": data.get("expense_category") or "",
        "expense_allocation_key": data.get("expense_allocation_key") or "",
        "note": data.get("note") or "",
    }


def insert_rule(cur, data: dict) -> int:
    vals = _rule_values(data)
    cols = list(vals.keys())
    cur.execute(
        f"INSERT INTO bank_match_rules ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
        [vals[c] for c in cols],
    )
    return cur.lastrowid


def update_rule(cur, rule_id: int, data: dict) -> bool:
    vals = _rule_values(data)
    cols = list(vals.keys())
    cur.execute(
        f"UPDATE bank_match_rules SET {', '.join(f'{c} = ?' for c in cols)}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        [vals[c] for c in cols] + [rule_id],
    )
    return cur.rowcount > 0


def rule_to_dict(row) -> dict:
    d = dict(row)
    d["active"] = bool(d.get("active"))
    try:
        d["split_json"] = json.loads(d["split_json"]) if d.get("split_json") else []
    except Exception:
        d["split_json"] = []
    return d


def load_rules(conn, only_active: bool = False) -> List[dict]:
    try:
        sql = "SELECT * FROM bank_match_rules"
        if only_active:
            sql += " WHERE active = 1"
        sql += " ORDER BY priority ASC, id ASC"
        return [rule_to_dict(r) for r in conn.execute(sql).fetchall()]
    except Exception:
        # Tabulka ještě neexistuje (neproběhla migrace) → bez uživatelských pravidel
        return []


# ==========================================
# VYHODNOCENÍ PRAVIDLA
# ==========================================
def rule_matches(rule: dict, tx: dict) -> bool:
    is_credit = bool(tx.get("is_credit", True))
    direction = rule.get("match_direction") or ""
    if direction == "credit" and not is_credit:
        return False
    if direction == "debit" and is_credit:
        return False

    if rule.get("match_account"):
        if not match_account(tx.get("counter_account") or "", rule["match_account"]):
            return False
    if rule.get("match_vs"):
        vs = str(tx.get("variable_symbol") or "").strip().lstrip("0")
        if vs != str(rule["match_vs"]).lstrip("0"):
            return False
    if rule.get("match_amount") is not None:
        if abs(abs(float(tx.get("amount") or 0)) - abs(float(rule["match_amount"]))) >= 0.01:
            return False
    if rule.get("match_text"):
        haystack = strip_accents(f"{tx.get('message') or ''} {tx.get('counter_account') or ''}")
        needles = [strip_accents(t).strip() for t in str(rule["match_text"]).split("|")]
        needles = [n for n in needles if n]
        if needles and not any(n in haystack for n in needles):
            return False
    return True


# ==========================================
# NÁVRH PRAVIDLA Z TRANSAKCE
# ==========================================
def rule_draft_from_item(item: dict, opts: BankRuleFromTransactionInput, apartments: List[dict]) -> dict:
    """Sestaví návrh pravidla (dict ve tvaru BankRuleInput) z položky náhledu."""
    m_type = item.get("matched_type") or ""
    is_credit = bool(item.get("is_credit", True))
    acc = normalize_account(item.get("counter_account") or "")
    msg = (item.get("message") or "").strip()
    vs = str(item.get("variable_symbol") or "").strip()

    draft: dict = {"match_direction": "credit" if is_credit else "debit", "priority": opts.priority or 100}

    match_by = opts.match_by or ("account" if acc and acc != "0" else ("vs" if vs else "text"))
    if match_by == "account" and acc and acc != "0":
        draft["match_account"] = acc
    elif match_by == "vs" and vs:
        draft["match_vs"] = vs
    else:
        text = (opts.match_text if opts.match_text is not None else msg).strip()
        draft["match_text"] = strip_accents(text)[:80]
    if opts.include_amount:
        draft["match_amount"] = abs(float(item.get("amount") or 0))

    apt_by_id = {a["id"]: a for a in apartments}
    label = ""
    if m_type == "split_payment" and item.get("split_parts"):
        parts = [p for p in item["split_parts"] if p.get("apartment_id")]
        draft["action"] = "owner_payment"
        # Bez pevných částek → rozdělí se podle předpisu (funguje i po změně výše záloh)
        # (byt je v rozdělení jednou, i když platba pokryla víc jeho měsíců)
        ids = list(dict.fromkeys(int(p["apartment_id"]) for p in parts))
        draft["split_json"] = [{"apartment_id": i} for i in ids]
        label = ("byty " if len(ids) > 1 else "byt ") + ", ".join(str(apt_by_id.get(i, {}).get("unit_number", i)) for i in ids)
    elif item.get("apartment_id") and m_type in ("apartment_payment", "none", "unknown_credit", "operational_income"):
        draft["action"] = "owner_payment"
        draft["split_json"] = [{"apartment_id": int(item["apartment_id"])}]
        label = f"byt {apt_by_id.get(int(item['apartment_id']), {}).get('unit_number', item['apartment_id'])}"
    elif m_type == "initial_deposit":
        draft["action"] = "chairman_loan" if item.get("is_chairman_loan") else "initial_deposit"
        label = "počáteční vklad"
    elif m_type == "chairman_return":
        draft["action"] = "chairman_return"
        label = "vratka od předsedy"
    elif m_type == "ignored":
        draft["action"] = "ignore"
        label = "ignorovat"
    else:
        cat = item.get("suggested_category") or "other"
        if cat not in CATEGORY_NAMES:
            cat = "other"
        draft["action"] = "chairman_reimbursement" if m_type == "chairman_reimbursement" else "expense"
        draft["expense_category"] = cat
        draft["expense_allocation_key"] = item.get("allocation_key") if item.get("allocation_key") in ALLOCATION_KEYS else ""
        label = CATEGORY_NAMES[cat]

    who = draft.get("match_account") or (f"VS {draft['match_vs']}" if draft.get("match_vs") else f"„{draft.get('match_text', '')[:30]}“")
    draft["name"] = (opts.name or f"{who} → {label}").strip()
    draft["note"] = f"Vytvořeno z transakce {item.get('date') or ''} ({abs(float(item.get('amount') or 0)):g} Kč)"
    return draft


def rule_summary(rule: Optional[dict]) -> dict:
    return {"matched_rule_id": rule["id"] if rule else None, "matched_rule_name": rule["name"] if rule else None}
