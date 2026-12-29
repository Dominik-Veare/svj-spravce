"""Byty, vlastníci, osoby v bytech a platební účty bytů."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException

from database import db_dep, dict_from_row
from models import ApartmentModel, ResidentInput, ApartmentAccountsUpdate
from services.periods import parse_date
from services.shares import parse_share, share_weights

router = APIRouter(prefix="/api", tags=["Byty"])


# ==========================================
# BYTY
# ==========================================
@router.get("/apartments")
def get_apartments(conn=Depends(db_dep)):
    apartments = conn.execute("SELECT * FROM apartments ORDER BY unit_number ASC").fetchall()
    residents_rows = conn.execute("""
        SELECT r.*, a.unit_number, a.designation
        FROM apartment_residents r
        JOIN apartments a ON a.id = r.apartment_id
        ORDER BY a.unit_number ASC, r.id ASC
    """).fetchall()
    all_residents = [dict_from_row(r) for r in residents_rows]
    res_by_apt = {}
    for r in all_residents:
        res_by_apt.setdefault(r["apartment_id"], []).append(r)

    # Spočítat celkovou podlahovou plochu pro výpočet podílů
    total_area = sum(a["area_sqm"] for a in apartments) or 1.0
    weights, shares_source = share_weights(apartments)
    total_weight = sum(weights.values())
    total_persons = sum(a["persons_count"] for a in apartments) or 1

    result = []
    for a in apartments:
        d = dict_from_row(a)
        d["share_percent"] = round(float(weights[d["id"]] / total_weight) * 100, 2) if total_weight else 0.0
        d["share_ratio"] = (d["ownership_share"] if shares_source == "declared"
                            else f"{round(d['area_sqm'], 1)} / {round(total_area, 1)} m²")
        d["residents"] = res_by_apt.get(d["id"], [])
        result.append(d)

    return {
        "apartments": result,
        "all_residents": all_residents,
        "total_area_sqm": round(total_area, 2),
        "total_persons": total_persons,
        # 'declared' = podíly z prohlášení (součet má být 100 %), 'area' = podle podlahové plochy
        "shares_source": shares_source,
        "shares_total_percent": round(float(total_weight) * 100, 4) if shares_source == "declared" else None,
        "shares_filled": sum(1 for a in apartments if (a["ownership_share"] or "").strip()),
        "count": len(result)
    }


def _check_apartment(conn, apt: ApartmentModel, apt_id=None):
    try:
        parse_share(apt.ownership_share)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if conn.execute("SELECT 1 FROM apartments WHERE unit_number = ? AND id IS NOT ?", (apt.unit_number, apt_id)).fetchone():
        raise HTTPException(status_code=400, detail=f"Jednotka č. {apt.unit_number} už existuje.")


@router.post("/apartments")
def create_apartment(apt: ApartmentModel, conn=Depends(db_dep)):
    _check_apartment(conn, apt)
    try:
        cursor = conn.cursor()
        cursor.execute("""
        INSERT INTO apartments (unit_number, designation, floor, area_sqm, persons_count, owner_name, owner_email, owner_phone, owner_bank_account, variable_symbol, note, cadastre_unit_number, cadastre_lv, ownership_share)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            apt.unit_number, apt.designation, apt.floor, apt.area_sqm, apt.persons_count,
            apt.owner_name, apt.owner_email, apt.owner_phone, apt.owner_bank_account,
            apt.variable_symbol, apt.note, apt.cadastre_unit_number or "", apt.cadastre_lv or "",
            (apt.ownership_share or "").strip()
        ))
        new_id = cursor.lastrowid
        conn.commit()
        created = conn.execute("SELECT * FROM apartments WHERE id = ?", (new_id,)).fetchone()
        return dict_from_row(created)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.put("/apartments/{apt_id}")
