"""Export/import zálohy a vymazání účetních dat."""
import base64
import os
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

from clean_data import reset_accounting_data
import database
from database import backup_db_now, db_dep, dict_from_row
from models import BackupImportInput, BackupSecondDirInput
from routers import attachments as attachments_router
from services.backup import backup_status, check_second_dir, run_backup, sync_attachments

router = APIRouter(prefix="/api", tags=["Záloha"])

# Pořadí je důležité kvůli cizím klíčům (rodiče dříve než děti)
BACKUP_TABLES = ["apartments", "apartment_residents", "prescriptions", "payments", "payment_ignored_months",
                 "expenses", "inspection_types", "inspections", "house_documents",
                 "accounting_manual_entries", "attachments", "bank_match_rules"]
# Evidence doručení vyúčtování (závisí jen na apartments; starší zálohy ji nemají → ponechá se stávající)
BACKUP_TABLES += ["settlement_deliveries"]
# Evidence upomínek dlužníkům (závisí jen na apartments; starší zálohy ji nemají → ponechá se stávající)
BACKUP_TABLES += ["debt_reminders"]
# Kalendář povinností – ruční stavy a vlastní termíny (bez cizích klíčů; starší zálohy je nemají → ponechají se stávající)
BACKUP_TABLES += ["obligation_status", "obligation_custom"]
# Shromáždění: meetings (→ house_documents), body, prezence (→ apartments), hlasy (→ body, apartments).
# Starší zálohy je nemají → ponechají se stávající data (osiřelé vazby se po obnově dočistí).
BACKUP_TABLES += ["meetings", "meeting_items", "meeting_attendance", "meeting_votes"]


# ==========================================
# EXPORT / IMPORT ZÁLOHY
# ==========================================
@router.get("/backup/export")
def export_backup(conn=Depends(db_dep)):
    data = {
        "export_date": datetime.now().isoformat(),
        "backup_version": 2,
        "svj_info": dict_from_row(conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone()),
    }
    for table in BACKUP_TABLES:
        data[table] = [dict_from_row(r) for r in conn.execute(f"SELECT * FROM {table}").fetchall()]
    # Přílohy včetně obsahu souborů (base64), aby záloha byla kompletní
    for att in data["attachments"]:
        att["data_base64"] = attachments_router.read_attachment_base64(att)
    return data


# ==========================================
# AUTOMATICKÁ ZÁLOHA (databáze + přílohy, druhé místo)
# ==========================================
@router.get("/backup/status")
def get_backup_status():
    return backup_status()


@router.post("/backup/run")
def run_backup_now():
    return run_backup()


@router.put("/backup/second-dir")
def set_second_dir(payload: BackupSecondDirInput, conn=Depends(db_dep)):
    """Nastaví složku pro druhou kopii záloh ('' = vypnout) a rovnou do ní zálohu provede."""
    path = (payload.path or "").strip()
    if path:
        try:
            path = check_second_dir(path)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    conn.execute("UPDATE svj_info SET backup_second_dir = ? WHERE id = 1", (path,))
    conn.commit()
    return run_backup() if path else backup_status()


def _table_columns(cursor, table: str) -> list:
    return [r[1] for r in cursor.execute(f"PRAGMA table_info({table})").fetchall()]


def _restore_rows(cursor, table: str, rows: list):
    """Vloží řádky ze zálohy – použije jen sloupce, které v tabulce existují (kompatibilita starších záloh)."""
    cols = _table_columns(cursor, table)
    for row in rows:
        use = [c for c in cols if c in row]
        if not use:
            continue
        cursor.execute(
            f"INSERT INTO {table} ({', '.join(use)}) VALUES ({', '.join('?' for _ in use)})",
            [row[c] for c in use]
        )


