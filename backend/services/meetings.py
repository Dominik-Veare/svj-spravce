"""Shromáždění vlastníků a rozhodování per rollam – výpočetní logika.

Právní rámec (občanský zákoník č. 89/2012 Sb., § 1205–1214; stanovy mohou určit jinak):
- shromáždění se svolává aspoň 1× ročně, pozvánka s programem nejméně 15 dní předem,
- usnášeníschopnost = přítomni vlastníci s většinou VŠECH hlasů (přesně 50 % nestačí),
- hlasy podle velikosti spoluvlastnických podílů na společných částech,
- rozhoduje většina hlasů přítomných, není-li stanoveno jinak (typ většiny u bodu),
- zápis do 30 dní, per rollam – většina se počítá ze všech hlasů, nevyjádření = nesouhlas.

Lhůty (15 / 30 dní) jsou v `svj_info.meeting_invitation_days` / `meeting_minutes_days`.

Podle stanov SVJ (nastavení v `svj_info`):
- náhradní shromáždění (druh 'assembly' se `substitute_for_id`) za neusnášeníschopné původní se SVOLÁ
  (rozešle pozvánku) do `substitute_meeting_days` dní (výchozí 15) a je usnášeníschopné za přítomnosti vlastníků s alespoň
  `substitute_quorum_percent` % všech hlasů (výchozí 51, hranice včetně); pravidla většiny se nemění,
- per rollam: vlastník se vyjadřuje do `per_rollam_response_days` dní (výchozí 15) od doručení výzvy;
  odpovědi doručené po termínu (`meeting_date`) se nezapočítávají.

Výpočty hlasů probíhají v přesných zlomcích (Fraction), aby hranice přesně 50 % / 75 %
nebyla ovlivněna zaokrouhlením desetinných čísel.
"""
from datetime import date, timedelta
from fractions import Fraction
from typing import Dict, List, Optional

from services.shares import share_weights
from services.periods import parse_date

KINDS = ("assembly", "founding", "per_rollam")
# Ustavující shromáždění (při založení SVJ) se vede jako zasedání – stejná prezence, hlasování i zápis.
KIND_LABELS = {"assembly": "Shromáždění", "founding": "Ustavující shromáždění", "per_rollam": "Per rollam"}
STATUSES = ("planned", "held", "closed")
RESULTS = ("approved", "rejected", "pending")
VOTES = ("for", "against", "abstain")

MAJORITY_TYPES = {
    "simple_present": "Prostá většina přítomných",
    "three_quarters_present": "Tři čtvrtiny přítomných",
    "majority_all": "Většina všech hlasů",
    "unanimous": "Souhlas všech vlastníků",
}

RESOLUTION_TYPES = {
    "general": "Obecné usnesení",
    "financial_statements": "Schválení účetní závěrky",
    "budget": "Rozpočet / plán hospodaření",
    "contributions": "Výše příspěvků",
    "surplus_carry_over": "Převod přeplatků do dalšího roku",
    "settlement_method": "Způsob rozúčtování",
    "board_election": "Volba orgánů",
    "bylaws_change": "Změna stanov",
}

DEFAULT_INVITATION_DAYS = 15
DEFAULT_MINUTES_DAYS = 30
DEFAULT_SUBSTITUTE_DAYS = 15
DEFAULT_SUBSTITUTE_QUORUM = 51.0
DEFAULT_PER_ROLLAM_DAYS = 15
SUBSTITUTE_LABEL = "Náhradní shromáždění"


def _frac(value) -> Fraction:
    try:
        return Fraction(str(round(float(value or 0.0), 6)))
    except (TypeError, ValueError):
        return Fraction(0)


def fmt_date_cz(iso: str) -> str:
    d = parse_date(iso) if iso else None
    return f"{d.day}. {d.month}. {d.year}" if d else (iso or "")


