from typing import Annotated, Any, Dict, List, Optional

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field

from services.money import round2


def _money(v):
    """Peněžní částky se ukládají zaokrouhlené na haléře (REAL, 2 desetinná místa)."""
    return None if v is None else round2(v)


Money = Annotated[float, AfterValidator(_money)]
OptMoney = Annotated[Optional[float], AfterValidator(_money)]


class SVJInfo(BaseModel):
    name: str = "Společenství vlastníků jednotek"
    ico: str = ""
    address: str = ""
    bank_account: str = ""
    bank_name: str = ""
    chairman_name: str = ""
    chairman_phone: str = ""
    chairman_email: str = ""
    # Účet(y) předsedy oddělené čárkou – převody na něj jsou proplacení výdajů. None = ponechat.
    chairman_bank_account: Optional[str] = None
    initial_repair_fund: Money = 0.0
    initial_bank_balance: Money = 0.0
    settlement_deadline: str = "30. dubna"
    cadastre_territory: Optional[str] = ""
    cadastre_parcel_number: Optional[str] = ""
    cadastre_lv: Optional[str] = ""
    # None = ponechat uloženou hodnotu; "" = datum zahájení odvodit z dat (services/periods.py)
    operations_start_date: Optional[str] = None
    operations_start_month: Optional[int] = None
    # Dodavatelé a poplatek banky: None = ponechat uloženou hodnotu; "" / 0 = vymazat
    supplier_electricity_account: Optional[str] = None
    supplier_electricity_name: Optional[str] = None
    supplier_water_account: Optional[str] = None
    supplier_water_name: Optional[str] = None
    bank_monthly_fee: Optional[float] = None
    # Přeplatky ze služeb (zák. č. 67/2013 Sb.): 'refund' = vrátit do 4 měsíců od doručení vyúčtování,
    # 'carry_over' = převést do dalšího roku dle dohody / usnesení (surplus_resolution_ref). None = ponechat.
    surplus_handling: Optional[str] = None
    surplus_resolution_ref: Optional[str] = None
    # Den splatnosti měsíčního předpisu (1–31, u kratších měsíců poslední den). None = ponechat.
    payment_due_day: Optional[int] = None
    # Lhůty shromáždění (stanovy mohou určit jinak): pozvánka nejméně X dní předem, zápis do X dní. None = ponechat.
    meeting_invitation_days: Optional[int] = None
    meeting_minutes_days: Optional[int] = None
    # Statutární orgán: 'chairman' = předseda společenství, 'committee' = výbor. None = ponechat.
    statutory_body: Optional[str] = None
    # Podle stanov: začátek funkčního období předsedy (RRRR-MM-DD, "" = nevyplněno),
    # délka období v letech a limit samostatného rozhodování předsedy v Kč. None = ponechat.
    chairman_term_start: Optional[str] = None
    chairman_term_years: Optional[int] = None
    chairman_spending_limit: Optional[float] = None
    # Stanovy – shromáždění: náhradní shromáždění konat do X dní od původního, jeho usnášeníschopnost
    # (alespoň X % všech hlasů) a lhůta pro vyjádření per rollam (X dní od doručení výzvy). None = ponechat.
    substitute_meeting_days: Optional[int] = None
    substitute_quorum_percent: Optional[float] = None
    per_rollam_response_days: Optional[int] = None

class ApartmentModel(BaseModel):
    unit_number: int
    designation: str
    floor: int = 1
    area_sqm: float
    persons_count: int = 1
    owner_name: str
    owner_email: Optional[str] = ""
    owner_phone: Optional[str] = ""
    owner_bank_account: Optional[str] = ""
    variable_symbol: Optional[str] = ""
    note: Optional[str] = ""
    cadastre_unit_number: Optional[str] = ""
    cadastre_lv: Optional[str] = ""
    # Spoluvlastnický podíl z prohlášení vlastníka ('653/10000' nebo '6,53 %'), "" = podle plochy. None = ponechat.
    ownership_share: Optional[str] = None

class PrescriptionModel(BaseModel):
    apartment_id: int
    year: int
    repair_fund: Money = 0.0
    advance_electricity: Money = 0.0
    advance_water: Money = 0.0
    advance_maintenance: Money = 0.0
    advance_other: Money = 0.0
    # Předpis platí od tohoto měsíce (1–12) do další změny. None = upravit předpis,
    # který GET /api/prescriptions/{year} vrací jako aktuální (nebo vytvořit od ledna).
    valid_from_month: Optional[int] = Field(default=None, ge=1, le=12)

class PaymentModel(BaseModel):
    apartment_id: int
    year: int
    month: int
    amount: Money
    payment_date: str
    payment_type: str = "bank"
    variable_symbol: Optional[str] = ""
    note: Optional[str] = ""
    # Rok vyúčtování služeb, jehož nedoplatek platba hradí; None = platba měsíčního předpisu
    settlement_year: Optional[int] = None

