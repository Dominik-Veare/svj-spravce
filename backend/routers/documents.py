"""Dokumentace domu, schůzí a usnesení SVJ."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

from database import db_dep, dict_from_row
from models import HouseDocumentInput
from routers import attachments as attachments_router

router = APIRouter(prefix="/api", tags=["Dokumenty"])


def _document_values(data: HouseDocumentInput, default_doc_date: str) -> tuple:
    """Normalizované hodnoty dokumentu (pořadí sloupců jako v INSERT/UPDATE)."""
    title = (data.title or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="Zadejte název dokumentu nebo schůze")
    return (
        title,
        (data.category or "meetings").strip(),
        (data.doc_date or default_doc_date).strip(),
        (data.doc_number or "").strip(),
        data.apartment_id if data.apartment_id else None,
        (data.meeting_location or "").strip(),
        (data.meeting_attendees or "").strip(),
        (data.meeting_agenda or "").strip(),
        (data.meeting_resolution or "").strip(),
        (data.valid_until or "").strip(),
        1 if data.important else 0,
    )


@router.get("/documents")
def get_house_documents(conn=Depends(db_dep)):
    svj = dict_from_row(conn.execute("SELECT * FROM svj_info WHERE id = 1").fetchone())
    apartments = [dict_from_row(a) for a in conn.execute("SELECT * FROM apartments ORDER BY unit_number ASC").fetchall()]
    apt_by_id = {a["id"]: a for a in apartments}
    rows = conn.execute("""
        SELECT * FROM house_documents
        ORDER BY important DESC, doc_date DESC, id DESC
    """).fetchall()
    docs = []
    for r in rows:
        d = dict_from_row(r)
        apt = apt_by_id.get(d.get("apartment_id")) if d.get("apartment_id") else None
        d["unit_number"] = apt["unit_number"] if apt else None
        d["owner_name"] = apt["owner_name"] if apt else None
        d["attachments"] = attachments_router.list_attachments(conn, "document", d["id"])
        docs.append(d)
    return {
        "documents": docs,
        "apartments": apartments,
        "svj": svj
    }


@router.post("/documents")
def create_house_document(data: HouseDocumentInput, conn=Depends(db_dep)):
    values = _document_values(data, datetime.now().strftime("%Y-%m-%d"))
    cur = conn.execute("""
        INSERT INTO house_documents (
            title, category, doc_date, doc_number, apartment_id,
            meeting_location, meeting_attendees, meeting_agenda, meeting_resolution,
            valid_until, important
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, values)
    new_id = cur.lastrowid
    conn.commit()
    row = conn.execute("SELECT * FROM house_documents WHERE id = ?", (new_id,)).fetchone()
    res = dict_from_row(row)
    res["attachments"] = []
    return res


@router.put("/documents/{doc_id}")
def update_house_document(doc_id: int, data: HouseDocumentInput, conn=Depends(db_dep)):
    existing = conn.execute("SELECT * FROM house_documents WHERE id = ?", (doc_id,)).fetchone()
    if not existing:
        raise HTTPException(status_code=404, detail="Dokument nebyl nalezen")
    values = _document_values(data, existing["doc_date"])
    conn.execute("""
        UPDATE house_documents
        SET title = ?, category = ?, doc_date = ?, doc_number = ?, apartment_id = ?,
            meeting_location = ?, meeting_attendees = ?, meeting_agenda = ?,
            meeting_resolution = ?, valid_until = ?, important = ?
        WHERE id = ?
    """, values + (doc_id,))
    conn.commit()
    row = conn.execute("SELECT * FROM house_documents WHERE id = ?", (doc_id,)).fetchone()
    res = dict_from_row(row)
    res["attachments"] = attachments_router.list_attachments(conn, "document", doc_id)
    return res


@router.delete("/documents/{doc_id}")
def delete_house_document(doc_id: int, conn=Depends(db_dep)):
    existing = conn.execute("SELECT * FROM house_documents WHERE id = ?", (doc_id,)).fetchone()
    if not existing:
        raise HTTPException(status_code=404, detail="Dokument nebyl nalezen")
    attachments_router.delete_attachments_for(conn, "document", doc_id)
    conn.execute("DELETE FROM house_documents WHERE id = ?", (doc_id,))
    conn.commit()
    return {"status": "ok"}