def get_settings(conn) -> Dict[str, float]:
    row = conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()
    keys = row.keys() if row else []

    def val(key, default):
        if key not in keys or row[key] is None:
            return default
        try:
            return max(0, int(row[key]))
        except (TypeError, ValueError):
            return default

    def pct(key, default):
        if key not in keys or row[key] is None:
            return default
        try:
            v = float(row[key])
        except (TypeError, ValueError):
            return default
        return v if 0 < v <= 100 else default

    return {
        "invitation_days": val("meeting_invitation_days", DEFAULT_INVITATION_DAYS),
        "minutes_days": val("meeting_minutes_days", DEFAULT_MINUTES_DAYS),
        "substitute_days": val("substitute_meeting_days", DEFAULT_SUBSTITUTE_DAYS),
        "substitute_quorum_percent": pct("substitute_quorum_percent", DEFAULT_SUBSTITUTE_QUORUM),
        "per_rollam_days": val("per_rollam_response_days", DEFAULT_PER_ROLLAM_DAYS),
    }


def is_substitute(meeting: dict) -> bool:
    """Náhradní shromáždění = zasedání (druh 'assembly') navázané na neusnášeníschopné původní."""
    return (meeting or {}).get("kind") == "assembly" and bool((meeting or {}).get("substitute_for_id"))


def quorum_percent_for(meeting: dict, settings: Dict[str, float]) -> Optional[float]:
    """Kvórum v % všech hlasů (≥) u náhradního shromáždění; None = běžná většina všech hlasů (> 50 %)."""
    return settings["substitute_quorum_percent"] if is_substitute(meeting) else None


def fmt_pct_cz(value: float) -> str:
    v = float(value)
    return str(int(v)) if v == int(v) else f"{v:.2f}".rstrip("0").replace(".", ",")


def quorum_rule(quorum_percent: Optional[float]) -> str:
    if quorum_percent is None:
        return "přítomnost vlastníků s většinou všech hlasů (více než 50 %)"
    return f"přítomnost vlastníků s alespoň {fmt_pct_cz(quorum_percent)} % všech hlasů (náhradní shromáždění podle stanov)"


# ------------------------------------------------------------------
# Hlasy podle spoluvlastnických podílů
# ------------------------------------------------------------------
def apartment_weights(conn, meeting_id: Optional[int] = None) -> List[dict]:
    """Byty s váhou hlasu. U shromáždění se zafixovaným stavem (uzavření) se použije
    uložená váha `meeting_attendance.vote_weight`, aby pozdější změna ploch nepřepsala historii."""
    apts = [dict(r) for r in conn.execute("SELECT * FROM apartments ORDER BY unit_number").fetchall()]
    snap = {}
    if meeting_id is not None:
        for r in conn.execute(
            "SELECT apartment_id, vote_weight FROM meeting_attendance WHERE meeting_id = ? AND vote_weight IS NOT NULL",
            (meeting_id,),
        ).fetchall():
            snap[r[0]] = _frac(r[1])
    live, _ = share_weights(apts)  # podíl z prohlášení vlastníka, jinak podlahová plocha
    out = []
    for a in apts:
        w = snap.get(a["id"], live[a["id"]])
        out.append({
            "apartment_id": a["id"],
            "unit_number": a["unit_number"],
            "designation": a["designation"],
            "owner_name": a["owner_name"],
            "owner_email": a.get("owner_email") or "",
            "area_sqm": a.get("area_sqm"),
            "_w": w,
        })
    total = sum((a["_w"] for a in out), Fraction(0))
    for a in out:
        a["weight"] = float(a["_w"])
        a["share_percent"] = round(float(a["_w"] / total * 100), 2) if total else 0.0
    return out


def is_quorate(present_w: Fraction, total_w: Fraction, quorum_percent: Optional[float] = None) -> bool:
    """Usnášeníschopnost: přítomní mají VĚTŠINU všech hlasů (> 50 %, přesně polovina nestačí).

    U náhradního shromáždění (`quorum_percent`, např. 51) stačí přítomnost vlastníků s alespoň
    `quorum_percent` % všech hlasů – hranice včetně, počítáno přesně ve zlomcích."""
    if total_w <= 0:
        return False
    if quorum_percent is None:
        return present_w * 2 > total_w
    return present_w * 100 >= total_w * _frac(quorum_percent)


