"""Účetní deník – zápis účetních případů (předpisy, platby vlastníků, náklady, ruční interní doklady)."""
from typing import Any, Dict, List, Optional

from services.money import round2
from services.periods import prescription_for_month

from .chart import ACCOUNT_MAP, MONTH_NAMES_CS, classify_expense_account


class Journal:
    """Účetní deník. Každý zápis dostane pořadové číslo `seq` v pořadí vložení;
    `finalize()` deník seřadí chronologicky (počáteční stavy vždy první) a očísluje řádky."""

    def __init__(self, apt_by_id: Dict[int, Dict[str, Any]]):
        self.entries: List[Dict[str, Any]] = []
        self._seq = 1
        self._apt_by_id = apt_by_id

    def add(
        self,
        date_str: str,
        doc_number: str,
        description: str,
        debit_acc: str,
        credit_acc: str,
        amount: float,
        source_type: str,
        source_id: Optional[int] = None,
        apartment_id: Optional[int] = None,
        is_opening: bool = False,
        is_manual: bool = False,
        note: str = "",
        edit_meta: Optional[Dict[str, Any]] = None
    ):
        amt = round(float(amount or 0.0), 2)
        if amt <= 0:
            return
        apt = self._apt_by_id.get(apartment_id) if apartment_id else None
        self.entries.append({
            "seq": self._seq,
            "date": date_str,
            "doc_number": doc_number,
            "description": description,
            "debit_account": debit_acc,
            "debit_name": ACCOUNT_MAP.get(debit_acc, {}).get("name", debit_acc),
            "credit_account": credit_acc,
            "credit_name": ACCOUNT_MAP.get(credit_acc, {}).get("name", credit_acc),
            "amount": amt,
            "source_type": source_type,
            "source_id": source_id,
            "apartment_id": apartment_id,
            "unit_number": apt["unit_number"] if apt else None,
            "is_opening": is_opening,
            "is_manual": is_manual,
            "note": note,
            "edit_meta": edit_meta or {}
        })
        self._seq += 1

    def finalize(self) -> List[Dict[str, Any]]:
        self.entries.sort(key=lambda x: (0 if x["is_opening"] else 1, x["date"], x["seq"]))
        for i, item in enumerate(self.entries, start=1):
            item["row_number"] = i
        return self.entries


def post_prescriptions(journal: Journal, year: int, apartments, presc_rows_by_apt, active_months,
                       ignored_months_set, start_year: int, start_month: int, start_date: str):
    """Měsíční předpisy záloh a příspěvků vlastníků (311 / 955 a 311 / 324).
    Vrací (předepsáno po bytech, předepsáno do fondu oprav celkem, předepsané zálohy na služby po bytech)."""
    prescribed_by_apt: Dict[int, float] = {a["id"]: 0.0 for a in apartments}
    prescribed_rf_total = 0.0
    prescribed_services: Dict[int, float] = {a["id"]: 0.0 for a in apartments}

    for m in active_months:
        m_date = f"{year}-{m:02d}-01"
        if year == start_year and m == start_month and start_date > m_date:
            m_date = start_date
        for apt in apartments:
            apt_id = apt["id"]
            if (apt_id, m) in ignored_months_set:
                # Tento měsíc je pro tento byt ignorován -> žádný závazek / předpis nevzniká
                continue
            pr = prescription_for_month(presc_rows_by_apt.get(apt_id), m) or {}
            rf_amt = round(float(pr.get("repair_fund") or 0.0), 2)
            srv_amt = round(
                float(pr.get("advance_electricity") or 0.0)
                + float(pr.get("advance_water") or 0.0)
                + float(pr.get("advance_maintenance") or 0.0)
                + float(pr.get("advance_other") or 0.0),
                2
            )
            presc_meta = {
                "type": "prescription",
                "apartment_id": apt_id,
                "unit_number": apt["unit_number"],
                "owner_name": apt["owner_name"],
                "year": year,
                "month": m,
                "monthly_amount": round(rf_amt + srv_amt, 2),
                "prescription_id": pr.get("id"),
                "valid_from_month": pr.get("valid_from_month")
            }
            if rf_amt > 0:
                journal.add(
                    date_str=m_date,
                    doc_number=f"PR-{year}-{m:02d}/B{apt['unit_number']}",
                    description=f"Předpis příspěvku na správu domu a fond oprav ({MONTH_NAMES_CS[m]} {year}) – Byt č. {apt['unit_number']} ({apt['owner_name']})",
                    debit_acc="311",
                    credit_acc="955",
                    amount=rf_amt,
                    source_type="prescription",
                    apartment_id=apt_id,
                    edit_meta=presc_meta
                )
                prescribed_by_apt[apt_id] = round(prescribed_by_apt[apt_id] + rf_amt, 2)
                prescribed_rf_total = round(prescribed_rf_total + rf_amt, 2)
            if srv_amt > 0:
                journal.add(
                    date_str=m_date,
                    doc_number=f"PRS-{year}-{m:02d}/B{apt['unit_number']}",
                    description=f"Předpis záloh na služby ({MONTH_NAMES_CS[m]} {year}) – Byt č. {apt['unit_number']} ({apt['owner_name']})",
                    debit_acc="311",
                    credit_acc="324",
                    amount=srv_amt,
                    source_type="prescription",
                    apartment_id=apt_id,
                    edit_meta=presc_meta
                )
                prescribed_by_apt[apt_id] = round(prescribed_by_apt[apt_id] + srv_amt, 2)
                prescribed_services[apt_id] = round(prescribed_services[apt_id] + srv_amt, 2)

    return prescribed_by_apt, prescribed_rf_total, prescribed_services


