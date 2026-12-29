"""Údaje o SVJ a načtení z registru ARES."""
import json
import re
import urllib.error
import urllib.request

from fastapi import APIRouter, Depends, HTTPException

from database import db_dep, dict_from_row
from models import SVJInfo
from services.periods import parse_date

router = APIRouter(prefix="/api", tags=["SVJ"])


@router.get("/svj")
def get_svj(conn=Depends(db_dep)):
    row = conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="SVJ info nenalezeno")
    return dict_from_row(row)


@router.put("/svj")
def update_svj(info: SVJInfo, conn=Depends(db_dep)):
    current = conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()
    if not current:
        raise HTTPException(status_code=404, detail="SVJ info nenalezeno")

    # Datum / měsíc zahájení: None = ponechat, "" = odvodit z dat (services/periods.py)
    start_date = current["operations_start_date"] if info.operations_start_date is None else info.operations_start_date.strip()
    if start_date and not parse_date(start_date):
        raise HTTPException(status_code=400, detail="Neplatné datum zahájení (očekáváno RRRR-MM-DD)")
    if info.operations_start_month is not None:
        start_month = info.operations_start_month
        if not 1 <= start_month <= 12:
            raise HTTPException(status_code=400, detail="Měsíc zahájení musí být 1–12")
    elif info.operations_start_date is not None:
        start_month = parse_date(start_date).month if start_date else None
    else:
        start_month = current["operations_start_month"]

    surplus = current["surplus_handling"] if info.surplus_handling is None else info.surplus_handling.strip()
    if surplus not in ("refund", "carry_over"):
        raise HTTPException(status_code=400, detail="surplus_handling musí být 'refund' nebo 'carry_over'")
    surplus_ref = current["surplus_resolution_ref"] if info.surplus_resolution_ref is None else info.surplus_resolution_ref.strip()

    # Den splatnosti předpisu: None = ponechat uloženou hodnotu (výchozí 20.)
    if info.payment_due_day is None:
        due_day = current["payment_due_day"] if "payment_due_day" in current.keys() else 20
    else:
        due_day = info.payment_due_day
        if not 1 <= due_day <= 31:
            raise HTTPException(status_code=400, detail="Den splatnosti předpisu musí být 1–31")

    conn.execute("""
    UPDATE svj_info SET
        name = ?, ico = ?, address = ?, bank_account = ?, bank_name = ?,
        chairman_name = ?, chairman_phone = ?, chairman_email = ?,
        initial_repair_fund = ?, initial_bank_balance = ?, settlement_deadline = ?,
        cadastre_territory = ?, cadastre_parcel_number = ?, cadastre_lv = ?,
        operations_start_date = ?, operations_start_month = ?,
        supplier_electricity_account = ?, supplier_electricity_name = ?,
        supplier_water_account = ?, supplier_water_name = ?,
        bank_monthly_fee = ?, surplus_handling = ?, surplus_resolution_ref = ?,
        payment_due_day = ?
    WHERE id = 1
    """, (
        info.name, info.ico, info.address, info.bank_account, info.bank_name,
        info.chairman_name, info.chairman_phone, info.chairman_email,
        info.initial_repair_fund, info.initial_bank_balance, info.settlement_deadline,
        info.cadastre_territory or "", info.cadastre_parcel_number or "", info.cadastre_lv or "",
        start_date or "", start_month,
        *(current[f] if getattr(info, f) is None else getattr(info, f).strip()
          for f in ("supplier_electricity_account", "supplier_electricity_name",
                    "supplier_water_account", "supplier_water_name")),
        current["bank_monthly_fee"] if info.bank_monthly_fee is None else info.bank_monthly_fee, surplus, surplus_ref or "",
        due_day or 20
    ))
    # Lhůty shromáždění (pozvánka / zápis): None = ponechat uloženou hodnotu
    for field, label in (("meeting_invitation_days", "Lhůta pozvánky"), ("meeting_minutes_days", "Lhůta zápisu")):
        value = getattr(info, field, None)
        if value is None or field not in current.keys():
            continue
        if not 0 <= value <= 365:
            raise HTTPException(status_code=400, detail=f"{label} musí být 0–365 dní")
        conn.execute(f"UPDATE svj_info SET {field} = ? WHERE id = 1", (value,))
    if info.statutory_body is not None:
        if info.statutory_body not in ("chairman", "committee"):
            raise HTTPException(status_code=400, detail="Statutární orgán musí být předseda společenství, nebo výbor")
        conn.execute("UPDATE svj_info SET statutory_body = ? WHERE id = 1", (info.statutory_body,))
    if info.chairman_bank_account is not None:
        conn.execute("UPDATE svj_info SET chairman_bank_account = ? WHERE id = 1", (info.chairman_bank_account.strip(),))
    # Stanovy – funkční období a limit výdajů předsedy : None = ponechat uloženou hodnotu
    keys = current.keys()
    if info.chairman_term_start is not None and "chairman_term_start" in keys:
        term_start = info.chairman_term_start.strip()
        if term_start and not parse_date(term_start):
            raise HTTPException(status_code=400, detail="Neplatný začátek funkčního období předsedy (očekáváno RRRR-MM-DD)")
        conn.execute("UPDATE svj_info SET chairman_term_start = ? WHERE id = 1",
                     (parse_date(term_start).isoformat() if term_start else "",))
    if info.chairman_term_years is not None and "chairman_term_years" in keys:
        if not 1 <= info.chairman_term_years <= 20:
            raise HTTPException(status_code=400, detail="Délka funkčního období předsedy musí být 1–20 let")
        conn.execute("UPDATE svj_info SET chairman_term_years = ? WHERE id = 1", (info.chairman_term_years,))
    if info.chairman_spending_limit is not None and "chairman_spending_limit" in keys:
        if not 0 <= info.chairman_spending_limit <= 100_000_000:
            raise HTTPException(status_code=400, detail="Limit výdajů předsedy musí být 0 Kč nebo více")
        conn.execute("UPDATE svj_info SET chairman_spending_limit = ? WHERE id = 1",
                     (round(float(info.chairman_spending_limit), 2),))
    # Stanovy – shromáždění (náhradní shromáždění, per rollam): None = ponechat uloženou hodnotu
    for field, label in (("substitute_meeting_days", "Lhůta pro konání náhradního shromáždění"),
                         ("per_rollam_response_days", "Lhůta pro vyjádření per rollam")):
        value = getattr(info, field, None)
        if value is None or field not in current.keys():
            continue
        if not 0 <= value <= 365:
            raise HTTPException(status_code=400, detail=f"{label} musí být 0–365 dní")
        conn.execute(f"UPDATE svj_info SET {field} = ? WHERE id = 1", (value,))
    if info.substitute_quorum_percent is not None and "substitute_quorum_percent" in current.keys():
        if not 0 < info.substitute_quorum_percent <= 100:
            raise HTTPException(status_code=400, detail="Usnášeníschopnost náhradního shromáždění musí být 0–100 % všech hlasů")
        conn.execute("UPDATE svj_info SET substitute_quorum_percent = ? WHERE id = 1",
                     (round(float(info.substitute_quorum_percent), 4),))
    conn.commit()
    row = conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()
    return dict_from_row(row)