def majority_met(majority_type: str, for_w: Fraction, present_w: Fraction, total_w: Fraction,
                 per_rollam: bool = False) -> bool:
    """Je splněna požadovaná většina? U per rollam se vždy počítá ze všech hlasů."""
    base = total_w if per_rollam else present_w
    if total_w <= 0:
        return False
    if majority_type == "unanimous":
        return for_w >= total_w
    if majority_type == "majority_all":
        return for_w * 2 > total_w
    if majority_type == "three_quarters_present":
        return base > 0 and for_w * 4 >= base * 3
    # simple_present (výchozí)
    return base > 0 and for_w * 2 > base


def majority_description(majority_type: str, per_rollam: bool) -> str:
    if majority_type == "unanimous":
        return "souhlas všech vlastníků (100 % všech hlasů)"
    if majority_type == "majority_all" or (per_rollam and majority_type == "simple_present"):
        return "více než 50 % všech hlasů"
    if majority_type == "three_quarters_present":
        return "alespoň 75 % všech hlasů" if per_rollam else "alespoň 75 % hlasů přítomných"
    return "více než 50 % hlasů přítomných"


def _pct(part: Fraction, whole: Fraction) -> float:
    return round(float(part / whole * 100), 2) if whole else 0.0


def is_late_response(vote: dict, response_deadline: Optional[date]) -> bool:
    """Odpověď per rollam doručená po termínu pro odpovědi se nezapočítává."""
    if not response_deadline:
        return False
    d = parse_date(vote.get("response_date") or "")
    return bool(d and d > response_deadline)


def evaluate_item(item: dict, kind: str, weights: Dict[int, Fraction], present_ids: set,
                  votes: List[dict], deadline_passed: bool = False,
                  quorum_percent: Optional[float] = None, response_deadline: Optional[date] = None) -> dict:
    """Vyhodnocení jednoho bodu. Vrací součty hlasů, procenta a vypočtený výsledek.

    `quorum_percent` = snížené kvórum náhradního shromáždění; `response_deadline` = termín per rollam
    (odpovědi s pozdějším datem doručení se nezapočítávají)."""
    per_rollam = kind == "per_rollam"
    total_w = sum(weights.values(), Fraction(0))
    voters = set(weights) if per_rollam else (present_ids & set(weights))
    present_w = sum((weights[a] for a in voters), Fraction(0)) if not per_rollam else total_w
    sums = {"for": Fraction(0), "against": Fraction(0), "abstain": Fraction(0)}
    counted = 0
    late = 0
    for v in votes:
        aid = v["apartment_id"]
        if per_rollam and is_late_response(v, response_deadline):
            late += 1
            continue
        if aid in voters and v["vote"] in sums:
            sums[v["vote"]] += weights[aid]
            counted += 1
    voted_w = sums["for"] + sums["against"] + sums["abstain"]
    not_voted_w = (total_w if per_rollam else present_w) - voted_w
    mtype = item.get("majority_type") or "simple_present"
    met = majority_met(mtype, sums["for"], present_w, total_w, per_rollam)
    quorate = True if per_rollam else is_quorate(present_w, total_w, quorum_percent)

    reason = ""
    if per_rollam:
        all_responded = counted >= len(weights) and len(weights) > 0
        if met:
            result = "approved"
        elif counted == 0 and not deadline_passed:
            result, reason = "pending", "zatím žádné odpovědi"
        elif all_responded or deadline_passed:
            result = "rejected"
            reason = "nevyjádření ve lhůtě se počítá jako nesouhlas" if not all_responded else ""
        else:
            result, reason = "pending", "čeká se na odpovědi do konce lhůty"
    else:
        if counted == 0:
            result, reason = "pending", "hlasování nezaznamenáno"
        elif not quorate:
            result, reason = "rejected", "shromáždění není usnášeníschopné"
        else:
            result = "approved" if met else "rejected"

    return {
        "votes_for": float(sums["for"]),
        "votes_against": float(sums["against"]),
        "votes_abstain": float(sums["abstain"]),
        "votes_not_cast": float(not_voted_w),
        "for_percent_of_present": _pct(sums["for"], present_w),
        "for_percent_of_all": _pct(sums["for"], total_w),
        "against_percent_of_present": _pct(sums["against"], present_w),
        "abstain_percent_of_present": _pct(sums["abstain"], present_w),
        "base_votes": float(total_w if per_rollam else present_w),
        "votes_counted": counted,
        "votes_late": late,
        "majority_label": MAJORITY_TYPES.get(mtype, mtype),
        "majority_rule": majority_description(mtype, per_rollam),
        "majority_met": met,
        "computed_result": result,
        "computed_reason": reason,
    }