def update_apartment(apt_id: int, apt: ApartmentModel, conn=Depends(db_dep)):
    _check_apartment(conn, apt, apt_id)
    cursor = conn.cursor()
    cursor.execute("""
    UPDATE apartments SET
        unit_number = ?, designation = ?, floor = ?, area_sqm = ?, persons_count = ?,
        owner_name = ?, owner_email = ?, owner_phone = ?, owner_bank_account = ?,
        variable_symbol = ?, note = ?, cadastre_unit_number = ?, cadastre_lv = ?,
        ownership_share = COALESCE(?, ownership_share)
    WHERE id = ?
    """, (
        apt.unit_number, apt.designation, apt.floor, apt.area_sqm, apt.persons_count,
        apt.owner_name, apt.owner_email, apt.owner_phone, apt.owner_bank_account,
        apt.variable_symbol, apt.note, apt.cadastre_unit_number or "", apt.cadastre_lv or "",
        None if apt.ownership_share is None else apt.ownership_share.strip(), apt_id
    ))
    conn.commit()
    updated = conn.execute("SELECT * FROM apartments WHERE id = ?", (apt_id,)).fetchone()
    if not updated:
        raise HTTPException(status_code=404, detail="Byt nenalezen")
    return dict_from_row(updated)


@router.delete("/apartments/{apt_id}")
def delete_apartment(apt_id: int, conn=Depends(db_dep)):
    conn.execute("DELETE FROM apartments WHERE id = ?", (apt_id,))
    conn.commit()
    return {"status": "ok"}


@router.post("/apartments/update-accounts")
def update_apartment_accounts(data: ApartmentAccountsUpdate, conn=Depends(db_dep)):
    """
    Hromadné nastavení bankovních účtů a VS, ze kterých se platí příspěvky jednotlivých bytů.
    Umožňuje i nastavení stejného účtu pro více jednotek (např. jeden vlastník více bytů).
    """
    cursor = conn.cursor()
    for apt_id_str, vals in data.accounts.items():
        try:
            apt_id = int(apt_id_str)
            acc = str(vals.owner_bank_account or "").strip()
            vs = str(vals.variable_symbol or "").strip()
            cursor.execute("""
            UPDATE apartments SET
                owner_bank_account = ?,
                variable_symbol = ?
            WHERE id = ?
            """, (acc, vs, apt_id))
        except Exception:
            continue
    conn.commit()
    return {"status": "ok", "message": "Platební účty vlastníků byly úspěšně uloženy"}


# ==========================================
# OSOBY V BYTECH
# ==========================================
def _sync_apartment_persons_count(conn, apartment_id: int):
    """Aktualizuje počet nahlášených osob v bytě podle evidovaných osob se započtením pro služby."""
    # Počítají se osoby pro služby, které v bytě bydlí ke dnešnímu dni (valid_from / valid_to)
    today = date.today().isoformat()
    cnt_row = conn.execute(
        """SELECT COUNT(*) AS cnt FROM apartment_residents
           WHERE apartment_id = ? AND counts_for_services = 1
             AND (COALESCE(valid_from, '') = '' OR valid_from <= ?)
             AND (COALESCE(valid_to, '') = '' OR valid_to >= ?)""",
        (apartment_id, today, today)
    ).fetchone()
    total_row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM apartment_residents WHERE apartment_id = ?",
        (apartment_id,)
    ).fetchone()
    if total_row and total_row["cnt"] > 0:
        new_cnt = max(1, int(cnt_row["cnt"] or 0))
        conn.execute("UPDATE apartments SET persons_count = ? WHERE id = ?", (new_cnt, apartment_id))


def _resident_values(data: ResidentInput):
    """Normalizované hodnoty osoby (stejná pravidla jako dříve u dict vstupu)."""
    return {
        "full_name": (data.full_name or "").strip(),
        "role": (data.role or "family").strip(),
        "phone": (data.phone or "").strip(),
        "email": (data.email or "").strip(),
        "birth_year": data.birth_year if data.birth_year else None,
        "counts": 1 if data.counts_for_services else 0,
        "note": (data.note or "").strip(),
        "sync_cnt": bool(data.sync_persons_count),
        "valid_from": _validated_date(data.valid_from, "valid_from"),
        "valid_to": _validated_date(data.valid_to, "valid_to"),
    }


