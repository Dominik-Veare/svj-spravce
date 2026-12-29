"""Výpočet ročního vyúčtování služeb (čistá logika nad DB připojením).

PRAVIDLA VÝPOČTU
================
Platby → fond oprav vs. služby (měsíc po měsíci):
  Platba zapsaná k měsíci m se rozdělí poměrem předpisu PLATNÉHO v měsíci m
  (záznam s největším valid_from_month <= m): část FO = platba × FO / (FO + služby),
  zbytek = zálohy na služby. Bez platného předpisu jde celá platba do FO.

Náklady:
  - allocation_key = 'repair_fund' → hradí se z fondu oprav, nerozúčtovávají se.
  - ostatní klíče → rozúčtované náklady (služby). Rozdělení mezi byty metodou největšího
    zbytku v haléřích → součet podílů bytů = přesně částka nákladu.
      'area_sqm' plocha, 'share' spoluvlastnický podíl (services/shares.py), 'persons' osoboměsíce, 'equal' rovným dílem, jiný klíč = plocha.

Osoboměsíce (klíč 'persons'):
  Osoba s counts_for_services = 1 se v měsíci započte, pokud byla v bytě aspoň jeden den
  daného měsíce (valid_from <= poslední den měsíce a (valid_to prázdné nebo >= první den)).
  Započítávají se jen aktivní měsíce bytu = měsíce od zahájení hospodaření, které nejsou
  u bytu ignorované. Byt bez jakéhokoli záznamu osob → persons_count × aktivní měsíce.

Jednotný příspěvek (předpis jen v poli repair_fund, zálohy na služby = 0):
  V měsících, kdy byt platí jednotný příspěvek, nemá zálohy na služby – podíl nákladů
  na služby připadající na tyto měsíce (náklad bytu × jednotné měsíce / předepsané měsíce)
  se hradí z příspěvku bytu (snižuje příspěvek do FO, „services_covered_by_contributions“).

Úhrada nedoplatku z vyúčtování:
  Platba s vyplněným `settlement_year` hradí nedoplatek z vyúčtování za daný rok. Do záloh
  ani do FO se nepočítá (jen na bankovní účet), jinak by se v dalším roce tvářila jako přeplatek.

Výsledek vyúčtování služeb:
  balance = zálohy na služby (+ krytí z jednotného příspěvku) − skutečné náklady bytu
          (+ převod z minulého roku při surplus_handling = 'carry_over').
  Přeplatek se dle zákona č. 67/2013 Sb. vrací do 4 měsíců od doručení vyúčtování
  ('refund', výchozí), nebo převádí do dalšího roku dle usnesení ('carry_over').
  Výsledek služeb NIKDY nevstupuje do fondu oprav (viz services/balances.py).
"""
import calendar
from datetime import date, datetime
from typing import Dict, List, Optional

from database import dict_from_row
from bank_accounts import primary_symbol
from services.money import allocate_largest_remainder, round2
from services.shares import share_weights
from services.periods import (
    active_months, load_prescriptions, operations_start, parse_date, payment_fund_part, period_info,
    prescription_for_month, prescription_parts, representative_month,
)

ALLOCATION_KEYS = ("area_sqm", "share", "persons", "equal")


def _ignored_set(conn, year: int):
    rows = conn.execute("SELECT apartment_id, month FROM payment_ignored_months WHERE year = ?", (year,)).fetchall()
    return {(int(r["apartment_id"]), int(r["month"])) for r in rows}


def _person_months(conn, year: int, apartments, months_by_apt: Dict[int, List[int]]):
    """{apt_id: (osoboměsíce, zdroj 'residents' | 'persons_count', {měsíc: počet osob})}"""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(apartment_residents)").fetchall()]
    has_dates = "valid_from" in cols and "valid_to" in cols
    rows = conn.execute(
        f"SELECT apartment_id, counts_for_services{', valid_from, valid_to' if has_dates else ''} FROM apartment_residents"
    ).fetchall() if cols else []
    by_apt: Dict[int, list] = {}
    for r in rows:
        by_apt.setdefault(int(r["apartment_id"]), []).append(r)

    out = {}
    for apt in apartments:
        apt_id = apt["id"]
        months = months_by_apt.get(apt_id, [])
        recs = by_apt.get(apt_id)
        if not recs:
            pc = int(apt["persons_count"] or 0)
            out[apt_id] = (pc * len(months), "persons_count", {m: pc for m in months})
            continue
        per_month = {}
        for m in months:
            first = date(year, m, 1)
            last = date(year, m, calendar.monthrange(year, m)[1])
            cnt = 0
            for r in recs:
                if not r["counts_for_services"]:
                    continue
                vf = parse_date(r["valid_from"]) if has_dates else None
                vt = parse_date(r["valid_to"]) if has_dates else None
                if vf and vf > last:
                    continue
                if vt and vt < first:
                    continue
                cnt += 1
            per_month[m] = cnt
        out[apt_id] = (sum(per_month.values()), "residents", per_month)
    return out