# ------------------------------------------------------------------
# Lhůty
# ------------------------------------------------------------------
def deadlines(meeting: dict, settings: Dict[str, int], today: date) -> dict:
    """Kontrola lhůty pozvánky (výzvy) a zápisu."""
    per_rollam = meeting.get("kind") == "per_rollam"
    # Per rollam: termín pro odpovědi nesmí být kratší než lhůta pro vyjádření podle stanov
    inv_days = settings.get("per_rollam_days", DEFAULT_PER_ROLLAM_DAYS) if per_rollam else settings["invitation_days"]
    min_days = settings["minutes_days"]
    mdate = parse_date(meeting.get("meeting_date") or "")
    sent = parse_date(meeting.get("invitation_sent_date") or "")
    minutes = parse_date(meeting.get("minutes_date") or "")

    inv = {"required_days": inv_days, "sent_date": sent.isoformat() if sent else "",
           "latest_send_date": "", "days_before": None, "days_left": None, "status": "na", "message": ""}
    if mdate:
        latest = mdate - timedelta(days=inv_days)
        inv["latest_send_date"] = latest.isoformat()
        what = "Výzva k hlasování" if per_rollam else "Pozvánka"
        if sent:
            inv["days_before"] = (mdate - sent).days
            if inv["days_before"] >= inv_days:
                inv["status"] = "ok"
                inv["message"] = (f"Výzva rozeslána {inv['days_before']} dní před termínem pro odpovědi "
                                  f"(lhůta pro vyjádření nejméně {inv_days} dní)." if per_rollam else
                                  f"{what} rozeslána {inv['days_before']} dní předem (požadováno nejméně {inv_days}).")
            else:
                inv["status"] = "short"
                inv["message"] = (f"Termín pro odpovědi je jen {inv['days_before']} dní od rozeslání výzvy – podle stanov "
                                  f"má mít vlastník na vyjádření nejméně {inv_days} dní. Termín posuňte nejméně na "
                                  f"{fmt_date_cz((sent + timedelta(days=inv_days)).isoformat())}." if per_rollam else
                                  f"{what} rozeslána jen {inv['days_before']} dní předem – požadováno nejméně {inv_days} dní."
                                  " Shromáždění zvažte přesunout na pozdější termín.")
        elif meeting.get("status") == "planned":
            inv["days_left"] = (latest - today).days
            if today > latest:
                inv["status"] = "overdue"
                inv["message"] = (f"{what} měla být rozeslána nejpozději {fmt_date_cz(latest.isoformat())} "
                                  f"({inv_days} dní předem). Lhůta už nelze dodržet.")
            else:
                inv["status"] = "pending"
                inv["message"] = f"{what} je třeba rozeslat nejpozději {fmt_date_cz(latest.isoformat())} (zbývá {inv['days_left']} dní)."
        else:
            inv["status"] = "missing"
            inv["message"] = f"Není zaznamenáno datum rozeslání {'výzvy' if per_rollam else 'pozvánky'}."

    mn = {"required_days": min_days, "due_date": "", "minutes_date": minutes.isoformat() if minutes else "",
          "days_left": None, "status": "na", "message": ""}
    if mdate:
        due = mdate + timedelta(days=min_days)
        mn["due_date"] = due.isoformat()
        what = "Oznámení výsledku" if per_rollam else "Zápis"
        if minutes:
            late = (minutes - due).days
            mn["status"] = "ok" if late <= 0 else "late"
            mn["message"] = (f"{what} vyhotoven {fmt_date_cz(minutes.isoformat())}."
                             + (f" Po lhůtě o {late} dní." if late > 0 else ""))
        elif meeting.get("status") != "planned" or mdate <= today:
            mn["days_left"] = (due - today).days
            if today > due:
                mn["status"] = "overdue"
                mn["message"] = f"{what} měl být vyhotoven do {fmt_date_cz(due.isoformat())} ({min_days} dní). Lhůta uplynula."
            else:
                mn["status"] = "pending"
                mn["message"] = f"{what} je třeba vyhotovit do {fmt_date_cz(due.isoformat())} (zbývá {mn['days_left']} dní)."
    return {"invitation": inv, "minutes": mn}