class ExpenseModel(BaseModel):
    year: int
    date: str
    category: str
    category_name: str
    supplier: Optional[str] = ""
    invoice_number: Optional[str] = ""
    description: str
    amount: Money
    payer: str = "svj_bank"  # 'svj_bank' | 'chairman'
    chairman_reimbursed: int = 0  # 0 = dlužno předsedovi, 1 = proplaceno
    reimbursement_date: Optional[str] = ""
    reimbursement_note: Optional[str] = ""
    allocation_key: str = "area_sqm"  # 'area_sqm' | 'share' | 'persons' | 'equal' | 'repair_fund'

class OverpaymentInput(BaseModel):
    """Z účtu SVJ odešlo předsedovi víc, než byl náklad."""
    actual_cost: Money
    transferred: Money
    transfer_date: Optional[str] = ""
    returned_date: Optional[str] = ""  # vyplněno = předseda přeplatek už vrátil


class ReimburseExpense(BaseModel):
    reimbursement_date: str
    reimbursement_note: Optional[str] = ""


# ==========================================
# Modely požadavků dříve přijímaných jako `dict = Body(...)`
# ==========================================
# Modely jsou záměrně tolerantní (volitelná pole, extra="ignore"), aby zůstaly
# kompatibilní s tím, co posílá frontend (často celé objekty včetně id, created_at…).
# Prázdný řetězec u číselných polí se bere jako "nevyplněno" (None) – stejně jako dříve
# výrazy typu `int(data.get("x") or 0)`.

def _empty_to_none(v):
    if isinstance(v, str) and v.strip() == "":
        return None
    return v