def year_core(conn, year: int, start: Optional[Dict] = None) -> Dict:
    """Jádro výpočtu roku: rozpad plateb, rozúčtování nákladů, krytí služeb, výsledek bytu za rok.

    Používá ho vyúčtování i services/balances.py (fond oprav) – jediný zdroj pravdy.
    """
    start = start or operations_start(conn)
    apartments = conn.execute("SELECT * FROM apartments ORDER BY unit_number ASC").fetchall()
    expenses = conn.execute("SELECT * FROM expenses WHERE year = ? ORDER BY date ASC, id ASC", (year,)).fetchall()
    payments = conn.execute("SELECT * FROM payments WHERE year = ? AND settlement_year IS NULL", (year,)).fetchall()
    presc = load_prescriptions(conn, year)
    ignored = _ignored_set(conn, year)
    act = active_months(start, year)

    months_by_apt = {a["id"]: [m for m in act if (a["id"], m) not in ignored] for a in apartments}
    pm = _person_months(conn, year, apartments, months_by_apt)

    apt_data: Dict[int, Dict] = {}
    for a in apartments:
        apt_id = a["id"]
        rows = presc.get(apt_id, [])
        paid_total = paid_rf = paid_srv = 0.0
        for p in payments:
            if p["apartment_id"] != apt_id:
                continue
            amt = float(p["amount"] or 0.0)
            pr = prescription_for_month(rows, int(p["month"] or 1))
            rf_part = payment_fund_part(amt, pr)
            paid_total += amt
            paid_rf += rf_part
            paid_srv += amt - rf_part
        unified_months = prescribed_months = 0
        prescribed_rf = prescribed_srv = 0.0
        for m in months_by_apt[apt_id]:
            rf, srv = prescription_parts(prescription_for_month(rows, m))
            if rf + srv > 0:
                prescribed_months += 1
                prescribed_rf += rf
                prescribed_srv += srv
                if srv <= 0:
                    unified_months += 1
        apt_data[apt_id] = {
            "paid_total": round2(paid_total),
            "paid_rf_gross": round2(paid_rf),
            "paid_services_advances": round2(paid_srv),
            "unified_months": unified_months,
            "prescribed_months": prescribed_months,
            "prescribed_rf_year": round2(prescribed_rf),
            "prescribed_services_year": round2(prescribed_srv),
            "unified_ratio": (unified_months / prescribed_months) if prescribed_months else 0.0,
            "person_months": pm[apt_id][0],
            "person_months_source": pm[apt_id][1],
            "persons_by_month": pm[apt_id][2],
            "actual_cost": 0.0,
        }

    total_area = sum(float(a["area_sqm"] or 0.0) for a in apartments)
    total_pm = sum(d["person_months"] for d in apt_data.values())

    shares_by_apt, _ = share_weights(apartments)
    allocations: Dict[int, Dict[int, float]] = {}
    for exp in expenses:
        key = exp["allocation_key"] or "area_sqm"
        if key == "repair_fund":
            continue
        if key == "persons":
            weights = [(a["id"], apt_data[a["id"]]["person_months"]) for a in apartments]
        elif key == "share":
            weights = [(a["id"], float(shares_by_apt[a["id"]])) for a in apartments]
        elif key == "equal":
            weights = [(a["id"], 1.0) for a in apartments]
        else:
            weights = [(a["id"], float(a["area_sqm"] or 0.0)) for a in apartments]
        shares = allocate_largest_remainder(float(exp["amount"] or 0.0), weights)
        allocations[exp["id"]] = shares
        for apt_id, s in shares.items():
            apt_data[apt_id]["actual_cost"] += s

    for d in apt_data.values():
        d["actual_cost"] = round2(d["actual_cost"])
        covered = round2(d["actual_cost"] * d["unified_ratio"])
        d["services_covered_by_contributions"] = covered
        d["paid_services"] = round2(d["paid_services_advances"] + covered)
        d["paid_rf_net"] = round2(d["paid_rf_gross"] - covered)
        d["balance_year"] = round2(d["paid_services"] - d["actual_cost"])

    return {
        "year": year,
        "start": start,
        "apartments": apartments,
        "expenses": expenses,
        "prescriptions": presc,
        "allocations": allocations,
        "apt": apt_data,
        "total_area": total_area,
        "share_weights": shares_by_apt,
        "total_person_months": total_pm,
        "repair_fund_expenses": round2(sum(float(e["amount"] or 0.0) for e in expenses if e["allocation_key"] == "repair_fund")),
    }