# ------------------------------------------------------------------
# Detail shromáždění
# ------------------------------------------------------------------
def _attendance(conn, meeting_id: int) -> Dict[int, dict]:
    return {r["apartment_id"]: dict(r) for r in conn.execute(
        "SELECT * FROM meeting_attendance WHERE meeting_id = ?", (meeting_id,)).fetchall()}


def _votes_by_item(conn, meeting_id: int) -> Dict[int, List[dict]]:
    out: Dict[int, List[dict]] = {}
    for r in conn.execute("""
        SELECT v.* FROM meeting_votes v JOIN meeting_items i ON i.id = v.item_id
        WHERE i.meeting_id = ? ORDER BY v.apartment_id
    """, (meeting_id,)).fetchall():
        out.setdefault(r["item_id"], []).append(dict(r))
    return out


def surplus_ref_text(meeting: dict, item: dict) -> str:
    when = fmt_date_cz(meeting.get("meeting_date") or "")
    if meeting.get("kind") == "per_rollam":
        return f"usnesení shromáždění přijaté per rollam ke dni {when} bod {item.get('order_no')}"
    return f"usnesení shromáždění ze dne {when} bod {item.get('order_no')}"


# ------------------------------------------------------------------
# Náhradní shromáždění (stanovy: konat do X dní, snížené kvórum)
# ------------------------------------------------------------------
def substitute_deadline_check(original_date: str, substitute_date: str, days: int,
                              invitation_sent_date: str = "") -> dict:
    """Lhůta pro SVOLÁNÍ náhradního shromáždění.

    Stanovy: „může statutární orgán navrhnout do 15 dnů konání náhradního shromáždění“.
    Lhůta se vztahuje na svolání (rozeslání pozvánky) – samotné konání pak musí respektovat
    lhůtu pozvánky (15 dní předem), jinak by obě lhůty nešlo dodržet současně.
    Náhradní shromáždění se musí konat až po původním.
    """
    orig = parse_date(original_date or "")
    sub = parse_date(substitute_date or "")
    inv = parse_date(invitation_sent_date or "")
    out = {"required_days": days, "latest_date": "", "days_after": None, "status": "na", "message": "",
           "applies_to": "invitation"}
    if not orig:
        return out
    latest = orig + timedelta(days=days)
    out["latest_date"] = latest.isoformat()
    if sub and (sub - orig).days <= 0:
        out["status"] = "invalid"
        out["message"] = "Náhradní shromáždění se musí konat až po původním shromáždění."
        return out
    if not inv:
        out["status"] = "pending"
        out["message"] = (f"Pozvánku na náhradní shromáždění rozešlete podle stanov nejpozději do {days} dní "
                          f"od původního shromáždění, tj. do {fmt_date_cz(latest.isoformat())}.")
        return out
    out["days_after"] = (inv - orig).days
    if inv <= latest:
        out["status"] = "ok"
        out["message"] = (f"Náhradní shromáždění svoláno {fmt_date_cz(inv.isoformat())} – v lhůtě {days} dní "
                          f"od původního shromáždění.")
    else:
        out["status"] = "late"
        out["message"] = (f"Pozvánka na náhradní shromáždění byla rozeslána až {out['days_after']} dní po původním – "
                          f"podle stanov se má svolat nejpozději do {days} dní, tj. do {fmt_date_cz(latest.isoformat())}.")
    return out


