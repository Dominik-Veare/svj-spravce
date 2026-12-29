"""Mezinárodní formáty výpisů: camt.053 / camt.052 (XML, ISO 20022) a MT940 (SWIFT)."""
import re
import xml.etree.ElementTree as ET
from datetime import date
from typing import Any, Dict, List

from bank_accounts import find_symbol, normalize_account


def _tx(day, amount, credit, vs, ss, account, message) -> Dict[str, Any]:
    return {
        "date": day, "amount": round(amount, 2), "is_credit": credit,
        "variable_symbol": vs, "specific_symbol": ss,
        "counter_account": normalize_account(account), "message": " ".join(message.split()),
    }


# ------------------------------------------------------------------
# camt.053
# ------------------------------------------------------------------
def is_camt(content: str) -> bool:
    head = content.lstrip("\ufeff \r\n\t")[:4000]
    return head.startswith("<") and ("BkToCstmr" in head or "camt.05" in head)


def _strip_namespaces(root):
    for el in root.iter():
        if isinstance(el.tag, str):
            el.tag = el.tag.split("}")[-1]
    return root


def _text(el, path: str) -> str:
    found = el.find(path) if el is not None else None
    return (found.text or "").strip() if found is not None else ""


def _number(raw: str) -> float:
    try:
        return float(raw)
    except ValueError:
        return 0.0


def parse_camt(content: str) -> List[Dict[str, Any]]:
    clean = re.sub(r"^\s*<\?xml[^>]*\?>", "", content.lstrip("\ufeff"))
    if "<!DOCTYPE" in clean or "<!ENTITY" in clean:
        return []  # výpis z banky entity nepoužívá
    try:
        root = _strip_namespaces(ET.fromstring(clean))
    except ET.ParseError:
        return []
    out = []
    for entry in root.iter("Ntry"):
        if _text(entry, "Sts") == "PDNG" or _text(entry, "Sts/Cd") == "PDNG":
            continue  # nezaúčtovaný pohyb
        # Storno (RvslInd) má CdtDbtInd už podle skutečného pohybu na účtu
        credit = _text(entry, "CdtDbtInd") == "CRDT"
        day = next((d[:10] for d in (_text(entry, p) for p in (
            "BookgDt/Dt", "BookgDt/DtTm", "ValDt/Dt", "ValDt/DtTm")) if d), "")
        total = _number(_text(entry, "Amt"))
        if not day or not total:
            continue
        details = entry.findall("NtryDtls/TxDtls")
        amounts = [_number(_text(d, "Amt") or _text(d, "AmtDtls/TxAmt/Amt")) for d in details]
        # Hromadný zápis: rozepsat jen tehdy, když součet dílčích plateb sedí na částku zápisu
        if len(details) < 2 or any(a <= 0 for a in amounts) or abs(sum(amounts) - total) >= 0.01:
            details, amounts = details[:1] or [None], [total]
        for d, amount in zip(details, amounts):
            side = "Dbtr" if credit else "Cdtr"
            name = _text(d, f"RltdPties/{side}/Nm") or _text(d, f"RltdPties/{side}/Pty/Nm")
            acc = f"RltdPties/{side}Acct/Id"
            account = _text(d, f"{acc}/IBAN") or _text(d, f"{acc}/Othr/Id")
            agent = f"RltdAgts/{side}Agt/FinInstnId"
            code = _text(d, f"{agent}/ClrSysMmbId/MmbId") or _text(d, f"{agent}/Othr/Id")
            if account and "/" not in account and account.replace("-", "").isdigit() and re.fullmatch(r"\d{4}", code):
                account = f"{account}/{code}"
            remittance = [(u.text or "").strip() for u in d.findall("RmtInf/Ustrd")] if d is not None else []
            refs = [(r.text or "").strip() for r in d.findall("RmtInf/Strd/CdtrRefInf/Ref")] if d is not None else []
            symbols = " ".join(refs + [_text(d, "Refs/EndToEndId")] + remittance)
            extra = _text(d, "AddtlTxInf") or _text(entry, "AddtlNtryInf")
            texts = []
            for t in [name] + remittance + ([] if any(remittance) else [extra]):
                if t and t not in texts:
                    texts.append(t)
            out.append(_tx(day, amount, credit, find_symbol(symbols, "VS"), find_symbol(symbols, "SS"),
                           account, " - ".join(texts)))
    return out


# ------------------------------------------------------------------
# MT940
# ------------------------------------------------------------------
_LINE_61 = re.compile(r"^(\d{2})(\d{2})(\d{2})(\d{4})?(R?[CD])[A-Z]?(\d+(?:,\d*)?)(.*)", re.DOTALL)


def is_mt940(content: str) -> bool:
    return bool(re.search(r"(?m)^:61:\d{6}", content)) and bool(re.search(r"(?m)^:(?:20|25|60[FM]):", content))


def parse_mt940(content: str) -> List[Dict[str, Any]]:
    fields = re.findall(r"(?ms)^:(\d{2}[A-Z]?):(.*?)(?=^:\d{2}[A-Z]?:|^-\}?\s*$|\Z)", content.replace("\r\n", "\n"))
    out, last = [], None
    for tag, body in fields:
        if tag == "61":
            last = None
            m = _LINE_61.match(body.strip())
            if not m:
                continue
            yy, mm, dd, entry, kind, amount, rest = m.groups()
            try:
                day = date(2000 + int(yy), int(mm), int(dd))
                if entry:  # datum zaúčtování MMDD; rok podle valuty (přelom roku)
                    booked = date(day.year, int(entry[:2]), int(entry[2:]))
                    if abs((booked - day).days) > 180:
                        booked = date(day.year + (1 if booked < day else -1), booked.month, booked.day)
                    day = booked
            except ValueError:
                continue
            # RC = storno kreditu (peníze pryč), RD = storno debetu (peníze zpět)
            last = _tx(day.isoformat(), float(amount.rstrip(",").replace(",", ".")), kind in ("C", "RD"),
                       find_symbol(rest, "VS"), find_symbol(rest, "SS"), "", "")
            if last["amount"]:
                out.append(last)
        elif tag == "86" and last:
            body = body.replace("\n", "")
            sub = re.findall(r"\?(\d{2})([^?]*)", body)
            if sub:
                def join(codes, sep=""):
                    return sep.join(v for k, v in sub if k in codes)
                text = join([f"{i}" for i in range(20, 30)] + ["60", "61", "62", "63"])
                account, bank = join(["31"]).strip(), join(["30"]).strip()
                name = join(["32", "33"]).strip()
                if account and "/" not in account and account.replace("-", "").isdigit() and re.fullmatch(r"\d{4}", bank):
                    account = f"{account}/{bank}"
                message = " - ".join(t for t in (name, text.strip() or join(["00"]).strip()) if t)
            else:
                text = message = body
                m = re.search(r"(?<![\d/-])(?:\d{1,6}-)?\d{2,10}/\d{4}(?!\d)|\bCZ\d{22}\b", body)
                account = m.group(0) if m else ""
            last["counter_account"] = normalize_account(account)
            last["message"] = " ".join(message.split())
            last["variable_symbol"] = last["variable_symbol"] or find_symbol(text, "VS")
            last["specific_symbol"] = last["specific_symbol"] or find_symbol(text, "SS")
            last = None
    return out
