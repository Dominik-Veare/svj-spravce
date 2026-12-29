"""Kalendář povinností SVJ – roční přehled zákonných a vlastních termínů.

Pro zvolený rok Y se sestaví seznam povinností se stavem a termínem:

- vestavěné opakující se povinnosti (shromáždění, zápis, vyúčtování, účetní závěrka,
  sbírka listin, daňové přiznání, revize, archivace) – vyhodnocují se automaticky z dat,
  případně z ručně zadaného stavu (tabulka `obligation_status`),
- vlastní termíny uživatele (tabulka `obligation_custom`, i opakované),
- termíny „platnost do“ z dokumentů domu (`house_documents.valid_until`) – jen zobrazení, nic se nekopíruje.

Stavy položek:
  done          splněno
  soon          blíží se (do `remind_days`, výchozí 30 dní; shromáždění od 1. 10.)
  overdue       po termínu
  pending       nesplněno, termín je ještě daleko
  not_required  ručně označeno „není povinné“
  info          informativní řádek (archivace)

Tabulky modulu Shromáždění (`meetings`, `meeting_items`) spravuje jiný modul. Pokud chybí,
povinnosti se vyhodnotí jako nesplněné s poznámkou „nelze ověřit“ – nic nepadá.
Zákonné lhůty jsou orientační („obvykle / podle zákona…, ověřte ve stanovách“).
"""
import calendar
from datetime import date, timedelta
from typing import Dict, List, Optional

from services.debts import delivery_dates
from services.periods import operations_start, parse_date

WARN_DAYS = 30
STATUSES = ("done", "soon", "overdue", "pending", "not_required", "info")
MANUAL_STATUSES = ("done", "not_required", "note")
RECURRENCES = ("none", "yearly", "months")

# Klíčová slova příjmu z pronájmu (porovnává se s textem převedeným na malá písmena)
RENT_KEYWORDS = ("pronáj", "pronaj", "nájem", "najem", "nájm", "najm")

HELP = {
    "assembly": (
        "Shromáždění vlastníků se podle zákona (§ 1206 občanského zákoníku) obvykle koná alespoň "
        "jednou za rok; četnost ověřte ve stanovách. Hlasování per rollam se jako shromáždění nepočítá. "
        "Ustavující shromáždění se v roce založení SVJ započítává; zákon to výslovně neřeší, "
        "proto zvažte, zda do konce roku nesvolat i řádné shromáždění (např. ke schválení příspěvků a rozpočtu)."
    ),
    "minutes": (
        "Zápis ze shromáždění se podle zákona obvykle pořizuje do 30 dnů od jeho ukončení "
        "(§ 1209 občanského zákoníku); lhůtu ověřte ve stanovách."
    ),
    "settlement_delivery": (
        "Vyúčtování služeb se podle zákona č. 67/2013 Sb. doručuje vlastníkům nejpozději do 4 měsíců "
        "od skončení zúčtovacího období, tj. obvykle do 30. 4.; ověřte ve stanovách."
    ),
    "financial_statements": (
        "Účetní závěrku sestavte k 31. 12. a předložte shromáždění ke schválení. Termín 30. 6. je "
        "doporučení, ne zákonná lhůta – závěrka by měla být schválena před zveřejněním ve sbírce listin. "
        "Ověřte ve stanovách."
    ),
    "statements_publication": (
        "Účetní závěrku je podle zákona obvykle nutné zveřejnit uložením do sbírky listin rejstříku SVJ "
        "nejpozději do 12 měsíců od konce účetního období. Ověřte ve stanovách a u účetní. "
        "Splnění se odškrtává ručně."
    ),
    "tax_return": (
        "Přiznání k dani z příjmů právnických osob se obvykle podává do 1. 4. (při elektronickém podání "
        "nebo přes daňového poradce později). SVJ, které má jen příspěvky vlastníků a úroky, přiznání "
        "obvykle nepodává; povinné je např. při příjmu z pronájmu společných částí. Ověřte u daňového poradce."
    ),
    "archive": (
        "Lhůty archivace jsou orientační: účetní doklady obvykle 5 let, účetní závěrka 10 let, zápisy "
        "a usnesení shromáždění trvale. Před skartací ověřte ve stanovách a u účetní. Aplikace nic nemaže."
    ),
    "inspection": "Termín převzatý ze záložky Revize a termíny (interval revize od posledního provedení).",
    "defect": "Neodstraněné závady z revize s termínem odstranění.",
    "document": "Termín „platnost do“ z evidence dokumentů domu (zobrazuje se automaticky, nic se nekopíruje).",
    "chairman_term": (
        "Délku funkčního období určují stanovy; není-li v nich, je podle občanského zákoníku 5 let (upravíte v Nastavení). Volbu "
        "předsedy zařaďte na shromáždění včas před koncem období (typ usnesení „Volba orgánů“) a po volbě "
        "podejte návrh na zápis změny do veřejného rejstříku (i při znovuzvolení – mění se den vzniku funkce). "
        "Za splněné se považuje přijaté usnesení o volbě v posledních 12 měsících před koncem období nebo později."
    ),
    "budget": (
        "Rozpočet na kalendářní rok schvaluje shromáždění. "
        "Rozpočet na příští rok je vhodné schválit do konce roku. Ověřte ve stanovách, o čem "
        "smí předseda nebo výbor bez schváleného rozpočtu rozhodovat (často jen o havarijních opravách)."
    ),
    "insurance": (
        "Dům má být řádně pojištěný proti živelním pohromám; povinnost obvykle stanoví i stanovy. Za splněné "
        "se považuje výdaj v kategorii Pojištění v daném roce, nebo ruční potvrzení (do poznámky uveďte "
        "číslo pojistky a platnost do) – např. u pojistky placené na více let dopředu."
    ),
    "chairman_limit": (
        "Předseda smí samostatně rozhodovat o opravách, údržbě a smlouvách do limitu ze stanov "
        "v jednotlivém případě (nastavíte ho v Nastavení, 0 = nehlídat). Nad limit rozhoduje shromáždění. Bankovní poplatky se nezapočítávají."
    ),
}