def _suggest_substitute_date(orig: Optional[date], settings: Dict[str, float], today: Optional[date] = None) -> str:
    """Datum konání, při kterém lze dodržet lhůtu pozvánky, když se pozvánka rozešle dnes."""
    if not orig:
        return ""
    t = today or date.today()
    base = max(t, orig)
    inv_days = int(settings.get("invitation_days", 15) or 0)
    return (base + timedelta(days=max(inv_days, 1))).isoformat()


def _meeting_ref(r) -> dict:
    return {"id": r["id"], "title": r["title"], "meeting_date": r["meeting_date"], "status": r["status"]}


def substitute_info(conn, m: dict, settings: Dict[str, float], today: Optional[date] = None) -> dict:
    """Vazba původní ↔ náhradní shromáždění a kontrola lhůty pro konání náhradního."""
    sub = is_substitute(m)
    original = None
    if sub:
        r = conn.execute("SELECT id, title, meeting_date, status FROM meetings WHERE id = ?",
                         (m["substitute_for_id"],)).fetchone()
        original = _meeting_ref(r) if r else None
    substitutes = [_meeting_ref(r) for r in conn.execute(
        "SELECT id, title, meeting_date, status FROM meetings WHERE substitute_for_id = ? AND kind = 'assembly' "
        "ORDER BY meeting_date, id", (m["id"],)).fetchall()]
    days = int(settings["substitute_days"])
    check = (substitute_deadline_check(original["meeting_date"], m.get("meeting_date") or "", days,
                                       m.get("invitation_sent_date") or "")
             if original else {"required_days": days, "latest_date": "", "days_after": None, "status": "na", "message": ""})
    own_date = parse_date(m.get("meeting_date") or "")
    return {
        "is_substitute": sub,
        "substitute_for": original,
        "substitutes": substitutes,
        "substitute_deadline": check,
        # Nejzazší den pro svolání (rozeslání pozvánky) náhradního shromáždění podle stanov
        "substitute_latest_date": (own_date + timedelta(days=days)).isoformat() if own_date else "",
        # Navržené datum konání: pozvánka rozeslaná dnes + lhůta pozvánky
        "substitute_suggested_date": _suggest_substitute_date(own_date, settings, today),
    }


def copy_agenda(conn, source_id: int, target_id: int) -> int:
    """Zkopíruje program (body) bez hlasů, prezence a výsledků. Vrací počet zkopírovaných bodů."""
    rows = conn.execute("SELECT * FROM meeting_items WHERE meeting_id = ? ORDER BY order_no, id", (source_id,)).fetchall()
    for n, r in enumerate(rows, start=1):
        conn.execute("""
            INSERT INTO meeting_items (meeting_id, order_no, title, proposal, resolution_text, majority_type,
                                       result, resolution_type, resolution_year, result_override, override_note)
            VALUES (?, ?, ?, ?, '', ?, 'pending', ?, ?, 0, '')
        """, (target_id, n, r["title"], r["proposal"] or "", r["majority_type"], r["resolution_type"],
              r["resolution_year"]))
    return len(rows)


