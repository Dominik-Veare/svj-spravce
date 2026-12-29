"""Úplná záloha: databáze i soubory příloh, volitelně také na druhé místo (jiný disk, cloudová složka).

  zalohy/svj_data-*.db   kopie databáze při každém spuštění (database.backup_db_now),
  zalohy/archiv/         kopie příloh; přibývají jen nové soubory a nic se odsud nemaže, takže
                         ke starší záloze databáze jsou k dispozici i později smazané přílohy,
  <druhé místo>/SVJ-Spravce-zaloha/   totéž (nejnovější databáze + archiv).

Výsledek poslední zálohy je v zalohy/stav-zalohy.json (zobrazuje se v Nastavení).
"""
import json
import logging
import os
import shutil
import threading
from datetime import datetime
from typing import Optional

import database

log = logging.getLogger("svj.backup")

SECOND_SUBDIR = "SVJ-Spravce-zaloha"
STATUS_FILE = "stav-zalohy.json"
_lock = threading.Lock()


def _copy_file(src: str, dst: str):
    """Kopie přes dočasný soubor – přerušená záloha nenechá na cíli poškozený soubor."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + ".tmp"
    shutil.copy2(src, tmp)
    os.replace(tmp, dst)


def sync_attachments(target_root: str) -> int:
    """Doplní do `target_root`/archiv chybějící nebo změněné přílohy. Vrací počet zkopírovaných."""
    source = database.ARCHIVE_DIR
    copied = 0
    for folder, _dirs, files in os.walk(source):
        rel = os.path.relpath(folder, source)
        for name in files:
            src = os.path.join(folder, name)
            dst = os.path.normpath(os.path.join(target_root, "archiv", rel, name))
            if os.path.isfile(dst) and os.path.getsize(dst) == os.path.getsize(src):
                continue
            _copy_file(src, dst)
            copied += 1
    return copied


def get_second_dir() -> str:
    conn = database.get_db()
    try:
        row = conn.execute("SELECT backup_second_dir FROM svj_info WHERE id = 1").fetchone()
        return ((row[0] if row else "") or "").strip()
    finally:
        conn.close()


def check_second_dir(path: str) -> str:
    """Ověří složku pro druhou zálohu (existuje, lze do ní zapisovat, není to složka s daty). Vrací absolutní cestu."""
    path = (path or "").strip().strip('"')
    if not os.path.isabs(path):
        raise ValueError("Zadejte celou cestu ke složce, např. E:\\Zalohy.")
    path = os.path.abspath(path)
    if not os.path.isdir(path):
        raise ValueError("Složka neexistuje nebo není dostupná (je disk připojený?).")
    for own in (database.BACKUP_DIR, database.ARCHIVE_DIR):
        own = os.path.normcase(os.path.abspath(own))
        if os.path.normcase(path) == own or os.path.normcase(path).startswith(own + os.sep):
            raise ValueError("Vyberte jinou složku, než kde už aplikace svá data a zálohy má.")
    try:
        os.makedirs(os.path.join(path, SECOND_SUBDIR), exist_ok=True)
        probe = os.path.join(path, SECOND_SUBDIR, ".zapis-test")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
    except OSError as e:
        raise ValueError(f"Do složky nelze zapisovat: {e.strerror or e}")
    return path


def _read_status() -> dict:
    try:
        with open(os.path.join(database.BACKUP_DIR, STATUS_FILE), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def run_backup(db_backup: Optional[str] = None) -> dict:
    """Doplní k záloze databáze přílohy a vše zkopíruje na druhé místo. Chyba druhého místa
    (nepřipojený disk) nic neshodí, jen se zapíše do stavu."""
    with _lock:
        now = datetime.now().isoformat(timespec="seconds")
        backup_dir = database.BACKUP_DIR
        db_backup = db_backup or database.backup_db_now()
        os.makedirs(backup_dir, exist_ok=True)
        status = {"date": now, "db_file": os.path.basename(db_backup) if db_backup else None, "error": ""}
        try:
            sync_attachments(backup_dir)
        except OSError as e:
            log.exception("Záloha příloh selhala")
            status["error"] = f"Přílohy se nepodařilo zálohovat: {e.strerror or e}"

        second = get_second_dir()
        if second:
            earlier = _read_status().get("second") or {}
            info = {"dir": second, "ok": False, "error": "",
                    "last_success": earlier.get("last_success") if earlier.get("dir") == second else None}
            try:
                if not os.path.isdir(second):
                    raise OSError("složka není dostupná (je disk připojený?)")
                target = os.path.join(second, SECOND_SUBDIR)
                if db_backup:
                    _copy_file(db_backup, os.path.join(target, os.path.basename(db_backup)))
                    database.prune_backups(target)
                sync_attachments(target)
                info.update(ok=True, last_success=now)
            except OSError as e:
                log.warning("Druhá záloha selhala: %s", e)
                info["error"] = str(e.strerror or e)
            status["second"] = info
        with open(os.path.join(backup_dir, STATUS_FILE), "w", encoding="utf-8") as f:
            json.dump(status, f, ensure_ascii=False, indent=2)
        return backup_status()


def backup_status() -> dict:
    """Stav záloh pro Nastavení."""
    second_dir = get_second_dir()
    st = _read_status()
    second = st.get("second") or {}
    if second.get("dir") != second_dir:
        second = {}
    same_drive = bool(second_dir) and (
        os.path.splitdrive(os.path.abspath(second_dir))[0].lower()
        == os.path.splitdrive(os.path.abspath(database.BACKUP_DIR))[0].lower()
    )
    return {
        "backup_dir": os.path.abspath(database.BACKUP_DIR),
        "last_backup": st.get("date"),
        "error": st.get("error") or "",
        "second_dir": second_dir,
        "second_same_drive": same_drive,
        "second_ok": second.get("ok"),
        "second_error": second.get("error") or "",
        "second_last_success": second.get("last_success"),
    }


def run_backup_in_background(db_backup: Optional[str]) -> threading.Thread:
    """Přílohy a druhé místo při startu – na pozadí, aby pomalý disk nezdržel otevření aplikace."""
    def _run():
        try:
            run_backup(db_backup)
        except Exception:
            log.exception("Záloha na pozadí selhala")
    t = threading.Thread(target=_run, name="svj-backup", daemon=True)
    t.start()
    return t
