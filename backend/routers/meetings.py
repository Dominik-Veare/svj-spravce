"""Shromáždění vlastníků jednotek a rozhodování per rollam.

Logika (podíly, usnášeníschopnost, většiny, lhůty) je v services/meetings.py.
Sloupce `meetings` / `meeting_items` jsou závazný kontrakt – čte je i kalendář povinností.
"""
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from database import db_dep, dict_from_row
from models import (MeetingAttendanceInput, MeetingCloseInput, MeetingInput, MeetingItemInput,
                    MeetingOverrideInput, MeetingSubstituteInput, MeetingVotesInput)
from services import meetings as svc
from services.periods import parse_date

router = APIRouter(prefix="/api", tags=["Shromáždění"])


def _today(value: Optional[str]) -> date:
    if not value:
        return date.today()
    d = parse_date(value)
    if not d:
        raise HTTPException(status_code=400, detail="Neplatné datum (očekáváno RRRR-MM-DD)")
    return d


def _opt_date(value: Optional[str], label: str) -> str:
    v = (value or "").strip()
    if not v:
        return ""
    d = parse_date(v)
    if not d:
        raise HTTPException(status_code=400, detail=f"{label}: neplatné datum (očekáváno RRRR-MM-DD)")
    return d.isoformat()


def _meeting_or_404(conn, meeting_id: int):
    row = conn.execute("SELECT * FROM meetings WHERE id = ?", (meeting_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Shromáždění nenalezeno")
    return row


def _item_or_404(conn, item_id: int):
    row = conn.execute("SELECT * FROM meeting_items WHERE id = ?", (item_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Bod programu nenalezen")
    return row


def _ensure_open(meeting):
    if meeting["status"] == "closed":
        raise HTTPException(status_code=409, detail="Shromáždění je uzavřené – pro úpravy ho nejprve znovu otevřete")


def _detail(conn, meeting_id: int, today: Optional[date] = None):
    svc.refresh_results(conn, meeting_id, today)
    conn.commit()
    d = svc.build_meeting(conn, meeting_id, today)
    if not d:
        raise HTTPException(status_code=404, detail="Shromáždění nenalezeno")
    for a in d["apartments"]:
        a.pop("_w", None)
    return d


def _summary(d: dict) -> dict:
    items = d["items"]
    return {
        k: d.get(k) for k in (
            "id", "kind", "kind_label", "title", "meeting_date", "meeting_time", "location", "invitation_sent_date",
            "minutes_date", "chair_name", "recorder_name", "status", "house_document_id", "note", "created_at",
            "present_percent", "quorate", "attendance_recorded", "responded_count", "apartments_count", "deadlines",
            "substitute_for_id", "is_substitute", "substitute_for", "substitutes", "substitute_deadline",
            "can_call_substitute", "quorum_percent",
        )
    } | {
        "items_count": len(items),
        "approved_count": sum(1 for i in items if i["result"] == "approved"),
        "rejected_count": sum(1 for i in items if i["result"] == "rejected"),
        "pending_count": sum(1 for i in items if i["result"] == "pending"),
    }


# ------------------------------------------
# Seznam + nastavení
# ------------------------------------------
@router.get("/meetings")
def list_meetings(year: Optional[int] = None, today: Optional[str] = None, conn=Depends(db_dep)):
    """Seznam shromáždění (volitelně za rok) + upozornění, zda v aktuálním roce už nějaké proběhlo."""
    t = _today(today)
    sql, params = "SELECT id FROM meetings", ()
    if year:
        sql += " WHERE substr(meeting_date, 1, 4) = ?"
        params = (str(year),)
    sql += " ORDER BY meeting_date DESC, id DESC"
    ids = [r[0] for r in conn.execute(sql, params).fetchall()]
    items = [_summary(_detail(conn, mid, t)) for mid in ids]
    years = sorted({int(r[0]) for r in conn.execute(
        "SELECT DISTINCT substr(meeting_date, 1, 4) FROM meetings WHERE meeting_date GLOB '[0-9][0-9][0-9][0-9]*'"
    ).fetchall()} | {t.year}, reverse=True)
    held_current = conn.execute("""
        SELECT COUNT(*) FROM meetings
        WHERE kind IN ('assembly', 'founding') AND status IN ('held', 'closed') AND substr(meeting_date, 1, 4) = ?
    """, (str(t.year),)).fetchone()[0]
    planned_current = conn.execute("""
        SELECT COUNT(*) FROM meetings
        WHERE kind IN ('assembly', 'founding') AND status = 'planned' AND substr(meeting_date, 1, 4) = ?
    """, (str(t.year),)).fetchone()[0]
    svj = dict_from_row(conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone())
    return {
        "meetings": items,
        "years": years,
        "current_year": t.year,
        "held_in_current_year": held_current,
        "planned_in_current_year": planned_current,
        "settings": svc.get_settings(conn),
        "majority_types": svc.MAJORITY_TYPES,
        "resolution_types": svc.RESOLUTION_TYPES,
        "svj": svj,
    }


@router.get("/meetings/{meeting_id}")
def get_meeting(meeting_id: int, today: Optional[str] = None, conn=Depends(db_dep)):
    d = _detail(conn, meeting_id, _today(today))
    d["svj"] = dict_from_row(conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone())
    d["majority_types"] = svc.MAJORITY_TYPES
    d["resolution_types"] = svc.RESOLUTION_TYPES
    return d


def _meeting_values(data: MeetingInput, existing=None, per_rollam_days: Optional[int] = None) -> dict:
    cur = dict(existing) if existing else {}

    def pick(field, default=""):
        v = getattr(data, field)
        return cur.get(field, default) if v is None else v

    kind = (pick("kind", "assembly") or "assembly").strip()
    if kind not in svc.KINDS:
        raise HTTPException(status_code=400, detail="Druh musí být 'assembly', 'founding' nebo 'per_rollam'")
    status = (pick("status", "planned") or "planned").strip()
    if status not in svc.STATUSES:
        raise HTTPException(status_code=400, detail="Stav musí být 'planned', 'held' nebo 'closed'")
    meeting_date = _opt_date(pick("meeting_date"), "Datum")
    if not meeting_date and kind == "per_rollam" and existing is None and per_rollam_days is not None:
        # Per rollam: termín pro odpovědi = rozeslání výzvy (nebo dnešek) + lhůta pro vyjádření ze stanov
        sent = parse_date(_opt_date(pick("invitation_sent_date"), "Datum rozeslání výzvy")) or date.today()
        meeting_date = (sent + timedelta(days=per_rollam_days)).isoformat()
    if not meeting_date:
        raise HTTPException(status_code=400, detail="Zadejte datum shromáždění (u per rollam termín pro odpovědi)")
    title = (pick("title") or "").strip() or (
        "Rozhodování per rollam" if kind == "per_rollam" else
        "Ustavující shromáždění" if kind == "founding" else f"Shromáždění vlastníků {meeting_date[:4]}")
    return {
        "kind": kind,
        "title": title,
        "meeting_date": meeting_date,
        "meeting_time": (pick("meeting_time") or "").strip(),
        "location": (pick("location") or "").strip(),
        "invitation_sent_date": _opt_date(pick("invitation_sent_date"), "Datum rozeslání pozvánky"),
        "minutes_date": _opt_date(pick("minutes_date"), "Datum zápisu"),
        "chair_name": (pick("chair_name") or "").strip(),
        "recorder_name": (pick("recorder_name") or "").strip(),
        "status": status,
        "note": (pick("note") or "").strip(),
    }


@router.post("/meetings")
def create_meeting(data: MeetingInput, conn=Depends(db_dep)):
    v = _meeting_values(data, per_rollam_days=int(svc.get_settings(conn)["per_rollam_days"]))
    if not data.chair_name:
        svj = conn.execute("SELECT chairman_name FROM svj_info WHERE id = 1").fetchone()
        v["chair_name"] = (svj["chairman_name"] if svj else "") or ""
    cols = list(v)
    cur = conn.execute(
        f"INSERT INTO meetings ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})", [v[c] for c in cols])
    mid = cur.lastrowid
    if v["status"] == "closed":
        svc.snapshot_weights(conn, mid)
    conn.commit()
    return _detail(conn, mid)


@router.put("/meetings/{meeting_id}")
def update_meeting(meeting_id: int, data: MeetingInput, conn=Depends(db_dep)):
    existing = _meeting_or_404(conn, meeting_id)
    v = _meeting_values(data, existing)
    if existing["status"] == "closed" and v["status"] == "closed":
        # Uzavřené: povolit jen doplnění data zápisu a poznámky
        changed = {k for k in v if v[k] != (existing[k] or "")} - {"minutes_date", "note"}
        if changed:
            _ensure_open(existing)
    if v["kind"] != existing["kind"] and conn.execute(
            "SELECT COUNT(*) FROM meeting_votes v JOIN meeting_items i ON i.id = v.item_id WHERE i.meeting_id = ?",
            (meeting_id,)).fetchone()[0]:
        raise HTTPException(status_code=409, detail="Druh nelze změnit, když už jsou zaznamenané hlasy")
    if v["kind"] != "assembly" and existing["substitute_for_id"]:
        v["substitute_for_id"] = None  # náhradní může být jen zasedání (druh 'assembly')
    conn.execute(
        f"UPDATE meetings SET {', '.join(f'{c} = ?' for c in v)} WHERE id = ?", [*v.values(), meeting_id])
    if v["status"] == "closed" and existing["status"] != "closed":
        svc.snapshot_weights(conn, meeting_id)
    conn.commit()
    return _detail(conn, meeting_id)


@router.post("/meetings/{meeting_id}/substitute")
def create_substitute(meeting_id: int, data: Optional[MeetingSubstituteInput] = None, conn=Depends(db_dep)):
    """Svolá náhradní shromáždění za shromáždění, které proběhlo a nebylo usnášeníschopné.

    Program se zkopíruje (bez hlasů a prezence). Výchozí datum = nejzazší den podle stanov
    Lhůta podle stanov (svj_info.substitute_meeting_days) se vztahuje na svolání = rozeslání pozvánky;
    výchozí datum konání = dnes (nejdříve den původního) + lhůta pozvánky. Pozdní svolání se uloží,
    detail vrátí varování v `substitute_deadline`."""
    data = data or MeetingSubstituteInput()
    orig = svc.build_meeting(conn, meeting_id)
    if not orig:
        raise HTTPException(status_code=404, detail="Shromáždění nenalezeno")
    if orig["kind"] != "assembly" or orig["is_substitute"]:
        raise HTTPException(status_code=400, detail="Náhradní shromáždění lze svolat jen za řádné shromáždění (zasedání)")
    if orig["status"] not in ("held", "closed"):
        raise HTTPException(status_code=400, detail="Náhradní shromáždění lze svolat až za shromáždění, které proběhlo")
    if orig["quorate"]:
        raise HTTPException(status_code=400, detail="Shromáždění bylo usnášeníschopné – náhradní shromáždění není potřeba")
    if orig["substitutes"]:
        raise HTTPException(status_code=409, detail="Za toto shromáždění už bylo náhradní shromáždění svoláno")
    meeting_date = _opt_date(data.meeting_date, "Datum") or orig["substitute_suggested_date"]
    check = svc.substitute_deadline_check(orig["meeting_date"], meeting_date, int(orig["settings"]["substitute_days"]))
    if check["status"] == "invalid":
        raise HTTPException(status_code=400, detail=check["message"])
    v = {
        "kind": "assembly",
        "title": (data.title or "").strip() or f"Náhradní shromáždění vlastníků {meeting_date[:4]}",
        "meeting_date": meeting_date,
        "meeting_time": (orig["meeting_time"] or "") if data.meeting_time is None else data.meeting_time.strip(),
        "location": (orig["location"] or "") if data.location is None else data.location.strip(),
        "invitation_sent_date": "",
        "minutes_date": "",
        "chair_name": orig["chair_name"] or "",
        "recorder_name": "",
        "status": "planned",
        "note": f"Náhradní shromáždění za shromáždění ze dne {svc.fmt_date_cz(orig['meeting_date'])}, "
                f"které nebylo usnášeníschopné.",
        "substitute_for_id": meeting_id,
    }
    cols = list(v)
    cur = conn.execute(
        f"INSERT INTO meetings ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})", [v[c] for c in cols])
    svc.copy_agenda(conn, meeting_id, cur.lastrowid)
    conn.commit()
    return _detail(conn, cur.lastrowid)


@router.delete("/meetings/{meeting_id}")
def delete_meeting(meeting_id: int, conn=Depends(db_dep)):
    """Smaže shromáždění včetně programu, prezence a hlasů. Záznam v Dokumentech zůstává."""
    _meeting_or_404(conn, meeting_id)
    conn.execute("DELETE FROM meetings WHERE id = ?", (meeting_id,))
    conn.commit()
    return {"status": "ok"}


# ------------------------------------------
# Program (body)
# ------------------------------------------
def _item_values(data: MeetingItemInput, existing=None) -> dict:
    cur = dict(existing) if existing else {}

    def pick(field, default=""):
        v = getattr(data, field)
        return cur.get(field, default) if v is None else v

    title = (pick("title") or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="Zadejte název bodu programu")
    majority = (pick("majority_type", "simple_present") or "simple_present").strip()
    if majority not in svc.MAJORITY_TYPES:
        raise HTTPException(status_code=400, detail="Neznámý typ většiny")
    rtype = (pick("resolution_type", "general") or "general").strip()
    if rtype not in svc.RESOLUTION_TYPES:
        raise HTTPException(status_code=400, detail="Neznámý typ usnesení")
    ryear = data.resolution_year if data.resolution_year is not None else cur.get("resolution_year")
    if "resolution_year" in data.model_fields_set and data.resolution_year is None:
        ryear = None
    if ryear is not None and not 1990 <= int(ryear) <= 2200:
        raise HTTPException(status_code=400, detail="Neplatný rok usnesení")
    if rtype == "financial_statements" and ryear is None:
        raise HTTPException(status_code=400, detail="U schválení účetní závěrky zadejte rok, za který se schvaluje")
    return {
        "title": title,
        "proposal": (pick("proposal") or "").strip(),
        "resolution_text": (pick("resolution_text") or "").strip(),
        "majority_type": majority,
        "resolution_type": rtype,
        "resolution_year": int(ryear) if ryear is not None else None,
    }


@router.post("/meetings/{meeting_id}/items")
def create_item(meeting_id: int, data: MeetingItemInput, conn=Depends(db_dep)):
    m = _meeting_or_404(conn, meeting_id)
    _ensure_open(m)
    v = _item_values(data)
    order = data.order_no or (conn.execute(
        "SELECT COALESCE(MAX(order_no), 0) + 1 FROM meeting_items WHERE meeting_id = ?", (meeting_id,)).fetchone()[0])
    v.update({"meeting_id": meeting_id, "order_no": order, "result": "pending"})
    cols = list(v)
    conn.execute(f"INSERT INTO meeting_items ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                 [v[c] for c in cols])
    conn.commit()
    return _detail(conn, meeting_id)


@router.put("/meeting-items/{item_id}")
def update_item(item_id: int, data: MeetingItemInput, conn=Depends(db_dep)):
    it = _item_or_404(conn, item_id)
    _ensure_open(_meeting_or_404(conn, it["meeting_id"]))
    v = _item_values(data, it)
    if data.order_no:
        v["order_no"] = data.order_no
    conn.execute(f"UPDATE meeting_items SET {', '.join(f'{c} = ?' for c in v)} WHERE id = ?", [*v.values(), item_id])
    conn.commit()
    return _detail(conn, it["meeting_id"])


@router.post("/meeting-items/{item_id}/move")
def move_item(item_id: int, direction: int = 1, conn=Depends(db_dep)):
    """Posun bodu v programu (direction -1 = nahoru, 1 = dolů); čísla bodů se přečíslují 1..n."""
    it = _item_or_404(conn, item_id)
    _ensure_open(_meeting_or_404(conn, it["meeting_id"]))
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM meeting_items WHERE meeting_id = ? ORDER BY order_no, id", (it["meeting_id"],)).fetchall()]
    i = ids.index(item_id)
    j = i + (1 if direction > 0 else -1)
    if 0 <= j < len(ids):
        ids[i], ids[j] = ids[j], ids[i]
    for n, iid in enumerate(ids, start=1):
        conn.execute("UPDATE meeting_items SET order_no = ? WHERE id = ?", (n, iid))
    conn.commit()
    return _detail(conn, it["meeting_id"])


@router.delete("/meeting-items/{item_id}")
def delete_item(item_id: int, conn=Depends(db_dep)):
    it = _item_or_404(conn, item_id)
    _ensure_open(_meeting_or_404(conn, it["meeting_id"]))
    conn.execute("DELETE FROM meeting_items WHERE id = ?", (item_id,))
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM meeting_items WHERE meeting_id = ? ORDER BY order_no, id", (it["meeting_id"],)).fetchall()]
    for n, iid in enumerate(ids, start=1):
        conn.execute("UPDATE meeting_items SET order_no = ? WHERE id = ?", (n, iid))
    conn.commit()
    return _detail(conn, it["meeting_id"])


# ------------------------------------------
# Prezenční listina
# ------------------------------------------
@router.put("/meetings/{meeting_id}/attendance")
def save_attendance(meeting_id: int, data: MeetingAttendanceInput, conn=Depends(db_dep)):
    m = _meeting_or_404(conn, meeting_id)
    _ensure_open(m)
    valid = {r[0] for r in conn.execute("SELECT id FROM apartments").fetchall()}
    for e in data.entries:
        if e.apartment_id not in valid:
            raise HTTPException(status_code=400, detail=f"Byt {e.apartment_id} neexistuje")
        rep = (e.representation or "personal").strip()
        if rep not in ("personal", "proxy"):
            raise HTTPException(status_code=400, detail="Zastoupení musí být 'personal' nebo 'proxy'")
        if e.present and rep == "proxy" and not (e.proxy_name or "").strip():
            raise HTTPException(status_code=400, detail="U zastoupení zmocněncem vyplňte jméno zmocněnce")
        conn.execute("""
            INSERT INTO meeting_attendance (meeting_id, apartment_id, present, representation, attendee_name,
                                            proxy_name, proxy_document, note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(meeting_id, apartment_id) DO UPDATE SET
                present = excluded.present, representation = excluded.representation,
                attendee_name = excluded.attendee_name, proxy_name = excluded.proxy_name,
                proxy_document = excluded.proxy_document, note = excluded.note
        """, (meeting_id, e.apartment_id, 1 if e.present else 0, rep, (e.attendee_name or "").strip(),
              (e.proxy_name or "").strip() if rep == "proxy" else "", 1 if (rep == "proxy" and e.proxy_document) else 0,
              (e.note or "").strip()))
    if m["kind"] != "per_rollam":
        # Hlasy nepřítomných bytů nemají význam – smazat
        conn.execute("""
            DELETE FROM meeting_votes WHERE item_id IN (SELECT id FROM meeting_items WHERE meeting_id = ?)
              AND apartment_id NOT IN (SELECT apartment_id FROM meeting_attendance WHERE meeting_id = ? AND present = 1)
        """, (meeting_id, meeting_id))
    conn.commit()
    return _detail(conn, meeting_id)


# ------------------------------------------
# Hlasování / odpovědi per rollam
# ------------------------------------------
@router.put("/meeting-items/{item_id}/votes")
def save_votes(item_id: int, data: MeetingVotesInput, conn=Depends(db_dep)):
    it = _item_or_404(conn, item_id)
    m = _meeting_or_404(conn, it["meeting_id"])
    _ensure_open(m)
    valid = {r[0] for r in conn.execute("SELECT id FROM apartments").fetchall()}
    present = {r[0] for r in conn.execute(
        "SELECT apartment_id FROM meeting_attendance WHERE meeting_id = ? AND present = 1", (m["id"],)).fetchall()}
    for e in data.votes:
        if e.apartment_id not in valid:
            raise HTTPException(status_code=400, detail=f"Byt {e.apartment_id} neexistuje")
        if not e.vote:
            conn.execute("DELETE FROM meeting_votes WHERE item_id = ? AND apartment_id = ?", (item_id, e.apartment_id))
            continue
        if e.vote not in svc.VOTES:
            raise HTTPException(status_code=400, detail="Hlas musí být 'for', 'against' nebo 'abstain'")
        if m["kind"] != "per_rollam" and e.apartment_id not in present:
            raise HTTPException(status_code=400, detail="Hlasovat mohou jen byty zapsané v prezenční listině jako přítomné")
        resp = _opt_date(e.response_date, "Datum odpovědi")
        if m["kind"] == "per_rollam" and not resp:
            resp = date.today().isoformat()
        conn.execute("""
            INSERT INTO meeting_votes (item_id, apartment_id, vote, response_date, note) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(item_id, apartment_id) DO UPDATE SET
                vote = excluded.vote, response_date = excluded.response_date, note = excluded.note
        """, (item_id, e.apartment_id, e.vote, resp, (e.note or "").strip()))
    conn.commit()
    return _detail(conn, m["id"])


@router.put("/meeting-items/{item_id}/override")
def override_result(item_id: int, data: MeetingOverrideInput, conn=Depends(db_dep)):
    """Ruční přepsání výsledku (jen s poznámkou). result=None vrátí automatické vyhodnocení."""
    it = _item_or_404(conn, item_id)
    _ensure_open(_meeting_or_404(conn, it["meeting_id"]))
    if data.result is None:
        conn.execute("UPDATE meeting_items SET result_override = 0, override_note = '' WHERE id = ?", (item_id,))
    else:
        if data.result not in ("approved", "rejected"):
            raise HTTPException(status_code=400, detail="Výsledek musí být 'approved' nebo 'rejected'")
        if not (data.note or "").strip():
            raise HTTPException(status_code=400, detail="Ruční přepsání výsledku vyžaduje poznámku s odůvodněním")
        conn.execute("UPDATE meeting_items SET result = ?, result_override = 1, override_note = ? WHERE id = ?",
                     (data.result, data.note.strip(), item_id))
    conn.commit()
    return _detail(conn, it["meeting_id"])


# ------------------------------------------
# Uzavření / znovuotevření
# ------------------------------------------
@router.post("/meetings/{meeting_id}/close")
def close_meeting(meeting_id: int, data: MeetingCloseInput, conn=Depends(db_dep)):
    """Uzavře shromáždění: zafixuje váhy hlasů a výsledky, volitelně založí / aktualizuje záznam
    v Dokumentech (house_documents, kategorie 'meetings')."""
    m = _meeting_or_404(conn, meeting_id)
    minutes = _opt_date(data.minutes_date, "Datum zápisu") if data.minutes_date is not None else (m["minutes_date"] or "")
    svc.refresh_results(conn, meeting_id)
    conn.execute("UPDATE meetings SET status = 'closed', minutes_date = ? WHERE id = ?", (minutes, meeting_id))
    svc.snapshot_weights(conn, meeting_id)
    if data.create_document:
        d = svc.build_meeting(conn, meeting_id)
        vals = svc.document_values(d)
        doc_id = m["house_document_id"]
        if doc_id and conn.execute("SELECT id FROM house_documents WHERE id = ?", (doc_id,)).fetchone():
            conn.execute("""
                UPDATE house_documents SET title = ?, doc_date = ?, meeting_location = ?, meeting_attendees = ?,
                    meeting_agenda = ?, meeting_resolution = ? WHERE id = ?
            """, (vals["title"], vals["doc_date"], vals["meeting_location"], vals["meeting_attendees"],
                  vals["meeting_agenda"], vals["meeting_resolution"], doc_id))
        else:
            cur = conn.execute("""
                INSERT INTO house_documents (title, category, doc_date, doc_number, meeting_location,
                    meeting_attendees, meeting_agenda, meeting_resolution, valid_until, important)
                VALUES (?, 'meetings', ?, '', ?, ?, ?, ?, '', 0)
            """, (vals["title"], vals["doc_date"], vals["meeting_location"], vals["meeting_attendees"],
                  vals["meeting_agenda"], vals["meeting_resolution"]))
            conn.execute("UPDATE meetings SET house_document_id = ? WHERE id = ?", (cur.lastrowid, meeting_id))
    conn.commit()
    return _detail(conn, meeting_id)


@router.post("/meetings/{meeting_id}/reopen")
def reopen_meeting(meeting_id: int, conn=Depends(db_dep)):
    """Znovu otevře uzavřené shromáždění (stav 'held'). Zafixované váhy hlasů zůstávají."""
    m = _meeting_or_404(conn, meeting_id)
    if m["status"] == "closed":
        conn.execute("UPDATE meetings SET status = 'held' WHERE id = ?", (meeting_id,))
        conn.commit()
    return _detail(conn, meeting_id)