def build_meeting(conn, meeting_id: int, today: Optional[date] = None) -> Optional[dict]:
    today = today or date.today()
    row = conn.execute("SELECT * FROM meetings WHERE id = ?", (meeting_id,)).fetchone()
    if not row:
        return None
    m = dict(row)
    settings = get_settings(conn)
    apts = apartment_weights(conn, meeting_id)
    weights = {a["apartment_id"]: a["_w"] for a in apts}
    total_w = sum(weights.values(), Fraction(0))
    att = _attendance(conn, meeting_id)
    present_ids = {aid for aid, r in att.items() if r["present"]}
    present_w = sum((weights[a] for a in present_ids if a in weights), Fraction(0))
    per_rollam = m["kind"] == "per_rollam"
    mdate = parse_date(m["meeting_date"] or "")
    deadline_passed = bool(mdate and today > mdate)
    quorum_pct = quorum_percent_for(m, settings)
    response_deadline = mdate if per_rollam else None

    attendance = []
    for a in apts:
        r = att.get(a["apartment_id"]) or {}
        attendance.append({
            "apartment_id": a["apartment_id"],
            "unit_number": a["unit_number"],
            "designation": a["designation"],
            "owner_name": a["owner_name"],
            "owner_email": a["owner_email"],
            "area_sqm": a["area_sqm"],
            "weight": a["weight"],
            "share_percent": a["share_percent"],
            "present": bool(r.get("present")),
            "representation": r.get("representation") or "personal",
            "attendee_name": r.get("attendee_name") or "",
            "proxy_name": r.get("proxy_name") or "",
            "proxy_document": bool(r.get("proxy_document")),
            "note": r.get("note") or "",
        })

    votes = _votes_by_item(conn, meeting_id)
    items = []
    for r in conn.execute("SELECT * FROM meeting_items WHERE meeting_id = ? ORDER BY order_no, id", (meeting_id,)).fetchall():
        it = dict(r)
        it_votes = votes.get(it["id"], [])
        ev = evaluate_item(it, m["kind"], weights, present_ids, it_votes, deadline_passed,
                           quorum_percent=quorum_pct, response_deadline=response_deadline)
        it.update(ev)
        for v in it_votes:
            v["late"] = per_rollam and is_late_response(v, response_deadline)
        it["votes"] = it_votes
        it["result_override"] = bool(it.get("result_override"))
        it["resolution_type_label"] = RESOLUTION_TYPES.get(it["resolution_type"], it["resolution_type"])
        it["surplus_ref_text"] = (surplus_ref_text(m, it)
                                  if it["resolution_type"] == "surplus_carry_over" and it["result"] == "approved" else "")
        items.append(it)

    responded, late_only = set(), set()
    for vs in votes.values():
        for v in vs:
            (late_only if v.get("late") else responded).add(v["apartment_id"])
    late_only -= responded

    sub = substitute_info(conn, m, settings, today)
    quorate = True if per_rollam else is_quorate(present_w, total_w, quorum_pct)
    sub["can_call_substitute"] = bool(
        m["kind"] == "assembly" and not sub["is_substitute"] and m["status"] in ("held", "closed")
        and not quorate and not sub["substitutes"])

    m.update(sub)
    m.update({
        "kind_label": SUBSTITUTE_LABEL if sub["is_substitute"] else KIND_LABELS.get(m["kind"], "Shromáždění"),
        "apartments": attendance,
        "items": items,
        "total_votes": float(total_w),
        "present_votes": float(present_w),
        "present_percent": _pct(present_w, total_w),
        "present_count": len(present_ids & set(weights)),
        "apartments_count": len(apts),
        "quorate": quorate,
        "quorum_percent": quorum_pct,
        "quorum_rule": "" if per_rollam else quorum_rule(quorum_pct),
        "attendance_recorded": bool(att),
        "responded_count": len(responded & set(weights)),
        "late_responses_count": len(late_only & set(weights)),
        "deadline_passed": deadline_passed,
        "deadlines": deadlines(m, settings, today),
        "settings": settings,
    })
    return m


