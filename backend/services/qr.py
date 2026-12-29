"""QR Platba – český standard SPAYD (Short Payment Descriptor, ČBA).

Řetězec:  SPD*1.0*ACC:<IBAN>*AM:<částka>*CC:CZK*X-VS:<vs>*MSG:<zpráva>[*RN:<příjemce>][*DT:<RRRRMMDD>]

Účet SVJ se v aplikaci zadává v tuzemském tvaru `předčíslí-číslo/kód banky`
(např. 19-2000145399/0800) – převádí se na IBAN (CZkk BBBB PPPPPP CCCCCCCCCC)
s kontrolním součtem mod 97 (ISO 13616). Tuzemský účet se nejdřív ověří vahami
mod 11 (vyhláška ČNB č. 169/2011 Sb.), aby překlep neskončil QR kódem na cizí účet.
QR se vykresluje jako SVG knihovnou `segno` (čistý Python).
"""
import io
import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

_PREFIX_WEIGHTS = (10, 5, 8, 4, 2, 1)
_NUMBER_WEIGHTS = (6, 3, 7, 9, 10, 5, 8, 4, 2, 1)
_DOMESTIC_RE = re.compile(r"^(?:(\d{1,6})-)?(\d{2,10})/(\d{4})$")


class QrPaymentError(ValueError):
    """Srozumitelná chyba pro uživatele (neplatný účet, částka, VS …)."""


def _mod11_ok(digits: str, weights) -> bool:
    digits = digits.zfill(len(weights))
    return sum(int(d) * w for d, w in zip(digits, weights)) % 11 == 0


def _iban_check_digits(country: str, bban: str) -> str:
    rearranged = bban + country + "00"
    numeric = "".join(str(int(ch, 36)) for ch in rearranged)
    return f"{98 - int(numeric) % 97:02d}"


def iban_is_valid(iban: str) -> bool:
    s = re.sub(r"\s+", "", iban or "").upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", s):
        return False
    if s.startswith("CZ") and len(s) != 24:
        return False
    numeric = "".join(str(int(ch, 36)) for ch in s[4:] + s[:4])
    return int(numeric) % 97 == 1


def czech_account_to_iban(account: str) -> str:
    """'19-2000145399/0800' -> 'CZ6508000000192000145399'. Přijme i hotový IBAN (ověří ho)."""
    raw = re.sub(r"\s+", "", account or "")
    if not raw:
        raise QrPaymentError("Číslo účtu není vyplněné.")
    if re.match(r"^[A-Za-z]{2}\d", raw):
        iban = raw.upper()
        if not iban_is_valid(iban):
            raise QrPaymentError(f"IBAN „{account}“ není platný (nesedí kontrolní součet).")
        return iban
    m = _DOMESTIC_RE.match(raw)
    if not m:
        raise QrPaymentError(
            f"Číslo účtu „{account}“ nemá tvar předčíslí-číslo/kód banky (např. 19-2000145399/0800)."
        )
    prefix, number, bank = m.group(1) or "", m.group(2), m.group(3)
    if prefix and not _mod11_ok(prefix, _PREFIX_WEIGHTS):
        raise QrPaymentError(f"Předčíslí účtu „{account}“ není platné (kontrola mod 11) – zkontrolujte překlep.")
    if not _mod11_ok(number, _NUMBER_WEIGHTS) or int(number) == 0:
        raise QrPaymentError(f"Číslo účtu „{account}“ není platné (kontrola mod 11) – zkontrolujte překlep.")
    bban = bank + prefix.zfill(6) + number.zfill(10)
    return "CZ" + _iban_check_digits("CZ", bban) + bban


def format_iban(iban: str) -> str:
    return " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))


def _clean_text(value: str, max_len: int) -> str:
    """Bez diakritiky (kompatibilita bankovních aplikací), bez '*' (oddělovač SPAYD)."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[*\r\n\t]+", " ", text)
    return re.sub(r"\s{2,}", " ", text).strip()[:max_len].strip()


def _format_amount(amount) -> str:
    try:
        d = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except Exception:
        raise QrPaymentError("Částka není číslo.")
    if d <= 0:
        raise QrPaymentError("Částka k úhradě musí být větší než 0 Kč.")
    if d >= Decimal("10000000"):
        raise QrPaymentError("Částka je příliš vysoká pro QR platbu.")
    return f"{d:.2f}"


def build_spayd(account: str, amount, vs: Optional[str] = None, message: str = "",
                recipient: str = "", due_date: Optional[str] = None) -> dict:
    """Sestaví SPAYD řetězec. Vrací {spayd, iban, amount, vs, message}."""
    iban = czech_account_to_iban(account)
    am = _format_amount(amount)
    parts = ["SPD", "1.0", f"ACC:{iban}", f"AM:{am}", "CC:CZK"]
    vs_clean = re.sub(r"\s+", "", str(vs or ""))
    if vs_clean:
        if not vs_clean.isdigit() or len(vs_clean) > 10:
            raise QrPaymentError(f"Variabilní symbol „{vs}“ musí mít nejvýše 10 číslic.")
        parts.append(f"X-VS:{vs_clean}")
    msg = _clean_text(message, 60)
    if msg:
        parts.append(f"MSG:{msg}")
    rn = _clean_text(recipient, 35)
    if rn:
        parts.append(f"RN:{rn}")
    if due_date:
        dt = re.sub(r"\D", "", str(due_date))[:8]
        if len(dt) == 8:
            parts.append(f"DT:{dt}")
    return {"spayd": "*".join(parts), "iban": iban, "amount": float(am), "vs": vs_clean, "message": msg}


def qr_svg(data: str, scale: int = 1) -> str:
    """SVG QR kódu (černá na bílé, okraj 4 moduly, bez pevné velikosti → škáluje se CSS)."""
    import segno

    qr = segno.make(data, error="m", micro=False)
    buf = io.BytesIO()
    qr.save(buf, kind="svg", scale=scale, border=4, dark="#000000", light="#ffffff",
            xmldecl=False, omitsize=True, title="QR Platba")
    return buf.getvalue().decode("utf-8")
