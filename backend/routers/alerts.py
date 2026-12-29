"""Připomínky při spuštění aplikace – souhrn toho, co vyžaduje pozornost předsedy."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends

from database import db_dep
from routers.inspections import build_overview
from services.chairman import open_balance as chairman_open_balance
from services.backup import backup_status
from services.debts import build_debts, delivery_dates, delivery_table_info
from services.money import round2
from services.obligations import upcoming_obligations
from services.periods import operations_start, parse_date

MAX_LISTED_DEBTORS = 5  # víc dlužníků se shrne do jednoho upozornění
router = APIRouter(prefix="/api", tags=["Připomínky"])

SETTLEMENT_DEADLINE = (4, 30)  # vyúčtování doručit do 30. 4. následujícího roku (zák. č. 67/2013 Sb.)


def _fmt_cz(iso: Optional[str]) -> str:
    d = parse_date(iso)
    return f"{d.day}. {d.month}. {d.year}" if d else ""


def _plural(n: int, one: str, few: str, many: str) -> str:
    return one if n == 1 else few if 2 <= n <= 4 else many


def build_alerts(conn, today: Optional[date] = None) -> dict:
    today = today or date.today()
    alerts = []

    # 1) Revize prošlé nebo splatné do 60 dní + závady po termínu
    insp = build_overview(conn, today)
    for it in insp["items"]:
        if it["status"] not in ("overdue", "soon"):
            continue
        overdue = it["status"] == "overdue"
        days = it["days_left"] or 0
        alerts.append({
            "id": f"inspection-{it['type']['id']}",
            "category": "inspections",
            "severity": "bad" if overdue else "warn",
            "title": it["type"]["name"],
            "detail": (f"Revize po termínu ({_fmt_cz(it['next_due'])}, {-days} dní)" if overdue
                       else f"Revize splatná {_fmt_cz(it['next_due'])} (za {days} dní)"),
            "target": "inspections",
        })
    overdue_defects = []
    for it in insp["items"]:
        for od in it["open_defects"]:
            if od["defects_deadline"] and od["defects_deadline"] < today.isoformat():
                overdue_defects.append((it["type"]["name"], od))
    for name, od in overdue_defects:
        text = (od["defects"] or "").strip().replace("\n", " ")
        alerts.append({
            "id": f"defect-{od['id']}",
            "category": "defects",
            "severity": "bad",
            "title": f"Neodstraněné závady: {name}",
            "detail": f"Termín odstranění {_fmt_cz(od['defects_deadline'])}" + (f" – {text[:80]}" if text else ""),
            "target": "inspections",
        })

    # 2) Byty s dluhem po splatnosti
    debts = build_debts(conn, today)
    debtors = [a for a in debts["apartments"] if a["overdue_total"] > 0.004]
    if len(debtors) > MAX_LISTED_DEBTORS:
        # Ve větším domě by jednotlivé byty zaplnily celý přehled
        worst = max(debtors, key=lambda a: a["overdue_total"])
        alerts.append({
            "id": "debts-summary",
            "category": "debts",
            "severity": "bad" if any(a["days_overdue"] > 30 for a in debtors) else "warn",
            "title": f"Po splatnosti dluží {len(debtors)} bytů celkem {_fmt_money(sum(a['overdue_total'] for a in debtors))} Kč",
            "detail": f"nejvíc byt č. {worst['unit_number']} ({worst['owner_name']}): {_fmt_money(worst['overdue_total'])} Kč",
            "target": "debts",
        })
        debtors = []
    for a in debtors:
        n = len([i for i in a["items"] if i["overdue"] and i["kind"] == "month"])
        parts = []
        if n:
            parts.append(f"{n} {_plural(n, 'nezaplacený měsíc', 'nezaplacené měsíce', 'nezaplacených měsíců')}")
        if any(i["kind"] == "settlement" and i["overdue"] for i in a["items"]):
            parts.append("nedoplatek z vyúčtování")
        alerts.append({
            "id": f"debt-{a['apartment_id']}",
            "category": "debts",
            "severity": "bad" if a["days_overdue"] > 30 else "warn",
            "title": f"Byt č. {a['unit_number']} ({a['owner_name']}) dluží {_fmt_money(a['overdue_total'])} Kč",
            "detail": ", ".join(parts) + f"; nejstarší {a['days_overdue']} dní po splatnosti",
            "target": "debts",
        })

    # 3) Neproplacené výdaje předsedy
    row = conn.execute(
        "SELECT COUNT(*) AS cnt, COALESCE(SUM(amount), 0) AS total FROM expenses "
        "WHERE payer = 'chairman' AND chairman_reimbursed = 0"
    ).fetchone()
    if row["cnt"]:
        alerts.append({
            "id": "chairman-expenses",
            "category": "expenses",
            "severity": "warn",
            "title": f"Neproplacené výdaje předsedy: {_fmt_money(row['total'])} Kč",
            "detail": f"{row['cnt']} {_plural(row['cnt'], 'výdaj čeká', 'výdaje čekají', 'výdajů čeká')} na proplacení",
            "target": "expenses",
        })

    # 3b) Přeplatek proplacení předsedovi, který se nevrátil (nebo vratka bez sníženého nákladu)
    over = chairman_open_balance(conn)
    if abs(over) >= 0.01:
        alerts.append({
            "id": "chairman-overpaid",
            "category": "expenses",
            "severity": "warn",
            "title": (f"Předseda má vrátit na účet SVJ {_fmt_money(over)} Kč" if over > 0
                      else f"Vratka od předsedy {_fmt_money(-over)} Kč není přiřazená k výdaji"),
            "detail": ("z účtu bylo proplaceno víc, než byl náklad" if over > 0
                       else "u výdaje, který byl proplacen dvakrát nebo ve vyšší částce, zadejte skutečný náklad"),
            "target": "expenses",
        })

    # 4) Nevyřízené vyúčtování za minulý rok (jen pokud existuje evidence doručení)
    prev = today.year - 1
    deadline = date(today.year, *SETTLEMENT_DEADLINE)
    start = operations_start(conn)
    if today > deadline and prev >= start["year"] and delivery_table_info(conn):
        delivered = delivery_dates(conn, prev)
        apts = conn.execute("SELECT id, unit_number FROM apartments ORDER BY unit_number").fetchall()
        missing = [a["unit_number"] for a in apts if a["id"] not in delivered]
        if missing:
            alerts.append({
                "id": f"settlement-{prev}",
                "category": "settlement",
                "severity": "bad",
                "title": f"Vyúčtování za rok {prev} není doručeno",
                "detail": f"Chybí doručení u {_plural(len(missing), 'bytu', 'bytů', 'bytů')} č. "
                          + ", ".join(str(u) for u in missing) + f" (lhůta byla {_fmt_cz(deadline.isoformat())})",
                "target": "settlement",
            })

    # 5) Kalendář povinností – po termínu nebo do 30 dní (revize a vyúčtování jsou výše, nezdvojovat)
    try:
        for ob in upcoming_obligations(conn, today, only_alerts=True):
            overdue = ob["status"] == "overdue"
            days = ob["days_left"] or 0
            when = (f"po termínu ({_fmt_cz(ob['due_date'])}, {-days} dní)" if overdue
                    else f"termín {_fmt_cz(ob['due_date'])} (za {days} dní)" if days > 0
                    else f"termín dnes ({_fmt_cz(ob['due_date'])})")
            alerts.append({
                "id": f"obligation-{ob['id']}",
                "category": "obligations",
                "severity": "bad" if overdue else "warn",
                "title": ob["title"],
                "detail": when[0].upper() + when[1:] + (" – zjištěn příjem z pronájmu, přiznání bude pravděpodobně povinné" if ob.get("rent_mentions") else ""),
                "target": "obligations",
            })
    except Exception:
        pass  # připomínky jsou doplňkové – chyba kalendáře nesmí shodit ostatní

    # 6) Druhá záloha je nastavená, ale víc než 14 dní se nepovedla (nepřipojený disk, plný cloud …)
    try:
        backup = backup_status()
        last = parse_date(backup["second_last_success"])
        if backup["second_ok"] is False and (last is None or (today - last).days > 14):
            alerts.append({
                "id": "backup-second",
                "category": "backup",
                "severity": "warn",
                "title": "Druhá záloha se nedaří",
                "detail": f"{backup['second_dir']}: {backup['second_error']}"
                          + (f"; naposledy v pořádku {_fmt_cz(backup['second_last_success'])}" if last else ""),
                "target": "settings",
            })
    except Exception:
        pass  # stav zálohy je doplňkový

    order = {"bad": 0, "warn": 1}
    alerts.sort(key=lambda a: order.get(a["severity"], 2))
    return {
        "today": today.isoformat(),
        "count": len(alerts),
        "alerts": alerts,
    }


def _fmt_money(value) -> str:
    """12345.5 → '12 345,50'"""
    s = f"{round2(value or 0.0):,.2f}"
    return s.replace(",", " ").replace(".", ",")


@router.get("/alerts")
def get_alerts(today: Optional[str] = None, conn=Depends(db_dep)):
    """Co vyžaduje pozornost: revize (do 60 dní / prošlé), závady po termínu, dlužníci,
    neproplacené výdaje předsedy, nedoručené vyúčtování za minulý rok (po 30. 4.)
    a ostatní povinnosti z kalendáře povinností (po termínu / do 30 dní).
    `today` (RRRR-MM-DD) slouží jen pro testy / náhled k jinému datu."""
    return build_alerts(conn, parse_date(today) if today else None)