def post_payments(journal: Journal, year: int, apartments, apt_by_id, payments) -> Dict[int, float]:
    """Přijaté platby od vlastníků (221 / 311, včetně úhrad nedoplatku z vyúčtování). Vrací uhrazeno po bytech."""
    paid_by_apt: Dict[int, float] = {a["id"]: 0.0 for a in apartments}
    for idx, pay in enumerate(payments, start=1):
        apt_id = pay["apartment_id"]
        apt = apt_by_id.get(apt_id)
        unit_label = f"Byt č. {apt['unit_number']} ({apt['owner_name']})" if apt else f"Byt ID {apt_id}"
        m_num = int(pay.get("month") or 1)
        m_label = MONTH_NAMES_CS[m_num] if 1 <= m_num <= 12 else str(m_num)
        amt = round(float(pay["amount"] or 0.0), 2)
        settlement_year = pay.get("settlement_year")
        journal.add(
            date_str=pay["payment_date"],
            doc_number=f"BV-P{year}-{idx:03d}",
            description=(f"Úhrada nedoplatku z vyúčtování služeb za rok {settlement_year} – {unit_label}" if settlement_year
                         else f"Úhrada příspěvku / zálohy ({m_label} {year}) – {unit_label}"),
            debit_acc="221",
            # Nedoplatek z vyúčtování je od konce vyúčtovaného roku pohledávkou na 311 (viz closing.py)
            credit_acc="311",
            amount=amt,
            source_type="payment",
            source_id=pay["id"],
            apartment_id=apt_id,
            note=pay.get("note") or "",
            edit_meta={
                "type": "payment",
                **pay,
                "unit_number": apt["unit_number"] if apt else None,
                "owner_name": apt["owner_name"] if apt else ""
            }
        )
        if apt_id in paid_by_apt:
            paid_by_apt[apt_id] = round(paid_by_apt[apt_id] + amt, 2)
    return paid_by_apt


def fund_part(core, exp_row, amount: float) -> float:
    """Část nákladu hrazená z dlouhodobé zálohy 955 (zbytek kryjí zálohy na služby 324)."""
    key = exp_row.get("allocation_key") or "area_sqm"
    shares = core["allocations"].get(exp_row["id"])
    if key == "repair_fund" or not shares:
        return round2(amount)
    total = sum(shares.values())
    fund = sum(sh * core["apt"][aid]["unified_ratio"] for aid, sh in shares.items())
    return round2(amount * (fund / total)) if abs(total) > 0.004 else round2(amount)