def surplus_settings(conn) -> Dict:
    row = conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()
    keys = row.keys() if row else []
    mode = (row["surplus_handling"] if row and "surplus_handling" in keys else None) or "refund"
    if mode not in ("refund", "carry_over"):
        mode = "refund"
    ref = (row["surplus_resolution_ref"] if row and "surplus_resolution_ref" in keys else None) or ""
    return {"surplus_handling": mode, "surplus_resolution_ref": ref}


def settlement_payments(conn, year: int, as_of: Optional[date] = None) -> Dict[int, float]:
    """{apartment_id: uhrazeno na nedoplatek z vyúčtování za rok `year`} (platby se settlement_year)."""
    rows = conn.execute(
        "SELECT apartment_id, SUM(amount) AS s FROM payments WHERE settlement_year = ? AND payment_date <= ? GROUP BY apartment_id",
        (year, as_of.isoformat() if as_of else "9999-12-31"),
    ).fetchall()
    return {int(r["apartment_id"]): round2(r["s"]) for r in rows}


def carried_over_balances(conn, year: int, start: Optional[Dict] = None, mode: Optional[str] = None) -> Dict[int, float]:
    """Převod výsledku služeb z předchozích let (jen při surplus_handling = 'carry_over')."""
    start = start or operations_start(conn)
    mode = mode or surplus_settings(conn)["surplus_handling"]
    carried: Dict[int, float] = {}
    if mode != "carry_over":
        return carried
    for y in range(start["year"], year):
        core = year_core(conn, y, start)
        for apt_id, d in core["apt"].items():
            carried[apt_id] = round2(carried.get(apt_id, 0.0) + d["balance_year"])
        for apt_id, paid in settlement_payments(conn, y).items():  # doplacený nedoplatek se dál nepřevádí
            if apt_id in carried:
                carried[apt_id] = round2(carried[apt_id] + paid)
    return carried


def _add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _fmt_date_cz(d: date) -> str:
    return f"{d.day}. {d.month}. {d.year}"


DELIVERY_METHODS = {
    "osobne": "osobně",
    "email": "e-mailem",
    "posta": "poštou",
    "datova_schranka": "datovou schránkou",
}


def load_deliveries(conn, year: int) -> Dict[int, dict]:
    """{apartment_id: záznam o doručení vyúčtování za rok} (prázdné, pokud tabulka ještě neexistuje)."""
    try:
        rows = conn.execute(
            "SELECT id, apartment_id, year, delivered_date, method, note FROM settlement_deliveries WHERE year = ?",
            (year,),
        ).fetchall()
    except Exception:
        return {}
    return {int(r["apartment_id"]): dict(r) for r in rows}


