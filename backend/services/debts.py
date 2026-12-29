"""Přehled dluhů vlastníků (nedoplatky předpisů a vyúčtování) k zadanému datu.

PRAVIDLA
========
Měsíční předpisy:
  - Předpis, platby, ignorované měsíce a stav „před zahájením“ se berou z matice plateb
    (services/payments.py: build_payment_matrix) – nic se nepočítá znovu jinak.
  - Měsíc je SPLATNÝ, pokud jeho den splatnosti (svj_info.payment_due_day, výchozí 20.;
    u kratších měsíců poslední den měsíce) je PŘED datem `as_of`. Předepsáno = součet
    předpisů splatných měsíců od zahájení hospodaření (services/periods.py).
  - Zaplaceno = všechny platby zapsané k měsícům, které začaly nejpozději v den `as_of`
    (i k ignorovaným měsícům, měsícům před zahájením a k aktuálnímu ještě nesplatnému měsíci).
  - Dluh z předpisů = max(0, předepsáno − zaplaceno). Přeplatky (vyšší platba v jiném měsíci)
    se započtou na NEJSTARŠÍ dlužné měsíce (FIFO); v rozpisu zůstanou jen měsíce s nedoplatkem.

Vyúčtování služeb (services/settlement.py):
  - Za uzavřené roky (rok < rok `as_of`) se přičte výsledek „deficit“ (nedoplatek).
  - Lhůta úhrady = 4 měsíce od doručení vyúčtování; bez evidence doručení se použije
    výchozí lhůta ze settlement.py (30. 4. následujícího roku + 4 měsíce).
  - Nedoplatek se zahrne, jakmile bylo vyúčtování doručeno, nebo uplynula výchozí lhůta.
  - Při převodu výsledku do dalšího roku ('carry_over') obsahuje výsledek roku i převody
    z dřívějších let → použije se jen poslední vyúčtovaný rok.
  - Úhrada nedoplatku = platba se `settlement_year` (snižuje jen nedoplatek daného roku).
  - Jakmile je rok u bytu vyúčtovaný, nezaplacené zálohy na služby už jsou součástí výsledku
    vyúčtování → u měsíců toho roku se jako dluh počítá jen příspěvek do fondu oprav.
  - Nedoplatky vyúčtování se NEzapočítávají proti přeplatkům měsíčních plateb
    (přeplatky záloh jsou ve vyúčtování již zohledněny).
"""
import calendar
from datetime import date
from typing import Dict, List, Optional, Set, Tuple

from bank_accounts import primary_symbol
from database import dict_from_row
from services.money import round2
from services.payments import build_payment_matrix
from services.periods import operations_start, parse_date
from services.settlement import _add_months, calculate_settlement, settlement_payments, surplus_settings

DEFAULT_DUE_DAY = 20


def payment_due_day(conn) -> int:
    row = conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()
    if not row or "payment_due_day" not in row.keys():
        return DEFAULT_DUE_DAY
    try:
        day = int(row["payment_due_day"])
    except (TypeError, ValueError):
        return DEFAULT_DUE_DAY
    return day if 1 <= day <= 31 else DEFAULT_DUE_DAY


def due_date_for(year: int, month: int, due_day: int) -> date:
    return date(year, month, min(due_day, calendar.monthrange(year, month)[1]))


# ------------------------------------------------------------------
# Evidence doručení vyúčtování (tabulku přidává jiný modul – detekuje se dynamicky)
# ------------------------------------------------------------------
_DELIVERY_DATE_COLUMNS = ("delivered_date", "delivery_date", "delivered_at", "delivered_on", "date")


def delivery_table_info(conn) -> Optional[Dict]:
    """{'table', 'date_col'} tabulky doručení vyúčtování, nebo None (tabulka neexistuje)."""
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE '%settlement%deliver%' ORDER BY name"
    ).fetchall()
    for r in rows:
        cols = [c[1] for c in conn.execute(f"PRAGMA table_info({r['name']})").fetchall()]
        if "year" not in cols or "apartment_id" not in cols:
            continue
        date_col = next((c for c in _DELIVERY_DATE_COLUMNS if c in cols), None)
        return {"table": r["name"], "date_col": date_col}
    return None


