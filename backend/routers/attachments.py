"""
Obecné přílohy (soubory) navázané na libovolnou entitu – revize, později dokumenty, faktury.
Soubory se ukládají do složky `archiv/<entity_type>/` vedle databáze.
Upload probíhá jako JSON s obsahem v base64 (bez nutnosti instalovat python-multipart).
"""
import os
import re
import uuid
import base64
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from database import db_dep, dict_from_row, ARCHIVE_DIR

router = APIRouter(prefix="/api/attachments", tags=["Přílohy"])

ALLOWED_ENTITY_TYPES = {"inspection", "document"}
MAX_SIZE_BYTES = 20 * 1024 * 1024  # 20 MB


class AttachmentUpload(BaseModel):
    entity_type: str
    entity_id: int
    filename: str
    mime_type: Optional[str] = "application/octet-stream"
    data_base64: str


def _safe_filename(name: str) -> str:
    name = os.path.basename(name or "soubor")
    name = re.sub(r"[^\w.\- ]", "_", name, flags=re.UNICODE).strip() or "soubor"
    return name[:120]


def _file_path(entity_type: str, stored_name: str) -> str:
    return os.path.join(ARCHIVE_DIR, entity_type, stored_name)


def save_attachment_bytes(conn, entity_type: str, entity_id: int, filename: str, mime_type: str, raw: bytes) -> dict:
    """Uloží soubor na disk a vytvoří záznam v tabulce attachments (bez commitu)."""
    if entity_type not in ALLOWED_ENTITY_TYPES:
        raise HTTPException(status_code=400, detail=f"Nepodporovaný typ přílohy: {entity_type}")
    if len(raw) > MAX_SIZE_BYTES:
        raise HTTPException(status_code=400, detail="Soubor je větší než 20 MB")
    safe = _safe_filename(filename)
    stored_name = f"{uuid.uuid4().hex[:12]}_{safe}"
    os.makedirs(os.path.join(ARCHIVE_DIR, entity_type), exist_ok=True)
    with open(_file_path(entity_type, stored_name), "wb") as f:
        f.write(raw)
    cur = conn.execute("""
        INSERT INTO attachments (entity_type, entity_id, filename, stored_name, mime_type, size_bytes)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (entity_type, entity_id, safe, stored_name, mime_type or "application/octet-stream", len(raw)))
    return dict_from_row(conn.execute("SELECT * FROM attachments WHERE id = ?", (cur.lastrowid,)).fetchone())


def list_attachments(conn, entity_type: str, entity_id: int) -> list:
    rows = conn.execute(
        "SELECT * FROM attachments WHERE entity_type = ? AND entity_id = ? ORDER BY uploaded_at",
        (entity_type, entity_id)
    ).fetchall()
    return [dict_from_row(r) for r in rows]


def delete_attachments_for(conn, entity_type: str, entity_id: int):
    """Smaže všechny přílohy entity z disku i z DB (bez commitu)."""
    for att in list_attachments(conn, entity_type, entity_id):
        _remove_file(att)
    conn.execute("DELETE FROM attachments WHERE entity_type = ? AND entity_id = ?", (entity_type, entity_id))


def _remove_file(att: dict):
    try:
        os.remove(_file_path(att["entity_type"], att["stored_name"]))
    except FileNotFoundError:
        pass


def read_attachment_base64(att: dict) -> Optional[str]:
    try:
        with open(_file_path(att["entity_type"], att["stored_name"]), "rb") as f:
            return base64.b64encode(f.read()).decode("ascii")
    except FileNotFoundError:
        return None


@router.post("")
def upload_attachment(payload: AttachmentUpload, conn=Depends(db_dep)):
    data = payload.data_base64
    if "," in data and data.strip().startswith("data:"):
        data = data.split(",", 1)[1]  # odstranit prefix data URL
    try:
        raw = base64.b64decode(data, validate=False)
    except Exception:
        raise HTTPException(status_code=400, detail="Neplatný obsah souboru (base64)")
    if payload.entity_type == "inspection":
        if not conn.execute("SELECT id FROM inspections WHERE id = ?", (payload.entity_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Záznam revize nenalezen")
    elif payload.entity_type == "document":
        if not conn.execute("SELECT id FROM house_documents WHERE id = ?", (payload.entity_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Dokument nenalezen")
    att = save_attachment_bytes(conn, payload.entity_type, payload.entity_id, payload.filename, payload.mime_type, raw)
    conn.commit()
    return att


@router.get("/{att_id}/download")
def download_attachment(att_id: int, inline: bool = True, conn=Depends(db_dep)):
    row = conn.execute("SELECT * FROM attachments WHERE id = ?", (att_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Příloha nenalezena")
    path = _file_path(row["entity_type"], row["stored_name"])
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Soubor přílohy chybí na disku")
    return FileResponse(
        path,
        media_type=row["mime_type"],
        filename=row["filename"],
        content_disposition_type="inline" if inline else "attachment",
    )


@router.delete("/{att_id}")
def delete_attachment(att_id: int, conn=Depends(db_dep)):
    row = conn.execute("SELECT * FROM attachments WHERE id = ?", (att_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Příloha nenalezena")
    _remove_file(dict_from_row(row))
    conn.execute("DELETE FROM attachments WHERE id = ?", (att_id,))
    conn.commit()
    return {"status": "ok"}
