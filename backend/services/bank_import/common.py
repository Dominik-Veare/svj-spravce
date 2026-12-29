"""Společné pomocné funkce importu: parsování data a měsíční předpisy bytů pro párování."""
from datetime import datetime


PRESCRIPTION_AMOUNT_COLS = ("repair_fund", "advance_electricity", "advance_water", "advance_maintenance", "advance_other")


def parse_date(s):
    try:
        return datetime.strptime(s or "", "%Y-%m-%d")
    except Exception:
        return None


class PrescriptionLookup:
    """Měsíční předpis bytu. Počítá s tím, že může být více řádků na byt a rok
    (sloupec valid_from_month – platí řádek s největším valid_from_month <= měsíc).
    Pokud sloupec neexistuje, bere se jediný řádek pro byt a rok; pro rok bez předpisu poslední starší."""

    def __init__(self, conn):
        self.rows = {}
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(prescriptions)").fetchall()]
            amount_cols = [c for c in PRESCRIPTION_AMOUNT_COLS if c in cols]
            has_vfm = "valid_from_month" in cols
            for r in conn.execute("SELECT * FROM prescriptions").fetchall():
                r = dict(r)
                total = round(sum(float(r.get(c) or 0.0) for c in amount_cols), 2)
                year = int(r.get("year") or 0)
                vfm = 1
                if has_vfm and r.get("valid_from_month") not in (None, ""):
                    raw = r["valid_from_month"]
                    if isinstance(raw, str) and "-" in raw:  # tolerujeme i formát "YYYY-MM"
                        y_s, m_s = raw.split("-")[:2]
                        year, vfm = int(y_s), int(m_s)
                    else:
                        vfm = int(raw)
                self.rows.setdefault(r["apartment_id"], []).append((year, vfm, total))
        except Exception:
            self.rows = {}
        for lst in self.rows.values():
            lst.sort()

    def total(self, apt_id, year: int, month: int) -> float:
        best = None
        for (y, m, t) in self.rows.get(apt_id, []):
            if (y, m) <= (year, month):
                best = t
        if best is None:
            # Předpis až po daném měsíci – vezmeme nejbližší (lepší než nic pro párování)
            lst = self.rows.get(apt_id, [])
            same_year = [t for (y, m, t) in lst if y == year]
            best = same_year[0] if same_year else 0.0
        return float(best or 0.0)