def delivery_dates(conn, year: int) -> Dict[int, Optional[str]]:
    """{apartment_id: datum doručení (RRRR-MM-DD) nebo None} – jen byty se záznamem doručení."""
    info = delivery_table_info(conn)
    if not info:
        return {}
    col = info["date_col"]
    select = f", {col} AS d" if col else ""
    out: Dict[int, Optional[str]] = {}
    for r in conn.execute(f"SELECT apartment_id{select} FROM {info['table']} WHERE year = ?", (year,)).fetchall():
        d = parse_date(r["d"]) if col else None
        if col and not d:
            continue  # záznam bez data = nedoručeno
        out[int(r["apartment_id"])] = d.isoformat() if d else None
    return out


# ------------------------------------------------------------------
# Výpočet
# ------------------------------------------------------------------
def _month_items(conn, start: Dict, as_of: date, due_day: int, settled: Set[Tuple[int, int]]) -> Dict[int, Dict]:
    """Měsíční dluhy po bytech z matice plateb (bez započtení přeplatků).
    `settled` = dvojice (byt, rok) s hotovým vyúčtováním – u nich se počítá jen fond oprav."""
    out: Dict[int, Dict] = {}
    for year in range(start["year"], as_of.year + 1):
        matrix = build_payment_matrix(conn, year)
        for row in matrix["matrix"]:
            acc = out.setdefault(row["apartment_id"], {
                "row": row, "prescribed": 0.0, "paid": 0.0, "excess": 0.0, "shortfalls": [],
            })
            acc["row"] = row  # údaje bytu z posledního roku
            for m in range(1, 13):
                if date(year, m, 1) > as_of:
                    break
                cell = row["months"][m]
                paid = float(cell["paid"] or 0.0)
                acc["paid"] += paid
                fund_only = (row["apartment_id"], year) in settled
                if fund_only:
                    paid = float(cell["paid_fund"] or 0.0)
                due = due_date_for(year, m, due_day)
                is_due = cell["status"] not in ("before_start", "ignored") and due < as_of
                if not is_due:
                    acc["excess"] += paid  # platba bez splatného předpisu = kredit
                    continue
                presc = float(cell["prescribed"] or 0.0)
                acc["prescribed"] += presc
                if fund_only:
                    presc = float(cell["prescribed_fund"] or 0.0)
                if paid >= presc:
                    acc["excess"] += paid - presc
                else:
                    acc["shortfalls"].append({
                        "kind": "month",
                        "year": year,
                        "month": m,
                        "prescribed": round2(presc),
                        "paid": round2(paid),
                        "missing": round2(presc - paid),
                        "due_date": due.isoformat(),
                        "fund_only": fund_only and presc < float(cell["prescribed"] or 0.0),
                    })
    return out


def _apply_credit(shortfalls: List[Dict], credit: float) -> List[Dict]:
    """Započte kredit na nejstarší nedoplatky; vrátí měsíce se zbývajícím dluhem."""
    remaining = round2(credit)
    result = []
    for s in shortfalls:  # chronologicky
        take = min(remaining, s["missing"])
        remaining = round2(remaining - take)
        outstanding = round2(s["missing"] - take)
        if outstanding > 0.004:
            result.append({**s, "outstanding": outstanding})
    return result


def _settlement_items(conn, start: Dict, as_of: date) -> Tuple[Dict[int, List[Dict]], Set[Tuple[int, int]]]:
    """({apartment_id: [nedoplatky z vyúčtování]}, {(byt, rok) s hotovým vyúčtováním}).

    Rok je u bytu vyúčtovaný, pokud bylo vyúčtování doručeno, nebo uplynula výchozí lhůta."""
    out: Dict[int, List[Dict]] = {}
    settled: Set[Tuple[int, int]] = set()
    carry_over = surplus_settings(conn)["surplus_handling"] == "carry_over"
    for year in range(as_of.year - 1, start["year"] - 1, -1):  # od posledního uzavřeného roku
        delivered = delivery_dates(conn, year)
        paid_by_apt = settlement_payments(conn, year, as_of)
        res = calculate_settlement(conn, year)
        default_due = parse_date(res["refund_due_date"])
        for s in res["settlements"]:
            apt_id = s["apartment_id"]
            if carry_over and (apt_id, year + 1) in settled:
                settled.add((apt_id, year))  # výsledek je převedený v pozdějším vyúčtování
                continue
            deliv = delivered.get(apt_id)
            due = _add_months(parse_date(deliv), 4) if deliv else default_due
            if apt_id not in delivered and due >= as_of:
                continue  # vyúčtování nedoručeno a výchozí lhůta neuplynula
            settled.add((apt_id, year))
            if s["result_status"] != "deficit":
                continue
            amount = round2(-s["balance"])
            paid = paid_by_apt.get(apt_id, 0.0)
            outstanding = round2(amount - paid)
            if outstanding <= 0.004:
                continue
            out.setdefault(apt_id, []).append({
                "kind": "settlement",
                "year": year,
                "month": None,
                "prescribed": amount,
                "paid": paid,
                "missing": outstanding,
                "outstanding": outstanding,
                "due_date": due.isoformat(),
                "delivered_date": deliv,
                "fund_only": False,
            })
    return out, settled