# Kategorie výdajů, které nejsou rozhodnutím předsedy o opravě / smlouvě (limit se neuplatní)
LIMIT_EXEMPT_CATEGORIES = ("bank_fee",)
DEFAULT_SPENDING_LIMIT = 50000.0
DEFAULT_TERM_YEARS = 5


# ------------------------------------------------------------------
# Pomocné funkce
# ------------------------------------------------------------------
def fmt_cz(value) -> str:
    d = value if isinstance(value, date) else parse_date(value)
    return f"{d.day}. {d.month}. {d.year}" if d else ""


def add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _table_exists(conn, name: str) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone())


def _columns(conn, table: str) -> List[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]


def _timing(due: Optional[date], today: date, warn_days: int = WARN_DAYS,
            warn_from: Optional[date] = None) -> str:
    """Stav nesplněné povinnosti podle termínu."""
    if not due:
        return "pending"
    if due < today:
        return "overdue"
    start = warn_from or (due - timedelta(days=max(0, warn_days)))
    return "soon" if today >= start else "pending"


def ensure_tables(cur):
    """Tabulky modulu (idempotentní – volá je migrace i router)."""
    cur.execute("""
    CREATE TABLE IF NOT EXISTS obligation_status (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT NOT NULL,
        year INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'done' CHECK (status IN ('done', 'not_required', 'note')),
        done_date TEXT DEFAULT '',
        note TEXT DEFAULT '',
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(code, year)
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS obligation_custom (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        due_date TEXT NOT NULL,
        recurrence TEXT NOT NULL DEFAULT 'none' CHECK (recurrence IN ('none', 'yearly', 'months')),
        interval_months INTEGER DEFAULT NULL,
        note TEXT DEFAULT '',
        remind_days INTEGER NOT NULL DEFAULT 30,
        done_date TEXT DEFAULT '',
        done_note TEXT DEFAULT '',
        next_id INTEGER DEFAULT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_obligation_custom_due ON obligation_custom(due_date)")


def manual_statuses(conn, year: int) -> Dict[str, dict]:
    if not _table_exists(conn, "obligation_status"):
        return {}
    rows = conn.execute("SELECT * FROM obligation_status WHERE year = ?", (year,)).fetchall()
    return {r["code"]: dict(r) for r in rows}


def minutes_deadline_days(conn) -> int:
    """Lhůta pro zápis ze shromáždění – svj_info.minutes_deadline_days nebo meeting_minutes_days
    (sloupec modulu Shromáždění), jinak 30."""
    cols = _columns(conn, "svj_info")
    col = next((c for c in ("minutes_deadline_days", "meeting_minutes_days") if c in cols), None)
    if not col:
        return 30
    row = conn.execute(f"SELECT {col} FROM svj_info WHERE id = 1").fetchone()
    try:
        days = int(row[0]) if row and row[0] not in (None, "") else 30
    except (TypeError, ValueError):
        days = 30
    return days if days > 0 else 30


def held_meetings(conn, year: int) -> Optional[List[dict]]:
    """Proběhlá shromáždění / hlasování roku Y (kontrakt modulu Shromáždění), None = tabulka chybí."""
    if not _table_exists(conn, "meetings"):
        return None
    cols = _columns(conn, "meetings")
    if not {"status", "meeting_date"} <= set(cols):
        return None
    pick = [c for c in ("id", "kind", "title", "meeting_date", "minutes_date") if c in cols]
    rows = conn.execute(
        f"SELECT {', '.join(pick)} FROM meetings "
        "WHERE status IN ('held', 'closed') AND substr(meeting_date, 1, 4) = ? ORDER BY meeting_date",
        (str(year),),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d.setdefault("kind", "assembly")
        d.setdefault("title", "")
        d.setdefault("minutes_date", "")
        out.append(d)
    return out


def approved_statements(conn, year: int) -> Optional[List[dict]]:
    """Usnesení o schválení účetní závěrky za rok `year`, None = tabulky chybí."""
    if not (_table_exists(conn, "meeting_items") and _table_exists(conn, "meetings")):
        return None
    cols = set(_columns(conn, "meeting_items"))
    if not {"resolution_type", "result", "resolution_year", "meeting_id"} <= cols:
        return None
    rows = conn.execute("""
        SELECT mi.meeting_id, m.meeting_date
        FROM meeting_items mi
        LEFT JOIN meetings m ON m.id = mi.meeting_id
        WHERE mi.resolution_type = 'financial_statements' AND mi.result = 'approved'
          AND mi.resolution_year = ?
        ORDER BY m.meeting_date
    """, (year,)).fetchall()
    return [dict(r) for r in rows]


def approved_resolutions(conn, resolution_type: str, year: Optional[int] = None) -> Optional[List[dict]]:
    """Přijaté body shromáždění daného typu (volitelně pro `resolution_year`), None = tabulky chybí."""
    if not (_table_exists(conn, "meeting_items") and _table_exists(conn, "meetings")):
        return None
    cols = set(_columns(conn, "meeting_items"))
    if not {"resolution_type", "result", "resolution_year", "meeting_id"} <= cols:
        return None
    sql = """
        SELECT mi.meeting_id, mi.resolution_year, m.meeting_date
        FROM meeting_items mi
        LEFT JOIN meetings m ON m.id = mi.meeting_id
        WHERE mi.resolution_type = ? AND mi.result = 'approved'
    """
    params: list = [resolution_type]
    if year is not None:
        sql += " AND mi.resolution_year = ?"
        params.append(year)
    return [dict(r) for r in conn.execute(sql + " ORDER BY m.meeting_date", params).fetchall()]


def _svj_value(conn, column: str, default=None):
    if column not in _columns(conn, "svj_info"):
        return default
    row = conn.execute(f"SELECT {column} FROM svj_info WHERE id = 1").fetchone()
    return default if not row or row[0] in (None, "") else row[0]


def chairman_spending_limit(conn) -> float:
    """Limit samostatného rozhodování předsedy v Kč; 0 = limit se nehlídá."""
    try:
        value = float(_svj_value(conn, "chairman_spending_limit", DEFAULT_SPENDING_LIMIT))
    except (TypeError, ValueError):
        value = DEFAULT_SPENDING_LIMIT
    return max(0.0, value)


def is_over_chairman_limit(expense: dict, limit: float) -> bool:
    """Výdaj přesahuje limit předsedy (bankovní poplatky se nezapočítávají)."""
    if limit <= 0 or (expense.get("category") or "") in LIMIT_EXEMPT_CATEGORIES:
        return False
    try:
        return float(expense.get("amount") or 0) > limit + 0.004
    except (TypeError, ValueError):
        return False


def chairman_term(conn) -> dict:
    """{'start': date | None, 'years': int, 'end': date | None} – funkční období předsedy."""
    start = parse_date(_svj_value(conn, "chairman_term_start", ""))
    try:
        years = int(_svj_value(conn, "chairman_term_years", DEFAULT_TERM_YEARS))
    except (TypeError, ValueError):
        years = DEFAULT_TERM_YEARS
    years = years if years >= 1 else DEFAULT_TERM_YEARS
    return {"start": start, "years": years, "end": add_months(start, 12 * years) if start else None}


def fmt_money(value) -> str:
    """50000 → '50 000'; 1234.5 → '1 234,50'"""
    v = round(float(value or 0), 2)
    s = f"{v:,.0f}" if abs(v - round(v)) < 0.005 else f"{v:,.2f}"
    return s.replace(",", " ").replace(".", ",")


def rent_mentions(conn, year: int) -> List[str]:
    """Položky výdajů / příjmů roku `year`, které zmiňují pronájem (pro upozornění u DPPO)."""
    found = []

    def check(label: str, *texts):
        blob = " ".join(str(t or "") for t in texts).lower()
        if any(k in blob for k in RENT_KEYWORDS):
            found.append(label)

    for r in conn.execute(
        "SELECT date, category, category_name, description, supplier FROM expenses WHERE year = ?", (year,)
    ).fetchall():
        check(f"výdaj {fmt_cz(r['date'])}: {r['description']}", r["category"], r["category_name"],
              r["description"], r["supplier"])
    for r in conn.execute("SELECT payment_date, note FROM payments WHERE year = ?", (year,)).fetchall():
        check(f"platba {fmt_cz(r['payment_date'])}: {r['note']}", r["note"])
    if _table_exists(conn, "accounting_manual_entries"):
        for r in conn.execute(
            "SELECT date, description, note FROM accounting_manual_entries WHERE year = ?", (year,)
        ).fetchall():
            check(f"doklad {fmt_cz(r['date'])}: {r['description']}", r["description"], r["note"])
    return found


# ------------------------------------------------------------------
# Sestavení položky
# ------------------------------------------------------------------
def _item(*, id: str, code: str, year: int, title: str, kind: str, due: Optional[date],
          status: str, today: date, detail: str = "", help: str = "", links=None,
          manual: Optional[dict] = None, manual_modes=(), manual_only: bool = False,
          done_date: str = "", notes=None, alert: bool = True, remind: bool = True,
          warning: str = "", extra: Optional[dict] = None) -> dict:
    """kind: builtin | inspection | custom | document.
    alert  = zobrazit v připomínkách po spuštění (False u revizí a vyúčtování – ty mají vlastní),
    remind = připomínat vůbec (Nástěnka i připomínky; False u DPPO bez zjištěného pronájmu)."""
    out = {
        "id": id,
        "code": code,
        "year": year,
        "kind": kind,
        "title": title,
        "help": help,
        "detail": detail,
        "warning": warning,
        "notes": list(notes or []),
        "due_date": due.isoformat() if due else None,
        "days_left": (due - today).days if due else None,
        "status": status,
        "auto_status": status,
        "done_date": done_date,
        "manual": manual,
        "manual_modes": list(manual_modes),
        "manual_only": manual_only,
        "links": list(links or []),
        "alert": alert and remind,
        "remind": remind,
    }
    if extra:
        out.update(extra)
    return out


def _apply_manual(item: dict, manual: Optional[dict]) -> dict:
    """Ruční stav: 'done' / 'not_required' přepíše vyhodnocení (jen pokud ho položka povoluje),
    'note' jen připojí poznámku."""
    if not manual:
        return item
    item["manual"] = {k: manual.get(k) for k in ("status", "done_date", "note")}
    st = manual.get("status")
    if st in ("done", "not_required") and st in item["manual_modes"] and item["status"] != "done":
        item["status"] = st
        item["done_date"] = manual.get("done_date") or ""
    return item


def _link(target: str, label: str) -> dict:
    return {"target": target, "label": label}


# ------------------------------------------------------------------
# Vestavěné povinnosti
# ------------------------------------------------------------------
def _assembly_items(conn, Y: int, today: date, manual: Dict[str, dict]) -> List[dict]:
    items = []
    meetings = held_meetings(conn, Y)
    due = date(Y, 12, 31)
    notes = []
    if meetings is None:
        assemblies, rollam = [], []
        notes.append("Nelze ověřit – evidence shromáždění zatím není k dispozici. Lze potvrdit ručně.")
    else:
        assemblies = [m for m in meetings if m["kind"] != "per_rollam"]
        rollam = [m for m in meetings if m["kind"] == "per_rollam"]
    if rollam:
        notes.append(
            f"Hlasování per rollam v roce {Y}: {len(rollam)}× "
            f"({', '.join(fmt_cz(m['meeting_date']) for m in rollam)}) – jako shromáždění se nepočítá."
        )
    if assemblies and all(m.get("kind") == "founding" for m in assemblies):
        notes.append(
            "Splněno ustavujícím shromážděním. Zákon výslovně neřeší, zda se v roce založení počítá "
            "jako výroční shromáždění – je to výklad aplikace; zvažte ověření ve stanovách / u právníka."
        )
    if assemblies:
        first = assemblies[0]
        status, done_date = "done", first["meeting_date"]
        detail = "Proběhlo " + ", ".join(
            fmt_cz(m["meeting_date"]) + (f" ({m['title']})" if m.get("title") else "") for m in assemblies
        )
    else:
        status, done_date = _timing(due, today, warn_from=date(Y, 10, 1)), ""
        detail = f"Shromáždění v roce {Y} zatím neproběhlo." if meetings is not None else ""
    it = _item(
        id=f"assembly-{Y}", code="assembly", year=Y, kind="builtin",
        title=f"Shromáždění vlastníků alespoň 1× za rok {Y}",
        help=HELP["assembly"], due=due, status=status, today=today, detail=detail,
        notes=notes, done_date=done_date, manual_modes=("done",),
        links=[_link("meetings", "Shromáždění")],
        extra={"unverifiable": meetings is None},
    )
    items.append(_apply_manual(it, manual.get("assembly")))

    # Zápisy ze shromáždění (jen proběhlá shromáždění, ne per rollam)
    days = minutes_deadline_days(conn)
    for m in assemblies:
        held = parse_date(m["meeting_date"])
        if not held:
            continue
        mdue = held + timedelta(days=days)
        code = f"minutes:{m.get('id')}"
        if m.get("minutes_date"):
            status, done_date = "done", m["minutes_date"]
            detail = f"Zápis vyhotoven {fmt_cz(m['minutes_date'])}"
        else:
            status, done_date = _timing(mdue, today), ""
            detail = "Datum vyhotovení zápisu není vyplněno."
        it = _item(
            id=f"minutes-{m.get('id')}", code=code, year=Y, kind="builtin",
            title=f"Zápis ze shromáždění {fmt_cz(held)} do {days} dní",
            help=HELP["minutes"], due=mdue, status=status, today=today, detail=detail,
            done_date=done_date, manual_modes=("done",),
            links=[_link("meetings", "Shromáždění")],
        )
        items.append(_apply_manual(it, manual.get(code)))
    return items


def _settlement_item(conn, Y: int, today: date, manual: Dict[str, dict]) -> dict:
    prev = Y - 1
    due = date(Y, 4, 30)
    start = operations_start(conn)
    apts = conn.execute("SELECT id, unit_number FROM apartments ORDER BY unit_number").fetchall()
    common = dict(
        id=f"settlement_delivery-{Y}", code="settlement_delivery", year=Y, kind="builtin",
        title=f"Doručit vyúčtování služeb za rok {prev}",
        help=HELP["settlement_delivery"], due=due, today=today,
        links=[_link("settlement", "Vyúčtování")], alert=False,  # připomínku řeší alerts.py samo
    )
    if prev < start["year"]:
        return _item(status="not_required", detail=f"Hospodaření začalo až v roce {start['year']}.", **common)
    if not apts:
        return _item(status=_timing(due, today), detail="V evidenci nejsou žádné byty.",
                     manual_modes=("done",), **common)
    delivered = delivery_dates(conn, prev)
    missing = [a["unit_number"] for a in apts if a["id"] not in delivered]
    if not missing:
        dates = sorted(d for d in delivered.values() if d)
        it = _item(status="done", done_date=dates[-1] if dates else "",
                   detail=f"Doručeno všem {len(apts)} bytům.", manual_modes=("done",), **common)
    else:
        it = _item(status=_timing(due, today), manual_modes=("done",),
                   detail=f"Doručeno {len(apts) - len(missing)} z {len(apts)}; chybí byt č. "
                          + ", ".join(str(u) for u in missing) + ".", **common)
    return _apply_manual(it, manual.get("settlement_delivery"))


def _statements_items(conn, Y: int, today: date, manual: Dict[str, dict]) -> List[dict]:
    prev = Y - 1
    items = []
    approved = approved_statements(conn, prev)
    due = date(Y, 6, 30)
    notes = []
    if approved is None:
        notes.append("Nelze ověřit – evidence usnesení shromáždění zatím není k dispozici. Lze potvrdit ručně.")
    if approved:
        status = "done"
        done_date = approved[0].get("meeting_date") or ""
        detail = "Schváleno shromážděním" + (f" {fmt_cz(done_date)}" if done_date else "") + "."
    else:
        status, done_date = _timing(due, today), ""
        detail = "Schválení závěrky shromážděním není v evidenci." if approved is not None else ""
    it = _item(
        id=f"financial_statements-{Y}", code="financial_statements", year=Y, kind="builtin",
        title=f"Účetní závěrka za rok {prev} – sestavit a schválit",
        help=HELP["financial_statements"], due=due, status=status, today=today, detail=detail,
        notes=notes, done_date=done_date, manual_modes=("done",),
        links=[_link("accounting", "Účetnictví"), _link("meetings", "Shromáždění")],
        extra={"recommended_deadline": True, "unverifiable": approved is None},
    )
    items.append(_apply_manual(it, manual.get("financial_statements")))

    pub_due = date(Y, 12, 31)
    it = _item(
        id=f"statements_publication-{Y}", code="statements_publication", year=Y, kind="builtin",
        title=f"Zveřejnit účetní závěrku za rok {prev} ve sbírce listin",
        help=HELP["statements_publication"], due=pub_due, status=_timing(pub_due, today), today=today,
        detail="Odškrtněte po uložení do sbírky listin (datum, poznámka).",
        manual_modes=("done",), manual_only=True,
    )
    items.append(_apply_manual(it, manual.get("statements_publication")))
    return items


def _tax_item(conn, Y: int, today: date, manual: Dict[str, dict]) -> dict:
    prev = Y - 1
    due = date(Y, 4, 1)
    rent = rent_mentions(conn, prev)
    warning = ""
    if rent:
        shown = "; ".join(rent[:3]) + (" …" if len(rent) > 3 else "")
        warning = (f"V evidenci za rok {prev} jsou položky s pronájmem ({len(rent)}): {shown}. "
                   "Přiznání bude pravděpodobně povinné.")
    it = _item(
        id=f"tax_return-{Y}", code="tax_return", year=Y, kind="builtin",
        title=f"Daňové přiznání k DPPO za rok {prev}",
        help=HELP["tax_return"], due=due, status=_timing(due, today), today=today,
        detail="Odškrtněte po podání, nebo označte „není povinné“.",
        warning=warning, manual_modes=("done", "not_required"), manual_only=True,
        remind=bool(rent),  # bez příjmu z pronájmu je přiznání obvykle nepovinné – nepřipomínat
        extra={"rent_mentions": len(rent)},
    )
    return _apply_manual(it, manual.get("tax_return"))


def _inspection_items(conn, Y: int, today: date) -> List[dict]:
    from routers.inspections import build_overview  # lazy – routers importují services
    items = []
    year_start, year_end = date(Y, 1, 1), date(Y, 12, 31)
    is_current = Y == today.year
    try:
        overview = build_overview(conn, today)
    except Exception:
        return items
    for it in overview["items"]:
        t = it["type"]
        last = it.get("last_inspection") or {}
        performed = parse_date(last.get("date_performed"))
        nxt = parse_date(it.get("next_due"))
        links = [_link("inspections", "Revize")]
        if performed and performed.year == Y:
            items.append(_item(
                id=f"inspection-done-{t['id']}-{Y}", code=f"inspection:{t['id']}", year=Y, kind="inspection",
                title=t["name"], help=HELP["inspection"], due=performed, status="done", today=today,
                done_date=performed.isoformat(),
                detail=f"Provedeno {fmt_cz(performed)}" + (f", další do {fmt_cz(nxt)}" if nxt else "") + ".",
                links=links, alert=False,
            ))
        if nxt and (year_start <= nxt <= year_end or (is_current and nxt < year_start)):
            items.append(_item(
                id=f"inspection-{t['id']}-{Y}", code=f"inspection:{t['id']}", year=Y, kind="inspection",
                title=t["name"], help=HELP["inspection"], due=nxt, status=_timing(nxt, today), today=today,
                detail=(f"Poslední revize {fmt_cz(performed)}." if performed else ""),
                links=links, alert=False,
            ))
        for od in it.get("open_defects") or []:
            dl = parse_date(od.get("defects_deadline"))
            if not dl or dl >= today:
                continue
            if not (dl.year == Y or (is_current and dl < year_start)):
                continue
            text = (od.get("defects") or "").strip().replace("\n", " ")
            items.append(_item(
                id=f"defect-{od['id']}", code=f"defect:{od['id']}", year=Y, kind="inspection",
                title=f"Odstranit závady: {t['name']}", help=HELP["defect"], due=dl, status="overdue",
                today=today, detail=text[:160], links=links, alert=False,
            ))
    return items


def _chairman_term_items(conn, Y: int, today: date) -> List[dict]:
    """Konec funkčního období předsedy. Položka patří do roku konce období;
    v aktuálním roce se zobrazí i předem (od 6 měsíců před koncem) a nesplněná po termínu."""
    term = chairman_term(conn)
    if not term["start"]:
        return [_item(
            id=f"chairman_term_missing-{Y}", code="chairman_term_missing", year=Y, kind="builtin",
            title="Funkční období předsedy", help=HELP["chairman_term"],
            due=None, status="info", today=today,
            detail="Doplňte v Nastavení začátek funkčního období předsedy – aplikace pak pohlídá jeho konec.",
            links=[_link("settings", "Nastavení")], alert=False,
        )]
    start, end, years = term["start"], term["end"], term["years"]
    warn_from = add_months(end, -6)
    if end.year != Y and not (Y == today.year and (end.year < Y or today >= warn_from)):
        return []
    elections = approved_resolutions(conn, "board_election")
    notes = []
    if elections is None:
        notes.append("Nelze ověřit – evidence usnesení shromáždění zatím není k dispozici. Lze potvrdit ručně.")
    valid_from = add_months(end, -12)
    found = [e for e in (elections or []) if (parse_date(e.get("meeting_date")) or date.min) >= valid_from]
    if found:
        elected = parse_date(found[-1]["meeting_date"])
        status, done_date = "done", elected.isoformat()
        detail = f"Volba předsedy schválena shromážděním {fmt_cz(elected)}."
        if elected != start:
            notes.append(
                f"Nové funkční období: začátek můžete v Nastavení přenastavit na {fmt_cz(elected)} "
                "(nebo na den vzniku funkce podle usnesení). Aplikace nic nepřepisuje automaticky."
            )
    else:
        status, done_date = _timing(end, today, warn_from=warn_from), ""
        detail = (f"Funkční období {years} let od {fmt_cz(start)}. Volbu zařaďte na shromáždění "
                  "(typ usnesení „Volba orgánů“).")
    it = _item(
        id=f"chairman_term-{end.isoformat()}", code="chairman_term", year=end.year, kind="builtin",
        title=f"Zvolit předsedu (končí funkční období {fmt_cz(end)}) a podat návrh na změnu/zápis v rejstříku",
        help=HELP["chairman_term"], due=end, status=status, today=today, detail=detail, notes=notes,
        done_date=done_date, manual_modes=("done",),
        links=[_link("meetings", "Shromáždění"), _link("settings", "Nastavení")],
        extra={"unverifiable": elections is None},
    )
    it = _apply_manual(it, manual_statuses(conn, end.year).get("chairman_term"))
    if end.year != Y and it["status"] in ("done", "not_required"):
        return []  # v jiném než koncovém roce se splněná položka neopakuje
    return [it]


def _budget_items(conn, Y: int, today: date, manual: Dict[str, dict], start_year: int) -> List[dict]:
    """Rozpočet na rok Y+1 schválit do 31. 12. Y, 5.2) + kontrola rozpočtu na rok Y."""
    items = []
    nxt = Y + 1
    due = date(Y, 12, 31)
    common = dict(id=f"budget-{Y}", code="budget", year=Y, kind="builtin",
                  title=f"Rozpočet na rok {nxt} schválit shromážděním",
                  help=HELP["budget"], due=due, today=today,
                  links=[_link("meetings", "Shromáždění")])
    if Y < start_year:
        items.append(_item(status="not_required", detail=f"Hospodaření začalo až v roce {start_year}.",
                           alert=False, remind=False, **common))
        return items
    approved = approved_resolutions(conn, "budget", nxt)
    notes = []
    if approved is None:
        notes.append("Nelze ověřit – evidence usnesení shromáždění zatím není k dispozici. Lze potvrdit ručně.")
    if approved:
        done_date = approved[0].get("meeting_date") or ""
        it = _item(status="done", done_date=done_date, manual_modes=("done",), notes=notes,
                   detail="Schváleno shromážděním" + (f" {fmt_cz(done_date)}" if done_date else "") + ".",
                   extra={"unverifiable": False}, **common)
    else:
        it = _item(status=_timing(due, today, warn_from=date(Y, 10, 1)), manual_modes=("done",), notes=notes,
                   detail=(f"Usnesení o rozpočtu na rok {nxt} není v evidenci (typ usnesení „Rozpočet“)."
                           if approved is not None else ""),
                   extra={"unverifiable": approved is None}, **common)
    items.append(_apply_manual(it, manual.get("budget")))

    # Rozpočet na běžný rok Y (měl být schválen do konce roku Y-1) – jen informace / varování
    current = approved_resolutions(conn, "budget", Y)
    if current is None:
        return items
    cur_common = dict(id=f"budget_current-{Y}", code="budget_current", year=Y, kind="builtin",
                      title=f"Schválený rozpočet na rok {Y}", help=HELP["budget"], due=None, today=today,
                      manual_modes=("done",), links=[_link("meetings", "Shromáždění")], alert=False)
    if current:
        d = current[0].get("meeting_date") or ""
        it = _item(status="done", done_date=d,
                   detail="Schválen shromážděním" + (f" {fmt_cz(d)}" if d else "") + ".", **cur_common)
    elif Y == start_year:
        it = _item(status="info", detail=(
            f"Rozpočet na rok {Y} (rok zahájení hospodaření) není v evidenci. V roce vzniku SVJ může chybět; "
            "doporučujeme ho schválit co nejdříve, nejpozději spolu s rozpočtem na další rok."), **cur_common)
    else:
        it = _item(status="info", detail="Lze potvrdit ručně, pokud byl rozpočet schválen mimo evidenci.",
                   warning=(f"Rozpočet na rok {Y} nebyl shromážděním schválen. Ověřte ve stanovách, "
                            "které výdaje smí předseda nebo výbor bez rozpočtu hradit."),
                   **cur_common)
    items.append(_apply_manual(it, manual.get("budget_current")))
    return items


def _insurance_item(conn, Y: int, today: date, manual: Dict[str, dict], start_year: int) -> dict:
    """Pojištění domu proti živelním pohromám – výdaj kategorie 'insurance' v roce Y."""
    due = date(Y, 12, 31)
    common = dict(id=f"insurance-{Y}", code="insurance", year=Y, kind="builtin",
                  title=f"Pojištění domu proti živelním pohromám na rok {Y}",
                  help=HELP["insurance"], due=due, today=today, manual_modes=("done",),
                  links=[_link("expenses", "Výdaje"), _link("documents", "Dokumenty")])
    if Y < start_year:
        return _item(status="not_required", detail=f"Hospodaření začalo až v roce {start_year}.",
                     alert=False, remind=False, **common)
    rows = conn.execute(
        "SELECT date, supplier, description, amount FROM expenses WHERE year = ? AND category = 'insurance' "
        "ORDER BY date, id", (Y,)
    ).fetchall()
    if rows:
        shown = "; ".join(
            f"{fmt_cz(r['date'])} {(r['supplier'] or r['description'] or '').strip()} {fmt_money(r['amount'])} Kč".strip()
            for r in rows[:3]
        ) + (" …" if len(rows) > 3 else "")
        it = _item(status="done", done_date=rows[0]["date"] or "", detail=f"Výdaj na pojištění: {shown}.", **common)
    else:
        # Upozorňovat od začátku roku; pokud bylo pojištění placeno loni, až od výročí loňské platby
        # (pojistné se obvykle platí ve stejném měsíci); v roce zahájení až 30 dní po zahájení hospodaření.
        warn_from = date(Y, 1, 1)
        last = conn.execute(
            "SELECT MIN(date) FROM expenses WHERE year = ? AND category = 'insurance'", (Y - 1,)
        ).fetchone()[0]
        last = parse_date(last)
        if last:
            warn_from = max(warn_from, add_months(last, 12))
        elif Y == start_year:
            started = parse_date(operations_start(conn).get("date"))
            if started:
                warn_from = max(warn_from, started + timedelta(days=30))
        warn_from = min(warn_from, due)
        it = _item(
            status=_timing(due, today, warn_from=warn_from),
            detail=(f"Nesplněno / ověřte – v roce {Y} není evidován výdaj v kategorii Pojištění. "
                    "Pokud je dům pojištěn (např. pojistka placená na více let), potvrďte ručně "
                    "a do poznámky uveďte číslo pojistky a platnost do."),
            alert=Y >= today.year,  # připomínat jen aktuální (a budoucí) rok
            **common,
        )
    return _apply_manual(it, manual.get("insurance"))


def _chairman_limit_items(conn, Y: int, today: date, manual: Dict[str, dict]) -> List[dict]:
    """Výdaje roku Y nad limit předsedy bez přijatého usnesení shromáždění v daném roce."""
    limit = chairman_spending_limit(conn)
    if limit <= 0:
        return []
    rows = [dict(r) for r in conn.execute(
        "SELECT id, date, category, supplier, description, amount FROM expenses WHERE year = ? ORDER BY date, id",
        (Y,),
    ).fetchall()]
    over = [r for r in rows if is_over_chairman_limit(r, limit)]
    if not over:
        return []
    notes = []
    if _table_exists(conn, "meeting_items") and _table_exists(conn, "meetings") and \
            {"resolution_type", "result", "resolution_year", "meeting_id"} <= set(_columns(conn, "meeting_items")):
        approved = conn.execute("""
            SELECT 1 FROM meeting_items mi LEFT JOIN meetings m ON m.id = mi.meeting_id
            WHERE mi.result = 'approved' AND mi.resolution_type IN ('general', 'budget')
              AND (substr(COALESCE(m.meeting_date, ''), 1, 4) = ? OR mi.resolution_year = ?)
            LIMIT 1
        """, (str(Y), Y)).fetchone()
        if approved:
            return []
    else:
        notes.append("Nelze ověřit – evidence usnesení shromáždění zatím není k dispozici.")
    for r in over:
        what = (r["description"] or r["supplier"] or "výdaj").strip()
        if r.get("supplier") and r.get("description"):
            what += f" ({r['supplier']})"
        notes.append(f"{fmt_cz(r['date'])} – {what}: {fmt_money(r['amount'])} Kč")
    it = _item(
        id=f"chairman_limit-{Y}", code="chairman_limit", year=Y, kind="builtin",
        title="Výdaje nad limit předsedy – ověřte schválení shromážděním",
        help=HELP["chairman_limit"], due=None, status="info", today=today,
        detail=(f"Výdajů nad {fmt_money(limit)} Kč v jednotlivém případě: {len(over)}. "
                "Nad limit rozhoduje shromáždění, pokud nejde o výdaj krytý schváleným rozpočtem nebo havárii."),
        notes=notes, manual_modes=("done",),
        links=[_link("expenses", "Výdaje"), _link("meetings", "Shromáždění")], alert=False,
        extra={"over_limit_count": len(over), "chairman_limit": limit},
    )
    return [_apply_manual(it, manual.get("chairman_limit"))]


def _archive_item(Y: int, today: date) -> dict:
    return _item(
        id=f"archive-{Y}", code="archive", year=Y, kind="builtin",
        title=f"Archivace: doklady za rok {Y - 6} a starší lze po kontrole skartovat",
        help=HELP["archive"], due=None, status="info", today=today,
        detail="Účetní doklady obvykle 5 let, účetní závěrka 10 let, zápisy a usnesení trvale. Jen informace.",
        alert=False,
    )


# ------------------------------------------------------------------
# Vlastní termíny a dokumenty
# ------------------------------------------------------------------
def next_due_date(row: dict) -> Optional[date]:
    d = parse_date(row.get("due_date"))
    if not d:
        return None
    if row.get("recurrence") == "yearly":
        return add_months(d, 12)
    if row.get("recurrence") == "months":
        n = int(row.get("interval_months") or 0)
        return add_months(d, n) if n > 0 else None
    return None


def custom_item(row: dict, Y: int, today: date) -> dict:
    due = parse_date(row["due_date"])
    done = bool(row.get("done_date"))
    rec = row.get("recurrence") or "none"
    rec_label = {"yearly": "opakuje se ročně",
                 "months": f"opakuje se každých {row.get('interval_months')} měs."}.get(rec, "")
    detail = " · ".join(x for x in (rec_label, row.get("note") or "") if x)
    if done:
        detail = f"Splněno {fmt_cz(row['done_date'])}" + (f" – {row['done_note']}" if row.get("done_note") else "") \
            + (f" · {detail}" if detail else "")
    return _item(
        id=f"custom-{row['id']}", code=f"custom:{row['id']}", year=Y, kind="custom",
        title=row["title"], due=due, today=today,
        status="done" if done else _timing(due, today, int(row.get("remind_days") or 0)),
        done_date=row.get("done_date") or "", detail=detail,
        extra={"custom": {k: row.get(k) for k in (
            "id", "title", "due_date", "recurrence", "interval_months", "note", "remind_days",
            "done_date", "done_note", "next_id")}},
    )


def _custom_items(conn, Y: int, today: date) -> List[dict]:
    if not _table_exists(conn, "obligation_custom"):
        return []
    y0, y1 = f"{Y}-01-01", f"{Y}-12-31"
    params = [y0, y1]
    sql = "SELECT * FROM obligation_custom WHERE (due_date BETWEEN ? AND ?)"
    if Y == today.year:  # nesplněné termíny z minulých let se přenášejí do aktuálního roku
        sql += " OR (due_date < ? AND COALESCE(done_date, '') = '')"
        params.append(y0)
    rows = conn.execute(sql + " ORDER BY due_date, id", params).fetchall()
    return [custom_item(dict(r), Y, today) for r in rows]


def _document_items(conn, Y: int, today: date, manual: Dict[str, dict]) -> List[dict]:
    if not _table_exists(conn, "house_documents") or "valid_until" not in _columns(conn, "house_documents"):
        return []
    rows = conn.execute(
        "SELECT id, title, valid_until FROM house_documents WHERE substr(COALESCE(valid_until, ''), 1, 4) = ?",
        (str(Y),),
    ).fetchall()
    items = []
    for r in rows:
        d = parse_date(r["valid_until"])
        if not d:
            continue
        code = f"document:{r['id']}"
        it = _item(
            id=f"document-{r['id']}", code=code, year=Y, kind="document",
            title=f"Konec platnosti: {r['title']}", help=HELP["document"], due=d,
            status=_timing(d, today), today=today, detail="Platnost do (evidence dokumentů).",
            manual_modes=("done",), links=[_link("documents", "Dokumenty")],
        )
        items.append(_apply_manual(it, manual.get(code)))
    return items


# ------------------------------------------------------------------
# Přehled
# ------------------------------------------------------------------
_ORDER = {"overdue": 0, "soon": 1, "pending": 2, "done": 3, "not_required": 4, "info": 5}


def build_obligations(conn, year: int, today: Optional[date] = None) -> dict:
    today = today or date.today()
    Y = int(year)
    manual = manual_statuses(conn, Y)
    start_year = operations_start(conn)["year"]
    builtin: List[dict] = []
    builtin += _assembly_items(conn, Y, today, manual)
    builtin.append(_settlement_item(conn, Y, today, manual))
    builtin += _statements_items(conn, Y, today, manual)
    builtin.append(_tax_item(conn, Y, today, manual))
    for it in builtin:
        # Povinnosti za období před zahájením hospodaření SVJ v aplikaci nevznikají
        ref_year = Y if it["code"] == "assembly" else Y - 1
        if it["code"] in ("assembly", "financial_statements", "statements_publication", "tax_return")                 and ref_year < start_year and it["status"] not in ("done", "not_required"):
            it["status"] = "not_required"
            it["detail"] = f"Hospodaření začalo až v roce {start_year}."
            it["alert"] = it["remind"] = False
    items: List[dict] = builtin
    # Povinnosti ze stanov SVJ + 5.2, 5.3, 4.4)
    items += _chairman_term_items(conn, Y, today)
    items += _budget_items(conn, Y, today, manual, start_year)
    items.append(_insurance_item(conn, Y, today, manual, start_year))
    items += _chairman_limit_items(conn, Y, today, manual)
    items += _inspection_items(conn, Y, today)
    items += _custom_items(conn, Y, today)
    items += _document_items(conn, Y, today, manual)
    items.append(_archive_item(Y, today))

    # Seřadit podle termínu; položky bez termínu (informace) na konec
    items.sort(key=lambda i: (i["due_date"] is None, i["code"] == "archive", i["due_date"] or "",
                              _ORDER.get(i["status"], 9), i["title"]))

    counts = {s: 0 for s in STATUSES}
    for i in items:
        counts[i["status"]] = counts.get(i["status"], 0) + 1
    return {
        "year": Y,
        "today": today.isoformat(),
        "warn_days": WARN_DAYS,
        "meetings_available": held_meetings(conn, Y) is not None,
        "counts": counts,
        "items": items,
    }


def upcoming_obligations(conn, today: Optional[date] = None, only_alerts: bool = False) -> List[dict]:
    """Povinnosti po termínu nebo blížící se (minulý, aktuální a příští rok), bez duplicit."""
    today = today or date.today()
    seen, out = set(), []
    for Y in (today.year - 1, today.year, today.year + 1):
        for it in build_obligations(conn, Y, today)["items"]:
            if it["status"] not in ("overdue", "soon") or it["id"] in seen:
                continue
            if not it["remind"] or (only_alerts and not it["alert"]):
                continue
            seen.add(it["id"])
            out.append(it)
    out.sort(key=lambda i: (i["due_date"] or "", _ORDER.get(i["status"], 9)))
    return out