@router.post("/backup/import")
def import_backup(payload: BackupImportInput, conn=Depends(db_dep)):
    # Pojistka: stav před obnovou uložit do složky zalohy (obnova přepíše všechna data)
    backup_db_now("pred-obnovou")
    sync_attachments(database.BACKUP_DIR)  # obnova smaže stávající soubory příloh
    # Jen pole, která záloha skutečně obsahuje (chybějící tabulka = ponechat stávající data)
    data = payload.model_dump(exclude_unset=True)
    # Během obnovy vypnout cizí klíče, aby mazání výdajů nevynulovalo vazby revizí (ON DELETE SET NULL)
    conn.execute("PRAGMA foreign_keys = OFF")
    cursor = conn.cursor()
    new_files = []
    old_attachments = []
    try:
        # SVJ info – všechny sloupce, které záloha obsahuje (dříve se obnovovalo jen 11 polí)
        if data.get("svj_info"):
            s = data["svj_info"]
            # backup_second_dir patří k tomuto počítači, ne k datům → ze zálohy se nepřebírá
            cols = [c for c in _table_columns(cursor, "svj_info") if c not in ("id", "backup_second_dir") and c in s]
            if cols:
                cursor.execute(
                    f"UPDATE svj_info SET {', '.join(f'{c} = ?' for c in cols)} WHERE id = 1",
                    [s[c] for c in cols]
                )

        for table in BACKUP_TABLES:
            rows = data.get(table)
            if not isinstance(rows, list):
                continue  # starší záloha tabulku neobsahuje → ponechat stávající data
            if table == "attachments":
                old_attachments = [dict_from_row(r) for r in cursor.execute("SELECT * FROM attachments").fetchall()]
                cursor.execute("DELETE FROM attachments")
                for att in rows:
                    raw = base64.b64decode(att["data_base64"]) if att.get("data_base64") else None
                    if raw is None:
                        continue
                    saved = attachments_router.save_attachment_bytes(
                        conn, att["entity_type"], att["entity_id"], att["filename"],
                        att.get("mime_type"), raw
                    )
                    new_files.append(saved)
            else:
                cursor.execute(f"DELETE FROM {table}")
                _restore_rows(cursor, table, rows)

        # Vazby revizí na neexistující výdaje vynulovat
        cursor.execute("UPDATE inspections SET expense_id = NULL WHERE expense_id IS NOT NULL AND expense_id NOT IN (SELECT id FROM expenses)")
        # Doručení vyúčtování k bytům, které po obnově neexistují, smazat
        cursor.execute("DELETE FROM settlement_deliveries WHERE apartment_id NOT IN (SELECT id FROM apartments)")
        # Upomínky k bytům, které po obnově neexistují, smazat
        cursor.execute("DELETE FROM debt_reminders WHERE apartment_id NOT IN (SELECT id FROM apartments)")
        # Shromáždění: osiřelé vazby po obnově (cizí klíče jsou během obnovy vypnuté)
        cursor.execute("UPDATE meetings SET house_document_id = NULL WHERE house_document_id IS NOT NULL AND house_document_id NOT IN (SELECT id FROM house_documents)")
        if "substitute_for_id" in _table_columns(cursor, "meetings"):
            cursor.execute("UPDATE meetings SET substitute_for_id = NULL WHERE substitute_for_id IS NOT NULL AND substitute_for_id NOT IN (SELECT id FROM meetings)")
        cursor.execute("DELETE FROM meeting_items WHERE meeting_id NOT IN (SELECT id FROM meetings)")
        cursor.execute("DELETE FROM meeting_attendance WHERE meeting_id NOT IN (SELECT id FROM meetings) OR apartment_id NOT IN (SELECT id FROM apartments)")
        cursor.execute("DELETE FROM meeting_votes WHERE item_id NOT IN (SELECT id FROM meeting_items) OR apartment_id NOT IN (SELECT id FROM apartments)")

        conn.commit()
        # Staré soubory příloh smazat až po úspěšném commitu
        for att in old_attachments:
            attachments_router._remove_file(att)
        conn.execute("PRAGMA foreign_keys = ON")
        return {"status": "ok", "message": "Záloha byla úspěšně obnovena"}
    except Exception as e:
        conn.rollback()
        for att in new_files:
            attachments_router._remove_file(att)
        if isinstance(e, HTTPException):
            raise
        raise HTTPException(status_code=400, detail=f"Chyba při importu: {str(e)}")


# ==========================================
# VYMAZÁNÍ ÚČETNÍCH DAT
# ==========================================
@router.post("/accounting/reset")
def reset_accounting_endpoint(conn=Depends(db_dep)):
    """
    Vymaže všechna účetní a finanční data (platby, výdaje, ruční účetní doklady a počáteční zůstatky),
    ale PONECHÁ veškeré údaje o právnické osobě (SVJ) a bytech. Předtím vždy vytvoří zálohu databáze.
    """
    backup_path = backup_db_now("pred-vymazanim")
    res = reset_accounting_data(conn)
    return {
        "status": "ok",
        "details": res,
        "backup_file": os.path.basename(backup_path) if backup_path else None,
        "message": "Všechna účetní data (platby, náklady, ruční doklady a počáteční stavy) byla vymazána. "
                   "Údaje o SVJ a bytech zůstaly zachovány. Záloha před vymazáním je ve složce zalohy."
    }
