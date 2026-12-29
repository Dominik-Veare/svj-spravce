"""Dekódování vstupu bankovního výpisu (base64 → text ve správném kódování)."""
import base64
import binascii


class UnsupportedStatement(ValueError):
    """Soubor není textový výpis (Excel, PDF)."""


def decode_statement_content(content, base64_content):
    """Surové bajty souboru: UTF-16 (podle BOM), UTF-8, Windows-1250 (častý u českých bank), ISO-8859-2.
    Bez base64 vrátí původní `content`."""
    if not base64_content:
        return content
    try:
        raw = base64.b64decode(base64_content)
    except (binascii.Error, ValueError):
        return content
    if raw.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0")):
        raise UnsupportedStatement("Soubor Excelu aplikace nečte. Stáhněte z banky výpis ve formátu GPC (ABO), CSV nebo XML (camt.053).")
    if raw.startswith(b"%PDF"):
        raise UnsupportedStatement("Výpis v PDF aplikace nečte. Stáhněte z banky výpis ve formátu GPC (ABO), CSV nebo XML (camt.053).")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    for encoding in ("utf-8", "cp1250"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("iso-8859-2", errors="replace")