def _number_to_str(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    return v


OptInt = Annotated[Optional[int], BeforeValidator(_empty_to_none)]
OptFloat = Annotated[Optional[float], BeforeValidator(_empty_to_none)]
LooseStr = Annotated[Optional[str], BeforeValidator(_number_to_str)]


class _LenientModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class ResidentInput(_LenientModel):
    apartment_id: OptInt = None
    full_name: Optional[str] = None
    role: Optional[str] = None
    phone: LooseStr = None
    email: Optional[str] = None
    birth_year: OptInt = None
    counts_for_services: Optional[bool] = True
    note: Optional[str] = None
    sync_persons_count: Optional[bool] = True
    # Období pobytu v bytě 'YYYY-MM-DD'; "" = neomezeno; None (nezasláno) = při úpravě ponechat
    valid_from: Optional[str] = None
    valid_to: Optional[str] = None


class HouseDocumentInput(_LenientModel):
    title: Optional[str] = None
    category: Optional[str] = None
    doc_date: Optional[str] = None
    doc_number: LooseStr = None
    apartment_id: OptInt = None
    meeting_location: Optional[str] = None
    meeting_attendees: Optional[str] = None
    meeting_agenda: Optional[str] = None
    meeting_resolution: Optional[str] = None
    valid_until: Optional[str] = None
    important: Optional[bool] = None


class ApartmentAccountInput(_LenientModel):
    owner_bank_account: LooseStr = ""
    variable_symbol: LooseStr = ""


class ApartmentAccountsUpdate(_LenientModel):
    accounts: Dict[str, ApartmentAccountInput] = {}


class SimplePrescriptionInput(_LenientModel):
    apartment_id: OptInt = None
    year: OptInt = None  # None = aktuální rok
    monthly_amount: Money = 2500.0
    valid_from_month: OptInt = None  # viz PrescriptionModel.valid_from_month


class IgnoreMonthInput(_LenientModel):
    apartment_id: OptInt = None
    year: OptInt = None
    month: OptInt = None
    ignored: Optional[bool] = True
    delete_existing_payments: Optional[bool] = True
    note: Optional[str] = None


class QuickPayInput(_LenientModel):
    apartment_id: OptInt = None
    year: OptInt = None
    month: OptInt = None
    payment_date: Optional[str] = None


class BankPreviewInput(_LenientModel):
    content: Optional[str] = ""
    filename: Optional[str] = ""
    base64_content: Optional[str] = ""


class BankSplitPart(_LenientModel):
    apartment_id: OptInt = None
    amount: OptFloat = None
    month: OptInt = None
    year: OptInt = None


class BankConfirmItem(_LenientModel):
    """Položka z náhledu /api/bank/preview (případně upravená uživatelem).

    Endpoint pracuje s `model_dump(exclude_unset=True)`, takže rozlišení
    „pole chybí“ vs. „pole je null“ zůstává stejné jako dříve u dict.get().
    """
    selected: Optional[bool] = None
    matched_type: Optional[str] = None
    date: Optional[str] = None
    year: OptInt = None
    month: OptInt = None
    amount: OptFloat = None
    counter_account: LooseStr = None
    variable_symbol: LooseStr = None
    supplier: Optional[str] = None
    message: Optional[str] = None
    description: Optional[str] = None
    status_text: Optional[str] = None
    apartment_id: OptInt = None
    split_parts: Optional[List[BankSplitPart]] = None
    is_chairman_loan: Optional[bool] = None
    reimburse_expense_id: OptInt = None
    return_expense_id: OptInt = None
    is_duplicate: Optional[bool] = None
    settlement_year: OptInt = None
    suggested_category: Optional[str] = None
    suggested_category_name: Optional[str] = None
    allocation_key: Optional[str] = None


class BackupSecondDirInput(_LenientModel):
    path: Optional[str] = ""


class ExpenseIdsInput(_LenientModel):
    ids: List[int] = []


class BankConfirmInput(_LenientModel):
    items: List[BankConfirmItem] = []


class BackupImportInput(_LenientModel):
    """Záloha z /api/backup/export. Řádky tabulek zůstávají volné slovníky
    (obnovují se jen sloupce, které v tabulce existují)."""
    export_date: Optional[str] = None
    backup_version: Optional[int] = None
    svj_info: Optional[Dict[str, Any]] = None
    apartments: Optional[List[Dict[str, Any]]] = None
    apartment_residents: Optional[List[Dict[str, Any]]] = None
    prescriptions: Optional[List[Dict[str, Any]]] = None
    payments: Optional[List[Dict[str, Any]]] = None
    payment_ignored_months: Optional[List[Dict[str, Any]]] = None
    expenses: Optional[List[Dict[str, Any]]] = None
    inspection_types: Optional[List[Dict[str, Any]]] = None
    inspections: Optional[List[Dict[str, Any]]] = None
    house_documents: Optional[List[Dict[str, Any]]] = None
    accounting_manual_entries: Optional[List[Dict[str, Any]]] = None
    attachments: Optional[List[Dict[str, Any]]] = None
    bank_match_rules: Optional[List[Dict[str, Any]]] = None
    settlement_deliveries: Optional[List[Dict[str, Any]]] = None
    debt_reminders: Optional[List[Dict[str, Any]]] = None
    # Shromáždění (starší zálohy je nemají → ponechají se stávající data)
    meetings: Optional[List[Dict[str, Any]]] = None
    meeting_items: Optional[List[Dict[str, Any]]] = None
    meeting_attendance: Optional[List[Dict[str, Any]]] = None
    meeting_votes: Optional[List[Dict[str, Any]]] = None
    # Kalendář povinností (starší zálohy je nemají → ponechají se stávající data)
    obligation_status: Optional[List[Dict[str, Any]]] = None
    obligation_custom: Optional[List[Dict[str, Any]]] = None


class DebtReminderModel(BaseModel):
    """Evidence odeslané upomínky dlužníkovi (method: 'print' | 'email' | 'other')."""
    apartment_id: int
    date: str
    amount: Money = 0.0
    method: str = "print"
    note: Optional[str] = ""


# ==========================================
# Shromáždění vlastníků / per rollam
# ==========================================
class MeetingInput(_LenientModel):
    kind: Optional[str] = None            # 'assembly' | 'per_rollam'
    title: Optional[str] = None
    meeting_date: Optional[str] = None    # YYYY-MM-DD; u per rollam termín pro odpovědi
    meeting_time: Optional[str] = None
    location: Optional[str] = None
    invitation_sent_date: Optional[str] = None
    minutes_date: Optional[str] = None
    chair_name: Optional[str] = None
    recorder_name: Optional[str] = None
    status: Optional[str] = None          # 'planned' | 'held' | 'closed'
    note: Optional[str] = None


class MeetingItemInput(_LenientModel):
    title: Optional[str] = None
    proposal: Optional[str] = None
    resolution_text: Optional[str] = None
    majority_type: Optional[str] = None
    resolution_type: Optional[str] = None
    resolution_year: OptInt = None
    order_no: OptInt = None


class MeetingAttendanceEntry(_LenientModel):
    apartment_id: int
    present: bool = False
    representation: Optional[str] = "personal"   # 'personal' | 'proxy'
    attendee_name: Optional[str] = ""
    proxy_name: Optional[str] = ""
    proxy_document: Optional[bool] = False
    note: Optional[str] = ""


class MeetingAttendanceInput(_LenientModel):
    entries: List[MeetingAttendanceEntry] = []


class MeetingVoteEntry(_LenientModel):
    apartment_id: int
    vote: Optional[str] = None           # 'for' | 'against' | 'abstain' | None = smazat
    response_date: Optional[str] = ""
    note: Optional[str] = ""


class MeetingVotesInput(_LenientModel):
    votes: List[MeetingVoteEntry] = []


class MeetingOverrideInput(_LenientModel):
    result: Optional[str] = None          # 'approved' | 'rejected' | None = zrušit ruční přepsání
    note: Optional[str] = ""


class MeetingCloseInput(_LenientModel):
    create_document: bool = True
    minutes_date: Optional[str] = None


class MeetingSubstituteInput(_LenientModel):
    """Svolání náhradního shromáždění za neusnášeníschopné původní (program se zkopíruje)."""
    meeting_date: Optional[str] = None    # výchozí: původní datum + svj_info.substitute_meeting_days
    meeting_time: Optional[str] = None
    location: Optional[str] = None
    title: Optional[str] = None