# ==========================================
# ARES – REGISTR EKONOMICKÝCH SUBJEKTŮ
# ==========================================
@router.get("/ares/{ico}")
def fetch_ares(ico: str):
    """
    Načte oficiální údaje o SVJ z registru ARES (MFČR) podle IČO.
    """
    clean_ico = re.sub(r"[^\d]", "", ico).strip()
    if not clean_ico:
        raise HTTPException(status_code=400, detail="Zadejte platné IČO (číslice)")

    # Doplnit na 8 číslic, pokud má méně
    padded_ico = clean_ico.zfill(8)

    url = f"https://ares.gov.cz/ekonomicke-subjekty-v-be/rest/ekonomicke-subjekty/{padded_ico}"
    headers = {
        "Accept": "application/json",
        "User-Agent": "SVJ-Spravce/1.0 (predseda-svj)"
    }

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        name = data.get("obchodniJmeno", "")
        sidlo = data.get("sidlo", {})
        text_address = sidlo.get("textovaAdresa", "")

        # Pokud textovaAdresa chybí, sestavíme z částí
        if not text_address:
            street = sidlo.get("nazevUlice") or sidlo.get("nazevCastiObce", "")
            num = sidlo.get("cisloDomovni", "")
            orient = sidlo.get("cisloOrientacni")
            num_str = f"{num}/{orient}" if orient else str(num)
            city = sidlo.get("nazevObce", "")
            psc = str(sidlo.get("psc", ""))
            text_address = f"{street} {num_str}, {psc} {city}".strip()

        legal_code = data.get("pravniForma", "")
        legal_desc = "Společenství vlastníků jednotek (SVJ)" if legal_code == "145" else f"Forma: {legal_code}"

        return {
            "status": "ok",
            "ico": padded_ico,
            "name": name,
            "address": text_address,
            "legal_form": legal_desc,
            "created_at": data.get("datumVzniku", "")
        }
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise HTTPException(status_code=404, detail=f"IČO {padded_ico} nebylo v registru ARES nalezeno. Zkontrolujte prosím správnost zadaného čísla.")
        raise HTTPException(status_code=e.code, detail=f"Chyba serveru ARES ({e.code})")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Nepodařilo se připojit k registru ARES: {str(e)}")