def refresh_results(conn, meeting_id: int, today: Optional[date] = None) -> None:
    """Uloží vypočtené výsledky do `meeting_items.result` (kromě ručně přepsaných).
    Sloupec `result` čte i kalendář povinností – musí být vždy aktuální."""
    detail = build_meeting(conn, meeting_id, today)
    if not detail:
        return
    for it in detail["items"]:
        if it["result_override"]:
            continue
        if it["result"] != it["computed_result"]:
            conn.execute("UPDATE meeting_items SET result = ? WHERE id = ?", (it["computed_result"], it["id"]))


def snapshot_weights(conn, meeting_id: int) -> None:
    """Při uzavření zafixuje váhy hlasů všech bytů (prezenční listina se doplní o nepřítomné)."""
    for a in apartment_weights(conn, meeting_id):
        conn.execute("""
            INSERT INTO meeting_attendance (meeting_id, apartment_id, present, vote_weight)
            VALUES (?, ?, 0, ?)
            ON CONFLICT(meeting_id, apartment_id) DO UPDATE SET vote_weight = COALESCE(vote_weight, excluded.vote_weight)
        """, (meeting_id, a["apartment_id"], a["weight"]))


VOTE_LABEL = {"for": "pro", "against": "proti", "abstain": "zdržel se"}
RESULT_LABEL = {"approved": "PŘIJATO", "rejected": "NEPŘIJATO", "pending": "nevyhodnoceno"}


def document_values(detail: dict) -> dict:
    """Obsah záznamu v house_documents (kategorie 'meetings') pro uzavřené shromáždění."""
    per_rollam = detail["kind"] == "per_rollam"
    if per_rollam:
        attendees = "; ".join(
            f"č. {a['unit_number']} {a['owner_name']} ({a['share_percent']} %)" for a in detail["apartments"]
        ) + f". Odpověděly {detail['responded_count']} z {detail['apartments_count']} jednotek."
    else:
        present = [a for a in detail["apartments"] if a["present"]]
        attendees = "; ".join(
            f"č. {a['unit_number']} {a['owner_name']}"
            + (f" (zmocněnec {a['proxy_name']})" if a["representation"] == "proxy" and a["proxy_name"] else "")
            + f" – {a['share_percent']} %"
            for a in present
        ) or "nikdo"
        attendees += (f". Přítomno {detail['present_percent']} % hlasů – "
                      + ("usnášeníschopné" if detail["quorate"] else "NEusnášeníschopné")
                      + (f" (náhradní shromáždění – potřeba alespoň {fmt_pct_cz(detail['quorum_percent'])} % všech hlasů)."
                         if detail.get("is_substitute") and detail.get("quorum_percent") is not None else "."))
    agenda = "\n".join(f"{it['order_no']}. {it['title']}" for it in detail["items"])
    res_lines = []
    for it in detail["items"]:
        line = f"{it['order_no']}. {it['title']}: {RESULT_LABEL.get(it['result'], it['result'])}"
        if it["votes_counted"]:
            line += (f" (pro {it['for_percent_of_present' if not per_rollam else 'for_percent_of_all']} %"
                     f", potřeba {it['majority_rule']})")
        if it["result"] == "approved":
            text = (it.get("resolution_text") or it.get("proposal") or "").strip()
            if text:
                line += f"\n   {text}"
        res_lines.append(line)
    title = detail.get("title") or ("Rozhodování per rollam" if per_rollam else
                                   "Ustavující shromáždění" if detail["kind"] == "founding" else
                                   "Náhradní shromáždění vlastníků" if detail.get("is_substitute") else "Shromáždění vlastníků")
    return {
        "title": f"{title} – {'zápis' if not per_rollam else 'výsledek hlasování'}",
        "doc_date": detail["meeting_date"],
        "meeting_location": "per rollam (písemně)" if per_rollam else (detail.get("location") or ""),
        "meeting_attendees": attendees,
        "meeting_agenda": agenda,
        "meeting_resolution": "\n".join(res_lines),
    }
