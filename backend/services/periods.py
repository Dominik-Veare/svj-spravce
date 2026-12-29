"""Období hospodaření SVJ – rok a měsíc zahájení, aktivní měsíce, platné předpisy.

Pravidla (žádný napevno zadaný rok):
- Rok zahájení = rok z `svj_info.operations_start_date`; pokud datum chybí,
  nejstarší rok platby / výdaje; jinak aktuální rok.
- Měsíc zahájení = `svj_info.operations_start_month` (pokud je 1–12), jinak měsíc
  z data zahájení, jinak 1. Platí JEN pro rok zahájení – v dalších letech je aktivní celý rok.
- Roky před rokem zahájení nemají žádné aktivní měsíce (žádné předpisy ani dluhy).
"""
from datetime import date, datetime
from typing import Dict, List, Optional


def parse_date(value) -> Optional[date]:
    try:
        return datetime.strptime(str(value or "").strip()[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def operations_start(conn) -> Dict:
    """{'year', 'month', 'date' (YYYY-MM-DD), 'source': 'svj_info' | 'data' | 'today'}"""
    svj = conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()
    svj_keys = svj.keys() if svj else []
    raw_date = svj["operations_start_date"] if svj and "operations_start_date" in svj_keys else None
    raw_month = svj["operations_start_month"] if svj and "operations_start_month" in svj_keys else None
    try:
        month_setting = int(raw_month) if raw_month not in (None, "") else None
    except (TypeError, ValueError):
        month_setting = None
    if month_setting is not None and not 1 <= month_setting <= 12:
        month_setting = None

    d = parse_date(raw_date)
    if d:
        month = month_setting or d.month
        return {"year": d.year, "month": month, "date": d.isoformat(), "source": "svj_info"}

    row = conn.execute("""
        SELECT MIN(y) AS y FROM (
            SELECT MIN(year) AS y FROM payments
            UNION ALL SELECT MIN(year) FROM expenses
        )
    """).fetchone()
    if row and row["y"]:
        year, source = int(row["y"]), "data"
    else:
        year, source = datetime.now().year, "today"
    month = month_setting or 1
    return {"year": year, "month": month, "date": f"{year}-{month:02d}-01", "source": source}


def start_month_for_year(start: Dict, year: int) -> int:
    """První aktivní měsíc daného roku (13 = rok před zahájením, žádný aktivní měsíc)."""
    if year < start["year"]:
        return 13
    if year == start["year"]:
        return start["month"]
    return 1


def active_months(start: Dict, year: int) -> List[int]:
    return list(range(start_month_for_year(start, year), 13))


def period_info(start: Dict, year: int) -> Dict:
    """Pole období pro odpovědi API (zpětně kompatibilní tvar)."""
    sm = start_month_for_year(start, year)
    if year == start["year"]:
        start_date = start["date"]
    else:
        start_date = f"{year}-01-01"
    return {
        "operations_start_month": min(sm, 12) if sm <= 12 else 1,
        "operations_start_date": start_date,
        "active_months_count": max(0, 12 - sm + 1),
        "operations_start_year": start["year"],
        "is_before_operations": year < start["year"],
    }


def representative_month(year: int) -> int:
    """Měsíc, jehož předpis se zobrazuje jako „aktuální“ (běžný rok = aktuální měsíc, jinak leden)."""
    now = datetime.now()
    return now.month if year == now.year else 1


# ==========================================
# PŘEDPISY S PLATNOSTÍ OD MĚSÍCE
# ==========================================
PRESCRIPTION_SERVICE_FIELDS = ("advance_electricity", "advance_water", "advance_maintenance", "advance_other")


def load_prescriptions(conn, year: int) -> Dict[int, List[dict]]:
    """{apartment_id: [předpisy seřazené podle valid_from_month]}

    Předpis platí do další změny, tedy i přes konec roku. Pokud byt nemá v daném roce předpis
    platný od ledna, vloží se na začátek poslední předpis z dřívějších let jako převzatý:
    `id` = None (v DB pro tento rok neexistuje) a `carried_from_year` = rok, ze kterého pochází.
    Předpis ukončí až záznam s jinou (i nulovou) částkou."""
    out: Dict[int, List[dict]] = {}
    for r in conn.execute(
        "SELECT * FROM prescriptions WHERE year = ? ORDER BY apartment_id, valid_from_month, id", (year,)
    ).fetchall():
        d = dict(r)
        d["valid_from_month"] = int(d.get("valid_from_month") or 1)
        d["carried_from_year"] = None
        out.setdefault(int(d["apartment_id"]), []).append(d)

    last_earlier: Dict[int, dict] = {}
    for r in conn.execute(
        "SELECT * FROM prescriptions WHERE year < ? ORDER BY year, valid_from_month, id", (year,)
    ).fetchall():
        last_earlier[int(r["apartment_id"])] = dict(r)
    for apt_id, prev in last_earlier.items():
        rows = out.setdefault(apt_id, [])
        if rows and rows[0]["valid_from_month"] == 1:
            continue
        rows.insert(0, {**prev, "id": None, "year": year, "valid_from_month": 1, "carried_from_year": prev["year"]})
    return out


def prescription_for_month(rows: Optional[List[dict]], month: int) -> Optional[dict]:
    """Předpis platný v měsíci = záznam s největším valid_from_month <= month."""
    found = None
    for r in rows or []:
        if r["valid_from_month"] <= month:
            found = r
        else:
            break
    return found


def prescription_parts(p: Optional[dict]):
    """(fond oprav / příspěvek na správu, zálohy na služby) za měsíc."""
    if not p:
        return 0.0, 0.0
    rf = float(p.get("repair_fund") or 0.0)
    srv = sum(float(p.get(f) or 0.0) for f in PRESCRIPTION_SERVICE_FIELDS)
    return rf, srv


def payment_fund_part(amount: float, p: Optional[dict]) -> float:
    """Část platby připadající na fond oprav (poměrem předpisu; bez předpisu celá platba)."""
    rf, srv = prescription_parts(p)
    amount = float(amount or 0.0)
    return round(amount * rf / (rf + srv), 2) if rf + srv > 0 else round(amount, 2)


def prescription_total(p: Optional[dict]) -> float:
    rf, srv = prescription_parts(p)
    return round(rf + srv, 2)