def calculate_settlement(conn, year: int, delivery_date: Optional[str] = None) -> dict:
    from services.balances import repair_fund_balance  # lokálně – balances importuje year_core

    svj = conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()
    start = operations_start(conn)
    core = year_core(conn, year, start)
    apartments = core["apartments"]
    expenses = core["expenses"]
    settings = surplus_settings(conn)
    mode = settings["surplus_handling"]
    resolution_ref = settings["surplus_resolution_ref"].strip()
    carried = carried_over_balances(conn, year, start, mode)

    total_area = core["total_area"] or 1.0
    total_persons = sum(int(a["persons_count"] or 0) for a in apartments) or 1
    total_pm = core["total_person_months"]
    apt_count = len(apartments) or 1

    # Lhůta pro vrácení přeplatku: 4 měsíce od doručení vyúčtování (§ 7 odst. 3 zák. 67/2013 Sb.).
    # Bez data doručení se počítá s nejzazším doručením 30. 4. následujícího roku → 30. 8.
    deliv = parse_date(delivery_date) or date(year + 1, 4, 30)
    refund_due = _add_months(deliv, 4)
    # Skutečné doručení u jednotlivých bytů (evidence settlement_deliveries) má přednost
    deliveries = load_deliveries(conn, year)
    paid_deficits = settlement_payments(conn, year)

    # 1. Rozdělení nákladů podle kategorií
    categories_summary = {}
    total_expenses_all = total_services_expenses = total_repair_fund_expenses = 0.0
    for exp in expenses:
        cat = exp["category"]
        amount = float(exp["amount"] or 0.0)
        alloc_key = exp["allocation_key"]
        total_expenses_all += amount
        if alloc_key == "repair_fund":
            total_repair_fund_expenses += amount
        else:
            total_services_expenses += amount
        if cat not in categories_summary:
            categories_summary[cat] = {
                "category": cat,
                "category_name": exp["category_name"],
                "total_amount": 0.0,
                "allocation_key": alloc_key,
                "items": []
            }
        categories_summary[cat]["total_amount"] = round2(categories_summary[cat]["total_amount"] + amount)
        categories_summary[cat]["items"].append(dict_from_row(exp))

    rep_month = representative_month(year)
    settlements = []
    total_shares = sum(core["share_weights"].values())
    for apt in apartments:
        apt_id = apt["id"]
        d = core["apt"][apt_id]
        area = float(apt["area_sqm"] or 0.0)
        persons = int(apt["persons_count"] or 0)
        share_ratio = area / total_area
        ownership = float(core["share_weights"][apt_id] / total_shares) if total_shares else 0.0

        rows = core["prescriptions"].get(apt_id, [])
        rep = prescription_for_month(rows, rep_month) or (rows[0] if rows else None)
        monthly_rf, monthly_services = prescription_parts(rep)

        allocated_items = []
        for exp in expenses:
            if exp["id"] not in core["allocations"]:
                continue
            amt = float(exp["amount"] or 0.0)
            key = exp["allocation_key"]
            apt_cost = core["allocations"][exp["id"]][apt_id]
            if key == "persons":
                formula_desc = f"{d['person_months']} osoboměsíců / {total_pm} osoboměsíců z {round2(amt)} Kč"
            elif key == "share":
                formula_desc = f"{round(ownership * 100, 2)} % z {round2(amt)} Kč (spoluvlastnický podíl)"
            elif key == "equal":
                formula_desc = f"1/{apt_count} z {round2(amt)} Kč"
            elif key == "area_sqm":
                formula_desc = f"{round(share_ratio * 100, 2)} % z {round2(amt)} Kč (plocha {area} m2)"
            else:
                formula_desc = f"Dle podlahové plochy ({round(share_ratio * 100, 2)} % z {round2(amt)} Kč)"
            allocated_items.append({
                "expense_id": exp["id"],
                "description": exp["description"],
                "category": exp["category"],
                "category_name": exp["category_name"],
                "allocation_key": key,
                "total_expense": amt,
                "apt_share_amount": apt_cost,
                "formula": formula_desc
            })

        carried_in = carried.get(apt_id, 0.0)
        balance = round2(d["balance_year"] + carried_in)
        owner_account = apt["owner_bank_account"] or ""
        delivery = deliveries.get(apt_id)
        apt_deliv = parse_date(delivery["delivered_date"]) if delivery else None
        if apt_deliv:
            apt_due, due_source = _add_months(apt_deliv, 4), "delivered"
        else:
            apt_due, due_source = refund_due, ("param" if parse_date(delivery_date) else "default")
        if balance > 0.004:
            if mode == "carry_over":
                status = "carry_over"
                label = f"PŘEVOD DO ROKU {year + 1}" + (f" dle {resolution_ref}" if resolution_ref else " (chybí odkaz na usnesení / dohodu)")
            else:
                status = "refund"
                label = (f"PŘEPLATEK K VRÁCENÍ do {_fmt_date_cz(apt_due)} (4 měsíce od doručení vyúčtování)"
                         + (f" na účet {owner_account}" if owner_account else ""))
        elif balance < -0.004:
            status = "deficit"
            label = f"NEDOPLATEK (vlastník doplatí do {_fmt_date_cz(apt_due)})"
        else:
            status = "settled"
            label = "VYROVNÁNO (bez přeplatku i nedoplatku)"

        settlements.append({
            "apartment_id": apt_id,
            "unit_number": apt["unit_number"],
            "designation": apt["designation"],
            "owner_name": apt["owner_name"],
            "owner_email": apt["owner_email"],
            "owner_phone": apt["owner_phone"],
            "owner_bank_account": owner_account,
            "variable_symbol": primary_symbol(apt["variable_symbol"]),
            "area_sqm": area,
            "share_percent": round(ownership * 100, 2),
            "persons_count": persons,
            "person_months": d["person_months"],
            "person_months_source": d["person_months_source"],
            "persons_by_month": d["persons_by_month"],
            "advances": {
                "monthly_prescribed_services": round2(monthly_services),
                "monthly_prescribed_repair_fund": round2(monthly_rf),
                "total_paid_year": d["paid_total"],
                "paid_services": d["paid_services"],
                "paid_repair_fund": d["paid_rf_net"],
                "paid_services_advances": d["paid_services_advances"],
                "services_covered_by_contributions": d["services_covered_by_contributions"],
                "paid_repair_fund_gross": d["paid_rf_gross"],
                "prescribed_services_year": d["prescribed_services_year"],
                "prescribed_repair_fund_year": d["prescribed_rf_year"],
                "unified_contribution_months": d["unified_months"],
                "prescribed_months": d["prescribed_months"],
            },
            "actual_services_cost": d["actual_cost"],
            "balance_current_year": d["balance_year"],
            "carried_over_from_previous": carried_in,
            "balance": balance,
            "deficit_paid": paid_deficits.get(apt_id, 0.0),
            "deficit_outstanding": round2(max(0.0, -balance - paid_deficits.get(apt_id, 0.0))) if status == "deficit" else 0.0,
            "result_type": "surplus" if balance >= 0 else "deficit",
            "result_status": status,
            "result_label": label,
            "refund_due_date": apt_due.isoformat() if status in ("refund", "deficit") else None,
            "refund_account": owner_account if status == "refund" else None,
            "due_date_source": due_source,
            "delivery": delivery,
            "allocated_items": allocated_items
        })

    # Fond oprav – jediný zdroj pravdy (services/balances.py)
    start_year = start["year"]
    initial_rf = repair_fund_balance(conn, year - 1) if year > start_year else round2(svj["initial_repair_fund"] if svj else 0.0)
    total_rf_contributions = round2(sum(s["advances"]["paid_repair_fund"] for s in settlements))
    current_repair_fund = repair_fund_balance(conn, year)

    period = period_info(start, year)
    return {
        "year": year,
        **period,
        "svj": dict_from_row(svj),
        "surplus_handling": mode,
        "surplus_resolution_ref": resolution_ref,
        "refund_due_date": refund_due.isoformat(),
        "deliveries_summary": {
            "delivered": sum(1 for s in settlements if s["delivery"]),
            "total": len(settlements),
        },
        "total_area_sqm": round(total_area, 2),
        "total_persons": total_persons,
        "total_person_months": total_pm,
        "summary": {
            "total_expenses_all": round2(total_expenses_all),
            "total_services_expenses": round2(total_services_expenses),
            "total_repair_fund_expenses": round2(total_repair_fund_expenses),
            "initial_repair_fund": initial_rf,
            "total_repair_fund_income": total_rf_contributions,
            "current_repair_fund_balance": current_repair_fund,
            "total_services_paid": round2(sum(s["advances"]["paid_services"] for s in settlements)),
            "total_services_covered_by_contributions": round2(sum(s["advances"]["services_covered_by_contributions"] for s in settlements)),
            "total_refund": round2(sum(s["balance"] for s in settlements if s["result_status"] == "refund")),
            "total_carry_over": round2(sum(s["balance"] for s in settlements if s["result_status"] == "carry_over")),
            "total_deficit": round2(sum(-s["balance"] for s in settlements if s["result_status"] == "deficit")),
        },
        "categories": list(categories_summary.values()),
        "settlements": settlements
    }