def _validated_date(value, field: str):
    """None = nezasláno (ponechat), "" = neomezeno, jinak RRRR-MM-DD."""
    if value is None:
        return None
    value = str(value).strip()
    if value and not parse_date(value):
        raise HTTPException(status_code=400, detail=f"Neplatné datum {field} (očekáváno RRRR-MM-DD)")
    return value[:10]


def _check_period(valid_from, valid_to):
    if valid_from and valid_to and valid_to < valid_from:
        raise HTTPException(status_code=400, detail="Datum odstěhování nesmí být před datem nastěhování")


@router.get("/residents")
def get_residents(conn=Depends(db_dep)):
    rows = conn.execute("""
        SELECT r.*, a.unit_number, a.designation
        FROM apartment_residents r
        JOIN apartments a ON a.id = r.apartment_id
        ORDER BY a.unit_number ASC, r.id ASC
    """).fetchall()
    return [dict_from_row(r) for r in rows]


@router.post("/residents")
def create_resident(data: ResidentInput, conn=Depends(db_dep)):
    apt_id = int(data.apartment_id or 0)
    v = _resident_values(data)
    if not apt_id or not v["full_name"]:
        raise HTTPException(status_code=400, detail="Vyplňte byt a jméno osoby")

    vf, vt = v["valid_from"] or "", v["valid_to"] or ""
    _check_period(vf, vt)
    cur = conn.execute("""
        INSERT INTO apartment_residents (apartment_id, full_name, role, phone, email, birth_year, counts_for_services, note, valid_from, valid_to)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (apt_id, v["full_name"], v["role"], v["phone"], v["email"], v["birth_year"], v["counts"], v["note"], vf, vt))
    new_id = cur.lastrowid
    if v["sync_cnt"]:
        _sync_apartment_persons_count(conn, apt_id)
    conn.commit()
    row = conn.execute("SELECT * FROM apartment_residents WHERE id = ?", (new_id,)).fetchone()
    return dict_from_row(row)


@router.put("/residents/{resident_id}")
def update_resident(resident_id: int, data: ResidentInput, conn=Depends(db_dep)):
    existing = conn.execute("SELECT * FROM apartment_residents WHERE id = ?", (resident_id,)).fetchone()
    if not existing:
        raise HTTPException(status_code=404, detail="Osoba nebyla nalezena")
    old_apt_id = int(existing["apartment_id"])
    apt_id = int(data.apartment_id or old_apt_id)
    v = _resident_values(data)
    if not v["full_name"]:
        raise HTTPException(status_code=400, detail="Jméno osoby nesmí být prázdné")

    vf = (existing["valid_from"] or "") if v["valid_from"] is None else v["valid_from"]
    vt = (existing["valid_to"] or "") if v["valid_to"] is None else v["valid_to"]
    _check_period(vf, vt)
    conn.execute("""
        UPDATE apartment_residents
        SET apartment_id = ?, full_name = ?, role = ?, phone = ?, email = ?,
            birth_year = ?, counts_for_services = ?, note = ?, valid_from = ?, valid_to = ?
        WHERE id = ?
    """, (apt_id, v["full_name"], v["role"], v["phone"], v["email"], v["birth_year"], v["counts"], v["note"], vf, vt, resident_id))

    if v["sync_cnt"]:
        _sync_apartment_persons_count(conn, apt_id)
        if old_apt_id != apt_id:
            _sync_apartment_persons_count(conn, old_apt_id)
    conn.commit()
    row = conn.execute("SELECT * FROM apartment_residents WHERE id = ?", (resident_id,)).fetchone()
    return dict_from_row(row)


@router.delete("/residents/{resident_id}")
def delete_resident(resident_id: int, sync_persons_count: bool = True, conn=Depends(db_dep)):
    existing = conn.execute("SELECT * FROM apartment_residents WHERE id = ?", (resident_id,)).fetchone()
    if not existing:
        raise HTTPException(status_code=404, detail="Osoba nebyla nalezena")
    apt_id = int(existing["apartment_id"])
    conn.execute("DELETE FROM apartment_residents WHERE id = ?", (resident_id,))
    if sync_persons_count:
        _sync_apartment_persons_count(conn, apt_id)
    conn.commit()
    return {"status": "ok"}