def _last_reminders(conn) -> Dict[int, Dict]:
    try:
        rows = conn.execute("SELECT * FROM debt_reminders ORDER BY date ASC, id ASC").fetchall()
    except Exception:  # starší DB bez tabulky
        return {}
    out: Dict[int, Dict] = {}
    counts: Dict[int, int] = {}
    for r in rows:
        out[int(r["apartment_id"])] = dict_from_row(r)
        counts[int(r["apartment_id"])] = counts.get(int(r["apartment_id"]), 0) + 1
    for apt_id, c in counts.items():
        out[apt_id]["count"] = c
    return out


def build_debts(conn, as_of: Optional[date] = None, include_settlement: bool = True) -> Dict:
    as_of = as_of or date.today()
    start = operations_start(conn)
    due_day = payment_due_day(conn)
    svj = dict_from_row(conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()) or {}

    settlement, settled = _settlement_items(conn, start, as_of) if include_settlement else ({}, set())
    months = _month_items(conn, start, as_of, due_day, settled)
    reminders = _last_reminders(conn)
    apartments = conn.execute("SELECT * FROM apartments ORDER BY unit_number ASC").fetchall()

    result = []
    for apt in apartments:
        apt_id = apt["id"]
        acc = months.get(apt_id) or {"prescribed": 0.0, "paid": 0.0, "excess": 0.0, "shortfalls": []}
        month_items = _apply_credit(acc["shortfalls"], acc["excess"])
        sett_items = settlement.get(apt_id, [])
        items = sorted(month_items + sett_items, key=lambda i: (i["due_date"], i["year"], i["month"] or 13))
        for it in items:
            days = (as_of - parse_date(it["due_date"])).days
            it["days_overdue"] = max(0, days)
            it["overdue"] = days > 0

        months_debt = round2(sum(i["outstanding"] for i in month_items))
        settlement_debt = round2(sum(i["outstanding"] for i in sett_items))
        overdue_items = [i for i in items if i["overdue"]]
        oldest = overdue_items[0] if overdue_items else (items[0] if items else None)

        result.append({
            "apartment_id": apt_id,
            "unit_number": apt["unit_number"],
            "designation": apt["designation"],
            "owner_name": apt["owner_name"],
            "owner_email": apt["owner_email"] or "",
            "owner_phone": apt["owner_phone"] or "",
            "variable_symbol": primary_symbol(apt["variable_symbol"]),
            "prescribed_total": round2(acc["prescribed"]),
            "paid_total": round2(acc["paid"]),
            "balance": round2(acc["paid"] - acc["prescribed"]),
            "months_debt": months_debt,
            "settlement_debt": settlement_debt,
            "debt_total": round2(months_debt + settlement_debt),
            "overdue_total": round2(sum(i["outstanding"] for i in overdue_items)),
            "unpaid_months_count": len(month_items),
            "oldest_due": {"year": oldest["year"], "month": oldest["month"], "kind": oldest["kind"],
                           "due_date": oldest["due_date"]} if oldest else None,
            "days_overdue": oldest["days_overdue"] if oldest else 0,
            "items": items,
            "last_reminder": reminders.get(apt_id),
        })

    debtors = [a for a in result if a["debt_total"] > 0.004]
    return {
        "as_of": as_of.isoformat(),
        "payment_due_day": due_day,
        "operations_start": start,
        "svj": svj,
        "apartments": result,
        "debtors_count": len(debtors),
        "overdue_debtors_count": sum(1 for a in result if a["overdue_total"] > 0.004),
        "total_debt": round2(sum(a["debt_total"] for a in result)),
        "total_overdue": round2(sum(a["overdue_total"] for a in result)),
        "total_months_debt": round2(sum(a["months_debt"] for a in result)),
        "total_settlement_debt": round2(sum(a["settlement_debt"] for a in result)),
    }