def post_expenses(journal: Journal, year: int, expenses, core) -> float:
    """Náklady, poskytnuté provozní zálohy (314) a výdaje předsedy (325).

    Krytí rozúčtovaných nákladů (služeb): část připadající na měsíce s jednotným příspěvkem
    se čerpá z dlouhodobé zálohy 955, část krytá zálohami na služby se zúčtuje proti 324
    (stejná pravidla jako vyúčtování – services/settlement.year_core, předané jako `core`).
    Vrací náklady služeb zúčtované proti 324."""

    services_cost_vs_324 = 0.0
    for idx, exp in enumerate(expenses, start=1):
        raw_amt = round(float(exp["amount"] or 0.0), 2)
        if abs(raw_amt) < 0.005:
            continue

        target_acc = classify_expense_account(exp)
        payer = exp.get("payer") or "svj_bank"
        pay_credit_acc = "325" if payer == "chairman" else "221"
        supplier_str = f" ({exp['supplier']})" if exp.get("supplier") else ""
        base_desc = f"{exp['description']}{supplier_str}"
        exp_meta = {
            "type": "expense",
            **exp,
            "classified_account": target_acc,
            "is_income": raw_amt < 0,
            "abs_amount": abs(raw_amt)
        }

        if raw_amt > 0:
            # Standardní kladný výdaj nebo poskytnutá provozní záloha dodavateli (314)
            journal.add(
                date_str=exp["date"],
                doc_number=f"{'VP' if payer == 'chairman' else 'BV'}-V{year}-{idx:03d}",
                description=base_desc if target_acc not in ("314", "315") else f"Poskytnutá provozní záloha dodavateli: {base_desc}",
                debit_acc=target_acc,
                credit_acc=pay_credit_acc,
                amount=raw_amt,
                source_type="expense",
                source_id=exp["id"],
                edit_meta=exp_meta
            )
            if target_acc not in ("314", "315"):
                # Náklad na správu (třída 5) -> automatické čerpání dlouhodobé zálohy 955 do výnosů 649,
                # u služeb hrazených zálohami na služby zúčtování proti přijatým zálohám 324.
                # Poskytnuté provozní zálohy (314) nevstupují do nákladů ani nečerpají fond oprav (955).
                fund_amt = fund_part(core, exp, raw_amt)
                adv_amt = round2(raw_amt - fund_amt)
                journal.add(
                    date_str=exp["date"],
                    doc_number=f"ID-C{year}-{idx:03d}",
                    description=f"Čerpání dlouhodobé zálohy (fondu oprav) na krytí nákladu: {exp['description']}",
                    debit_acc="955",
                    credit_acc="649",
                    amount=fund_amt,
                    source_type="fund_drawdown",
                    source_id=exp["id"],
                    edit_meta=exp_meta
                )
                if adv_amt > 0:
                    services_cost_vs_324 = round2(services_cost_vs_324 + adv_amt)
                    journal.add(
                        date_str=exp["date"],
                        doc_number=f"ID-S{year}-{idx:03d}",
                        description=f"Zúčtování nákladu služeb proti přijatým zálohám na služby: {exp['description']}",
                        debit_acc="324",
                        credit_acc="649",
                        amount=adv_amt,
                        source_type="services_drawdown",
                        source_id=exp["id"],
                        edit_meta=exp_meta
                    )
        else:
            # Záporná položka v expenses = přijatá úhrada příspěvku / kompenzace + přeúčtování provozní zálohy
            abs_amt = abs(raw_amt)
            if target_acc in ("314", "315"):
                journal.add(
                    date_str=exp["date"],
                    doc_number=f"BV-V{year}-{idx:03d}",
                    description=f"Vyúčtování / vratka provozní zálohy: {base_desc}",
                    debit_acc=pay_credit_acc,
                    credit_acc=target_acc,
                    amount=abs_amt,
                    source_type="expense_refund",
                    source_id=exp["id"],
                    edit_meta=exp_meta
                )
            else:
                # 1. Příjem na bankovní účet do dlouhodobých záloh (955)
                journal.add(
                    date_str=exp["date"],
                    doc_number=f"BV-V{year}-{idx:03d}",
                    description=f"Přijatý příspěvek / úhrada do dlouhodobých záloh: {base_desc}",
                    debit_acc=pay_credit_acc,
                    credit_acc="955",
                    amount=abs_amt,
                    source_type="expense_refund",
                    source_id=exp["id"],
                    edit_meta=exp_meta
                )
                # 2. Přeúčtování poskytnuté provozní zálohy na účet 314 (snížení nákladu třídy 5)
                journal.add(
                    date_str=exp["date"],
                    doc_number=f"ID-Z{year}-{idx:03d}",
                    description=f"Evidovaná provozní záloha / snížení nákladu: {exp['description']}",
                    debit_acc="314",
                    credit_acc=target_acc,
                    amount=abs_amt,
                    source_type="expense",
                    source_id=exp["id"],
                    edit_meta=exp_meta
                )
                # 3. Červené storno (snížení) čerpání dlouhodobé zálohy 955 (resp. záloh na služby 324) do výnosů 649
                fund_abs = fund_part(core, exp, abs_amt)
                adv_abs = round2(abs_amt - fund_abs)
                journal.add(
                    date_str=exp["date"],
                    doc_number=f"ID-C{year}-{idx:03d}",
                    description=f"Snížení čerpání dlouhodobé zálohy (storno do výše skutečných nákladů): {exp['description']}",
                    debit_acc="649",
                    credit_acc="955",
                    amount=fund_abs,
                    source_type="fund_drawdown_reversal",
                    source_id=exp["id"],
                    edit_meta=exp_meta
                )
                if adv_abs > 0:
                    services_cost_vs_324 = round2(services_cost_vs_324 - adv_abs)
                    journal.add(
                        date_str=exp["date"],
                        doc_number=f"ID-S{year}-{idx:03d}",
                        description=f"Snížení zúčtování nákladu služeb proti zálohám na služby (storno): {exp['description']}",
                        debit_acc="649",
                        credit_acc="324",
                        amount=adv_abs,
                        source_type="fund_drawdown_reversal",
                        source_id=exp["id"],
                        edit_meta=exp_meta
                    )

    return services_cost_vs_324


def post_reimbursements(journal: Journal, year: int, reimbursed):
    """Proplacení výdajů předsedy z účtu SVJ (325 / 221) – v roce, kdy peníze z účtu odešly.
    Výdaj z prosince proplacený v lednu je k 31. 12. závazkem na účtu 325."""
    for idx, exp in enumerate(reimbursed, start=1):
        amt = round(float(exp["amount"] or 0.0), 2)
        journal.add(
            date_str=exp.get("reimbursement_date") or exp["date"],
            doc_number=f"BV-R{year}-{idx:03d}",
            description=f"Proplacení výdaje předsedovi z BÚ: {exp['description']}",
            debit_acc="325",
            credit_acc="221",
            amount=amt,
            source_type="reimbursement",
            source_id=exp["id"],
            note=exp.get("reimbursement_note") or "",
            edit_meta={
                "type": "expense",
                **exp,
                "classified_account": classify_expense_account(exp),
                "is_income": False,
                "abs_amount": amt
            }
        )


def post_manual_entries(journal: Journal, year: int, manual_entries):
    """Ruční interní doklady (accounting_manual_entries)."""
    for idx, man in enumerate(manual_entries, start=1):
        doc_no = man.get("doc_number") or f"ID-M{year}-{idx:03d}"
        journal.add(
            date_str=man["date"],
            doc_number=doc_no,
            description=man["description"],
            debit_acc=man["debit_account"],
            credit_acc=man["credit_account"],
            amount=float(man["amount"]),
            source_type="manual",
            source_id=man["id"],
            is_manual=True,
            note=man.get("note") or "",
            edit_meta={"type": "manual", **man}
        )
