import sqlite3
import os
from typing import Dict, Any, List

DB_PATH = os.environ.get("SVJ_DB_PATH") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "svj_data.db")
# Úložiště příloh (revizní zprávy, dokumenty) – vedle databáze
ARCHIVE_DIR = os.environ.get("SVJ_ARCHIVE_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "archiv")

# Automatické zálohy databáze při každém startu (ponechá se posledních BACKUP_KEEP kopií)
BACKUP_DIR = os.environ.get("SVJ_BACKUP_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "zalohy")
BACKUP_KEEP = int(os.environ.get("SVJ_BACKUP_KEEP") or 30)


def backup_db_on_startup():
    """Záloha při startu aplikace."""
    return backup_db_now()


def backup_db_now(tag: str = ""):
    """Vytvoří konzistentní kopii svj_data.db do složky zalohy/ (SQLite backup API).

    `tag` se přidá do názvu (např. „pred-vymazanim“), aby šla záloha snadno najít.
    """
    if not os.path.isfile(DB_PATH) or os.path.getsize(DB_PATH) == 0:
        return None
    from datetime import datetime
    os.makedirs(BACKUP_DIR, exist_ok=True)
    suffix = f"-{tag}" if tag else ""
    target = os.path.join(BACKUP_DIR, f"svj_data-{datetime.now():%Y%m%d-%H%M%S}{suffix}.db")
    src = sqlite3.connect(DB_PATH)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    prune_backups(BACKUP_DIR)
    return target


def prune_backups(folder: str):
    """Smaže nejstarší zálohy databáze ve složce nad limit BACKUP_KEEP."""
    backups = sorted(f for f in os.listdir(folder) if f.startswith("svj_data-") and f.endswith(".db"))
    for old in backups[:-BACKUP_KEEP] if BACKUP_KEEP > 0 else []:
        try:
            os.remove(os.path.join(folder, old))
        except OSError:
            pass


def get_db(check_same_thread: bool = True):
    conn = sqlite3.connect(DB_PATH, check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def db_dep():
    """FastAPI dependency – jedno DB připojení na request, po dokončení se vždy zavře.

    Synchronní dependency a synchronní endpoint běží ve FastAPI v (potenciálně různých)
    vláknech threadpoolu, proto se připojení otevírá s check_same_thread=False.
    Připojení se nikdy nesdílí mezi requesty – v jednom okamžiku jej používá jen jedno vlákno.
    """
    conn = get_db(check_same_thread=False)
    try:
        yield conn
    finally:
        conn.close()

def init_db():
    conn = get_db()
    cursor = conn.cursor()

    # 1. SVJ Informace
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS svj_info (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        name TEXT NOT NULL DEFAULT 'Společenství vlastníků jednotek',
        ico TEXT DEFAULT '',
        address TEXT DEFAULT '',
        bank_account TEXT DEFAULT '',
        bank_name TEXT DEFAULT '',
        chairman_name TEXT DEFAULT '',
        chairman_phone TEXT DEFAULT '',
        chairman_email TEXT DEFAULT '',
        initial_repair_fund REAL DEFAULT 0.0,
        initial_bank_balance REAL DEFAULT 0.0,
        settlement_deadline TEXT DEFAULT '30. dubna'
    )
    """)

    # 2. Byty
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS apartments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        unit_number INTEGER UNIQUE NOT NULL,
        designation TEXT NOT NULL,
        floor INTEGER DEFAULT 1,
        area_sqm REAL NOT NULL,
        persons_count INTEGER DEFAULT 1,
        owner_name TEXT NOT NULL,
        owner_email TEXT DEFAULT '',
        owner_phone TEXT DEFAULT '',
        owner_bank_account TEXT DEFAULT '',
        variable_symbol TEXT DEFAULT '',
        note TEXT DEFAULT ''
    )
    """)

    # 3. Měsíční předpisy záloh pro byty
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS prescriptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
        year INTEGER NOT NULL,
        repair_fund REAL DEFAULT 0.0,
        advance_electricity REAL DEFAULT 0.0,
        advance_water REAL DEFAULT 0.0,
        advance_maintenance REAL DEFAULT 0.0,
        advance_other REAL DEFAULT 0.0,
        UNIQUE(apartment_id, year)
    )
    """)

    # 4. Platby vlastníků
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
        year INTEGER NOT NULL,
        month INTEGER NOT NULL,
        amount REAL NOT NULL,
        payment_date TEXT NOT NULL,
        payment_type TEXT DEFAULT 'bank',
        variable_symbol TEXT DEFAULT '',
        note TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # 5. Výdaje a náklady SVJ (včetně výdajů předsedy)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS expenses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER NOT NULL,
        date TEXT NOT NULL,
        category TEXT NOT NULL,
        category_name TEXT NOT NULL,
        supplier TEXT DEFAULT '',
        invoice_number TEXT DEFAULT '',
        description TEXT NOT NULL,
        amount REAL NOT NULL,
        payer TEXT NOT NULL DEFAULT 'svj_bank',
        chairman_reimbursed INTEGER DEFAULT 0,
        reimbursement_date TEXT DEFAULT '',
        reimbursement_note TEXT DEFAULT '',
        allocation_key TEXT DEFAULT 'area_sqm',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # Prázdný záznam SVJ – údaje vyplní uživatel v Nastavení (případně z ARES).
    # Byty se zakládají v aplikaci; žádná ukázková ani napevno zadaná data se nevkládají.
    cursor.execute("INSERT OR IGNORE INTO svj_info (id) VALUES (1)")

    # Migrace sloupců pro dodavatele, zahájení plateb a další nastavení
    for col, col_def in [
        ("cadastre_territory", "TEXT DEFAULT ''"),
        ("cadastre_parcel_number", "TEXT DEFAULT ''"),
        ("cadastre_lv", "TEXT DEFAULT ''"),
        # Prázdné datum zahájení = rok zahájení se odvodí z dat (services/periods.py)
        ("operations_start_date", "TEXT DEFAULT ''"),
        ("operations_start_month", "INTEGER DEFAULT NULL"),
        ("supplier_electricity_account", "TEXT DEFAULT ''"),
        ("supplier_electricity_name", "TEXT DEFAULT ''"),
        ("supplier_water_account", "TEXT DEFAULT ''"),
        ("supplier_water_name", "TEXT DEFAULT ''"),
        ("bank_monthly_fee", "REAL DEFAULT 0.0")
    ]:
        try:
            cursor.execute(f"ALTER TABLE svj_info ADD COLUMN {col} {col_def}")
        except Exception:
            pass

    # Dodavatelé, účet SVJ a poplatek se už nedoplňují napevno – vyplňují se v Nastavení
    # (dříve se při každém startu přepisovala prázdná pole konkrétními účty).
    cursor.execute("""
    UPDATE svj_info SET
        -- Datum/měsíc zahájení se již nedoplňuje napevno (dříve '2026-03-10' / 3);
        -- chybějící datum = rok zahájení odvozen z nejstarší platby/výdaje, jinak aktuální rok
        operations_start_date = COALESCE(operations_start_date, '')
    WHERE id = 1
    """)

    for col, col_def in [
        ("cadastre_unit_number", "TEXT DEFAULT ''"),
        ("cadastre_lv", "TEXT DEFAULT ''")
    ]:
        try:
            cursor.execute(f"ALTER TABLE apartments ADD COLUMN {col} {col_def}")
        except Exception:
            pass

    conn.commit()
    run_migrations(conn)
    conn.close()


# ==========================================
# VERZOVANÉ MIGRACE (PRAGMA user_version)
# ==========================================
# Každá migrace se spustí právě jednou. Nové změny schématu přidávejte
# na konec seznamu MIGRATIONS – nikdy neměňte pořadí ani již vydané migrace.

DEFAULT_INSPECTION_TYPES = [
    # (name, interval_months, legal_basis, note, active, sort_order)
    ("Revize elektroinstalace společných prostor", 60, "ČSN 33 1500, ČSN 33 2000-6",
     "Orientačně 5 let pro běžné prostředí; ověřte u revizního technika.", 1, 10),
    ("Revize hromosvodu (LPS)", 48, "ČSN EN 62305-3",
     "Orientačně 2–4 roky podle třídy ochrany.", 1, 20),
    ("Kontrola spalinové cesty (komín)", 12, "Vyhláška č. 34/2016 Sb.",
     "Kontrola 1× ročně; čištění dle druhu paliva a výkonu.", 1, 30),
    ("Kontrola hasicích přístrojů", 12, "Vyhláška č. 246/2001 Sb.",
     "Periodická kontrola 1× ročně.", 1, 40),
    ("Revize plynového zařízení", 36, "NV č. 191/2022 Sb.",
     "Revize 1× za 3 roky. Aktivujte, pokud je v domě společné plynové zařízení.", 0, 50),
    ("Kontrola těsnosti plynového zařízení", 12, "NV č. 191/2022 Sb.",
     "Kontrola 1× ročně. Aktivujte, pokud je v domě plyn.", 0, 60),
    ("Kontrola kotle na pevná paliva", 36, "Zákon č. 201/2012 Sb.",
     "Kotle 10–300 kW 1× za 3 roky. Aktivujte dle potřeby.", 0, 70),
    ("Výtah – odborná prohlídka", 3, "ČSN 27 4002",
     "Aktivujte, pokud má dům výtah.", 0, 80),
    ("Výtah – odborná zkouška", 36, "ČSN 27 4002",
     "Aktivujte, pokud má dům výtah.", 0, 90),
]


def _migration_1_inspections(cur):
    """Modul Revize & Termíny + obecné přílohy (soubory)."""
    cur.execute("""
    CREATE TABLE IF NOT EXISTS inspection_types (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        interval_months INTEGER NOT NULL DEFAULT 12,
        legal_basis TEXT DEFAULT '',
        note TEXT DEFAULT '',
        active INTEGER NOT NULL DEFAULT 1,
        sort_order INTEGER DEFAULT 100
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS inspections (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        type_id INTEGER NOT NULL REFERENCES inspection_types(id) ON DELETE RESTRICT,
        date_performed TEXT NOT NULL,
        technician TEXT DEFAULT '',
        report_number TEXT DEFAULT '',
        result TEXT NOT NULL DEFAULT 'ok',
        defects TEXT DEFAULT '',
        defects_deadline TEXT DEFAULT '',
        defects_resolved INTEGER DEFAULT 0,
        defects_resolved_date TEXT DEFAULT '',
        next_due_override TEXT DEFAULT '',
        expense_id INTEGER REFERENCES expenses(id) ON DELETE SET NULL,
        note TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS attachments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        entity_type TEXT NOT NULL,
        entity_id INTEGER NOT NULL,
        filename TEXT NOT NULL,
        stored_name TEXT NOT NULL,
        mime_type TEXT DEFAULT 'application/octet-stream',
        size_bytes INTEGER DEFAULT 0,
        uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_attachments_entity ON attachments(entity_type, entity_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_inspections_type ON inspections(type_id, date_performed)")
    cur.execute("SELECT COUNT(*) FROM inspection_types")
    if cur.fetchone()[0] == 0:
        cur.executemany("""
        INSERT INTO inspection_types (name, interval_months, legal_basis, note, active, sort_order)
        VALUES (?, ?, ?, ?, ?, ?)
        """, DEFAULT_INSPECTION_TYPES)


def _migration_2_accounting(cur):
    """Modul Automatické účetnictví (ruční interní doklady pro mikro účetní jednotku SVJ)."""
    cur.execute("""
    CREATE TABLE IF NOT EXISTS accounting_manual_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER NOT NULL,
        date TEXT NOT NULL,
        doc_number TEXT DEFAULT '',
        description TEXT NOT NULL,
        debit_account TEXT NOT NULL,
        credit_account TEXT NOT NULL,
        amount REAL NOT NULL,
        note TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_acc_manual_year ON accounting_manual_entries(year, date)")


def _migration_3_ignored_months(cur):
    """Možnost ignorovat vybraný měsíc u konkrétního bytu (nulový předpis i platba, bez dluhu)."""
    cur.execute("""
    CREATE TABLE IF NOT EXISTS payment_ignored_months (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        apartment_id INTEGER NOT NULL,
        year INTEGER NOT NULL,
        month INTEGER NOT NULL,
        note TEXT DEFAULT '',
        UNIQUE(apartment_id, year, month),
        FOREIGN KEY (apartment_id) REFERENCES apartments(id) ON DELETE CASCADE
    )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_ignored_months_year ON payment_ignored_months(year, apartment_id)")


def _migration_4_normalize_expense_categories(cur):
    """Normalizace kategorií nákladů pro přesné a přímé určení syntetického účtu (315, 501, 511, 518, 549)."""
    rows = cur.execute("SELECT id, category, category_name, description FROM expenses").fetchall()
    for r in rows:
        exp_id, cat, cat_name, desc_raw = r[0], (r[1] or "").strip().lower(), (r[2] or ""), (r[3] or "")
        if cat in ("other", "repairs", ""):
            desc = (desc_raw + " " + cat_name).lower()
            if any(k in desc for k in ["vedení účtu", "komerční banka", "poplat"]):
                new_cat, new_name = "bank_fee", "Bankovní poplatky"
            elif any(k in desc for k in ["pojišt", "pojist"]):
                new_cat, new_name = "insurance", "Pojištění bytového domu"
            elif any(k in desc for k in ["reviz", "posudek", "průkaz", "prukaz", "komin", "hasič"]):
                new_cat, new_name = "inspection", "Revize a zákonné kontroly"
            elif any(k in desc for k in ["kontejner", "úklid", "uklid", "správa", "sprava"]):
                new_cat, new_name = "services", "Ostatní služby (posudky, úklid, správa)"
            elif any(k in desc for k in ["nákup", "nakup", "nářadí", "naradi", "písek", "pisek", "kabel", "tabulka", "hydrant", "žárovk", "sůl", "čistic"]):
                new_cat, new_name = "material", "Spotřeba materiálu a drobného vybavení"
            else:
                new_cat, new_name = "repair_maintenance", "Opravy a udržování společných částí"
            cur.execute(
                "UPDATE expenses SET category = ?, category_name = ? WHERE id = ?",
                (new_cat, new_name, exp_id)
            )


def _migration_5_residents_and_documents(cur):
    """Evidence osob žijících v bytech (apartment_residents) a Dokumentace domu a schůzí (house_documents)."""
    cur.execute("""
    CREATE TABLE IF NOT EXISTS apartment_residents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
        full_name TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'owner',
        phone TEXT DEFAULT '',
        email TEXT DEFAULT '',
        birth_year INTEGER DEFAULT NULL,
        counts_for_services INTEGER NOT NULL DEFAULT 1,
        note TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_residents_apt ON apartment_residents(apartment_id)")

    # Předvyplnit vlastníky jako výchozí osoby v bytech, pokud je tabulka prázdná
    existing_cnt = cur.execute("SELECT COUNT(*) FROM apartment_residents").fetchone()[0]
    if existing_cnt == 0:
        apts = cur.execute("SELECT id, owner_name, owner_phone, owner_email, note FROM apartments ORDER BY unit_number ASC").fetchall()
        for a in apts:
            apt_id, o_name, o_phone, o_email, o_note = a[0], (a[1] or "").strip(), (a[2] or "").strip(), (a[3] or "").strip(), (a[4] or "").strip()
            if o_name:
                cur.execute("""
                    INSERT INTO apartment_residents (apartment_id, full_name, role, phone, email, counts_for_services, note)
                    VALUES (?, ?, 'owner', ?, ?, 1, ?)
                """, (apt_id, o_name, o_phone, o_email, o_note))

    cur.execute("""
    CREATE TABLE IF NOT EXISTS house_documents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'meetings',
        doc_date TEXT NOT NULL,
        doc_number TEXT DEFAULT '',
        apartment_id INTEGER DEFAULT NULL REFERENCES apartments(id) ON DELETE SET NULL,
        meeting_location TEXT DEFAULT '',
        meeting_attendees TEXT DEFAULT '',
        meeting_agenda TEXT DEFAULT '',
        meeting_resolution TEXT DEFAULT '',
        valid_until TEXT DEFAULT '',
        important INTEGER NOT NULL DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_house_docs_date ON house_documents(doc_date DESC, id DESC)")


def _migration_bank_match_rules(cur):
    """Pravidla párování bankovních pohybů (bank_match_rules) + výchozí pravidla odvozená z dat.
    Implementace je v services/bank_rules.py (lazy import kvůli cyklickým importům)."""
    from services.bank_rules import migrate_bank_rules
    migrate_bank_rules(cur)


def _migration_finance_logic(cur):
    """Výpočetní logika (fáze „finance“):
    - svj_info.surplus_handling ('refund' | 'carry_over') a surplus_resolution_ref (zák. č. 67/2013 Sb.),
    - apartment_residents.valid_from / valid_to (osoboměsíce pro klíč 'persons'),
    - prescriptions.valid_from_month + unikátnost (apartment_id, year, valid_from_month)
      – přestavba tabulky se zachováním id (vše v jedné transakci),
    - zaokrouhlení uložených částek na haléře.
    Migrace je idempotentní (kontroluje existenci sloupců)."""
    conn = cur.connection
    if not conn.in_transaction:
        cur.execute("BEGIN")

    def cols(table):
        return [r[1] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()]

    svj_cols = cols("svj_info")
    if "surplus_handling" not in svj_cols:
        cur.execute("ALTER TABLE svj_info ADD COLUMN surplus_handling TEXT DEFAULT 'refund'")
    if "surplus_resolution_ref" not in svj_cols:
        cur.execute("ALTER TABLE svj_info ADD COLUMN surplus_resolution_ref TEXT DEFAULT ''")
    cur.execute("UPDATE svj_info SET surplus_handling = 'refund' WHERE surplus_handling IS NULL OR surplus_handling NOT IN ('refund', 'carry_over')")

    res_cols = cols("apartment_residents")
    if "valid_from" not in res_cols:
        cur.execute("ALTER TABLE apartment_residents ADD COLUMN valid_from TEXT DEFAULT ''")
    if "valid_to" not in res_cols:
        cur.execute("ALTER TABLE apartment_residents ADD COLUMN valid_to TEXT DEFAULT ''")

    if "valid_from_month" not in cols("prescriptions"):
        cur.execute("DROP TABLE IF EXISTS prescriptions_new")
        cur.execute("""
        CREATE TABLE prescriptions_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
            year INTEGER NOT NULL,
            repair_fund REAL DEFAULT 0.0,
            advance_electricity REAL DEFAULT 0.0,
            advance_water REAL DEFAULT 0.0,
            advance_maintenance REAL DEFAULT 0.0,
            advance_other REAL DEFAULT 0.0,
            valid_from_month INTEGER NOT NULL DEFAULT 1 CHECK (valid_from_month BETWEEN 1 AND 12),
            UNIQUE(apartment_id, year, valid_from_month)
        )
        """)
        cur.execute("""
        INSERT INTO prescriptions_new (id, apartment_id, year, repair_fund, advance_electricity,
                                       advance_water, advance_maintenance, advance_other, valid_from_month)
        SELECT id, apartment_id, year, repair_fund, advance_electricity,
               advance_water, advance_maintenance, advance_other, 1
        FROM prescriptions
        """)
        cur.execute("DROP TABLE prescriptions")
        cur.execute("ALTER TABLE prescriptions_new RENAME TO prescriptions")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_prescriptions_year ON prescriptions(year, apartment_id, valid_from_month)")

    # Haléřové zbytky – uložené částky zaokrouhlit na 2 desetinná místa
    for table, fields in (
        ("payments", ("amount",)),
        ("expenses", ("amount",)),
        ("accounting_manual_entries", ("amount",)),
        ("prescriptions", ("repair_fund", "advance_electricity", "advance_water", "advance_maintenance", "advance_other")),
    ):
        for f in fields:
            cur.execute(f"UPDATE {table} SET {f} = ROUND({f}, 2) WHERE {f} IS NOT NULL AND {f} <> ROUND({f}, 2)")


def _migration_debts(cur):
    """Dlužníci a upomínky:
    - svj_info.payment_due_day = den splatnosti měsíčního předpisu (výchozí 20.),
    - debt_reminders = evidence odeslaných upomínek.
    Idempotentní (kontroluje existenci sloupce / tabulky)."""
    svj_cols = [r[1] for r in cur.execute("PRAGMA table_info(svj_info)").fetchall()]
    if "payment_due_day" not in svj_cols:
        cur.execute("ALTER TABLE svj_info ADD COLUMN payment_due_day INTEGER DEFAULT 20")
    cur.execute("UPDATE svj_info SET payment_due_day = 20 WHERE payment_due_day IS NULL OR payment_due_day NOT BETWEEN 1 AND 31")
    cur.execute("""
    CREATE TABLE IF NOT EXISTS debt_reminders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
        date TEXT NOT NULL,
        amount REAL NOT NULL DEFAULT 0.0,
        method TEXT NOT NULL DEFAULT 'print',
        note TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_debt_reminders_apt ON debt_reminders(apartment_id, date DESC)")


def _migration_settlement_deliveries(cur):
    """Evidence doručení ročního vyúčtování vlastníkům (zák. č. 67/2013 Sb. – od doručení běží lhůty).
    Jeden záznam na byt a rok. Idempotentní (CREATE TABLE IF NOT EXISTS)."""
    cur.execute("""
    CREATE TABLE IF NOT EXISTS settlement_deliveries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
        year INTEGER NOT NULL,
        delivered_date TEXT NOT NULL,
        method TEXT NOT NULL DEFAULT 'osobne'
            CHECK (method IN ('osobne', 'email', 'posta', 'datova_schranka')),
        note TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(apartment_id, year)
    )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_settlement_deliveries_year ON settlement_deliveries(year, apartment_id)")


def _migration_meetings(cur):
    """Shromáždění vlastníků a rozhodování per rollam:
    - svj_info.meeting_invitation_days (pozvánka nejméně X dní předem, výchozí 15)
      a meeting_minutes_days (zápis do X dní, výchozí 30) – stanovy mohou určit jinak,
    - meetings, meeting_items (závazný kontrakt schématu – čte i kalendář povinností),
    - meeting_attendance (prezenční listina), meeting_votes (hlasy / odpovědi per rollam).
    Idempotentní (CREATE TABLE IF NOT EXISTS, kontrola sloupců)."""
    svj_cols = [r[1] for r in cur.execute("PRAGMA table_info(svj_info)").fetchall()]
    if "meeting_invitation_days" not in svj_cols:
        cur.execute("ALTER TABLE svj_info ADD COLUMN meeting_invitation_days INTEGER DEFAULT 15")
    if "meeting_minutes_days" not in svj_cols:
        cur.execute("ALTER TABLE svj_info ADD COLUMN meeting_minutes_days INTEGER DEFAULT 30")
    cur.execute("UPDATE svj_info SET meeting_invitation_days = 15 WHERE meeting_invitation_days IS NULL OR meeting_invitation_days < 0")
    cur.execute("UPDATE svj_info SET meeting_minutes_days = 30 WHERE meeting_minutes_days IS NULL OR meeting_minutes_days < 0")
    cur.execute("""
    CREATE TABLE IF NOT EXISTS meetings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL DEFAULT 'assembly' CHECK (kind IN ('assembly', 'per_rollam')),
        title TEXT NOT NULL DEFAULT '',
        meeting_date TEXT NOT NULL,
        meeting_time TEXT DEFAULT '',
        location TEXT DEFAULT '',
        invitation_sent_date TEXT DEFAULT '',
        minutes_date TEXT DEFAULT '',
        chair_name TEXT DEFAULT '',
        recorder_name TEXT DEFAULT '',
        status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'held', 'closed')),
        house_document_id INTEGER DEFAULT NULL REFERENCES house_documents(id) ON DELETE SET NULL,
        note TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_meetings_date ON meetings(meeting_date DESC, id DESC)")
    cur.execute("""
    CREATE TABLE IF NOT EXISTS meeting_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
        order_no INTEGER NOT NULL DEFAULT 1,
        title TEXT NOT NULL DEFAULT '',
        proposal TEXT DEFAULT '',
        resolution_text TEXT DEFAULT '',
        majority_type TEXT NOT NULL DEFAULT 'simple_present',
        result TEXT NOT NULL DEFAULT 'pending' CHECK (result IN ('approved', 'rejected', 'pending')),
        resolution_type TEXT NOT NULL DEFAULT 'general',
        resolution_year INTEGER DEFAULT NULL,
        result_override INTEGER NOT NULL DEFAULT 0,
        override_note TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_meeting_items_meeting ON meeting_items(meeting_id, order_no)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_meeting_items_resolution ON meeting_items(resolution_type, result, resolution_year)")
    cur.execute("""
    CREATE TABLE IF NOT EXISTS meeting_attendance (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
        apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
        present INTEGER NOT NULL DEFAULT 0,
        representation TEXT NOT NULL DEFAULT 'personal' CHECK (representation IN ('personal', 'proxy')),
        attendee_name TEXT DEFAULT '',
        proxy_name TEXT DEFAULT '',
        proxy_document INTEGER NOT NULL DEFAULT 0,
        vote_weight REAL DEFAULT NULL,
        note TEXT DEFAULT '',
        UNIQUE(meeting_id, apartment_id)
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS meeting_votes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        item_id INTEGER NOT NULL REFERENCES meeting_items(id) ON DELETE CASCADE,
        apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
        vote TEXT NOT NULL CHECK (vote IN ('for', 'against', 'abstain')),
        response_date TEXT DEFAULT '',
        note TEXT DEFAULT '',
        UNIQUE(item_id, apartment_id)
    )
    """)


def _migration_obligations(cur):
    """Kalendář povinností: ruční stav vestavěných povinností (obligation_status)
    a vlastní termíny uživatele (obligation_custom). Implementace je v services/obligations.py
    (lazy import kvůli cyklickým importům). Idempotentní (CREATE TABLE IF NOT EXISTS)."""
    from services.obligations import ensure_tables
    ensure_tables(cur)


def _migration_meetings_founding_kind(cur):
    """Povolit druh shromáždění 'founding' (ustavující shromáždění při založení SVJ).

    SQLite neumí změnit CHECK, proto se tabulka `meetings` přestaví (12krokový postup ze
    SQLite dokumentace). Cizí klíče se dočasně vypnou, aby DROP nesmazal kaskádou body,
    prezenci a hlasy navázané na shromáždění.
    """
    import re
    conn = cur.connection
    row = cur.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='meetings'").fetchone()
    if not row or "'founding'" in row[0]:
        return
    old_check = "CHECK (kind IN ('assembly', 'per_rollam'))"
    if old_check not in row[0]:
        raise RuntimeError("Neočekávané schéma tabulky meetings – migraci nelze bezpečně provést")
    new_sql = row[0].replace(old_check, "CHECK (kind IN ('assembly', 'founding', 'per_rollam'))")
    new_sql = re.sub(r"^CREATE TABLE\s+(IF NOT EXISTS\s+)?\"?meetings\"?", "CREATE TABLE meetings_new", new_sql, count=1)
    indexes = [r[0] for r in cur.execute(
        "SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name='meetings' AND sql IS NOT NULL").fetchall()]

    conn.commit()
    cur.execute("PRAGMA foreign_keys = OFF")
    try:
        cur.execute("BEGIN")
        cur.execute(new_sql)
        cur.execute("INSERT INTO meetings_new SELECT * FROM meetings")
        cur.execute("DROP TABLE meetings")
        cur.execute("ALTER TABLE meetings_new RENAME TO meetings")
        for idx_sql in indexes:
            cur.execute(idx_sql)
        problems = cur.execute("PRAGMA foreign_key_check").fetchall()
        if problems:
            raise RuntimeError(f"Kontrola cizích klíčů po přestavbě meetings selhala: {problems[:3]}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.execute("PRAGMA foreign_keys = ON")


def _migration_bylaws_chairman(cur):
    """Povinnosti ze stanov SVJ: svj_info.chairman_term_start (začátek funkčního
    období předsedy, RRRR-MM-DD, '' = nevyplněno), chairman_term_years (délka období, výchozí 5)
    a chairman_spending_limit (limit samostatného rozhodování předsedy, výchozí 50 000 Kč).
    Idempotentní (kontrola sloupců)."""
    cols = [r[1] for r in cur.execute("PRAGMA table_info(svj_info)").fetchall()]
    if "chairman_term_start" not in cols:
        cur.execute("ALTER TABLE svj_info ADD COLUMN chairman_term_start TEXT DEFAULT ''")
    if "chairman_term_years" not in cols:
        cur.execute("ALTER TABLE svj_info ADD COLUMN chairman_term_years INTEGER DEFAULT 5")
    if "chairman_spending_limit" not in cols:
        cur.execute("ALTER TABLE svj_info ADD COLUMN chairman_spending_limit REAL DEFAULT 50000")
    cur.execute("UPDATE svj_info SET chairman_term_start = '' WHERE chairman_term_start IS NULL")
    cur.execute("UPDATE svj_info SET chairman_term_years = 5 WHERE chairman_term_years IS NULL OR chairman_term_years < 1")
    cur.execute("UPDATE svj_info SET chairman_spending_limit = 50000 WHERE chairman_spending_limit IS NULL OR chairman_spending_limit < 0")


def _migration_meetings_bylaws(cur):
    """Shromáždění podle stanov SVJ (náhradní shromáždění, per rollam):
    - svj_info.substitute_meeting_days (náhradní shromáždění konat do X dní od původního, výchozí 15),
      substitute_quorum_percent (usnášeníschopnost náhradního shromáždění – alespoň X % všech hlasů,
      výchozí 51) a per_rollam_response_days (lhůta pro vyjádření per rollam, výchozí 15),
    - meetings.substitute_for_id = původní shromáždění, které nebylo usnášeníschopné.
    Sloupec se přidává přes ALTER TABLE ADD COLUMN (bez přestavby tabulky), takže body, prezence
    a hlasy navázané na shromáždění zůstanou nedotčené. Idempotentní (kontrola sloupců)."""
    svj_cols = [r[1] for r in cur.execute("PRAGMA table_info(svj_info)").fetchall()]
    if "substitute_meeting_days" not in svj_cols:
        cur.execute("ALTER TABLE svj_info ADD COLUMN substitute_meeting_days INTEGER DEFAULT 15")
    if "substitute_quorum_percent" not in svj_cols:
        cur.execute("ALTER TABLE svj_info ADD COLUMN substitute_quorum_percent REAL DEFAULT 51")
    if "per_rollam_response_days" not in svj_cols:
        cur.execute("ALTER TABLE svj_info ADD COLUMN per_rollam_response_days INTEGER DEFAULT 15")
    cur.execute("UPDATE svj_info SET substitute_meeting_days = 15 WHERE substitute_meeting_days IS NULL OR substitute_meeting_days < 0")
    cur.execute("UPDATE svj_info SET substitute_quorum_percent = 51 WHERE substitute_quorum_percent IS NULL OR substitute_quorum_percent <= 0 OR substitute_quorum_percent > 100")
    cur.execute("UPDATE svj_info SET per_rollam_response_days = 15 WHERE per_rollam_response_days IS NULL OR per_rollam_response_days < 0")
    meeting_cols = [r[1] for r in cur.execute("PRAGMA table_info(meetings)").fetchall()]
    if meeting_cols and "substitute_for_id" not in meeting_cols:
        cur.execute("ALTER TABLE meetings ADD COLUMN substitute_for_id INTEGER DEFAULT NULL "
                    "REFERENCES meetings(id) ON DELETE SET NULL")
    if meeting_cols:
        cur.execute("CREATE INDEX IF NOT EXISTS idx_meetings_substitute ON meetings(substitute_for_id)")


def _migration_settlement_payments(cur):
    """payments.settlement_year = rok vyúčtování služeb, jehož nedoplatek platba hradí
    (NULL = běžná platba měsíčního předpisu). Idempotentní."""
    if "settlement_year" not in [r[1] for r in cur.execute("PRAGMA table_info(payments)").fetchall()]:
        cur.execute("ALTER TABLE payments ADD COLUMN settlement_year INTEGER DEFAULT NULL")


def _migration_backup_second_dir(cur):
    """svj_info.backup_second_dir = složka na jiném disku / v cloudu pro druhou kopii záloh ('' = nenastaveno)."""
    if "backup_second_dir" not in [r[1] for r in cur.execute("PRAGMA table_info(svj_info)").fetchall()]:
        cur.execute("ALTER TABLE svj_info ADD COLUMN backup_second_dir TEXT DEFAULT ''")


def _migration_chairman_transfers(cur):
    """Přeplatek proplacení předsedovi a jeho vratka (services/chairman.py):
    accounting_manual_entries.kind ('' = běžný doklad) a expense_id (proplacený výdaj),
    svj_info.chairman_bank_account = účet(y) předsedy pro rozpoznání převodů při importu. Idempotentní."""
    cols = [r[1] for r in cur.execute("PRAGMA table_info(accounting_manual_entries)").fetchall()]
    if "kind" not in cols:
        cur.execute("ALTER TABLE accounting_manual_entries ADD COLUMN kind TEXT DEFAULT ''")
    if "expense_id" not in cols:
        cur.execute("ALTER TABLE accounting_manual_entries ADD COLUMN expense_id INTEGER DEFAULT NULL")
    if "chairman_bank_account" not in [r[1] for r in cur.execute("PRAGMA table_info(svj_info)").fetchall()]:
        cur.execute("ALTER TABLE svj_info ADD COLUMN chairman_bank_account TEXT DEFAULT ''")


def _migration_any_svj(cur):
    """Údaje, ve kterých se SVJ liší:
    - apartments.ownership_share = podíl z prohlášení vlastníka ('653/10000' nebo '6,53 %', '' = podle plochy),
    - svj_info.statutory_body = 'chairman' (předseda společenství) | 'committee' (výbor).
    Rozběhnuté SVJ si ponechá dosavadní označení (výbor) i limit výdajů předsedy; nové začíná s předsedou
    a bez limitu, protože ten závisí na jeho stanovách."""
    if "ownership_share" not in [r[1] for r in cur.execute("PRAGMA table_info(apartments)").fetchall()]:
        cur.execute("ALTER TABLE apartments ADD COLUMN ownership_share TEXT DEFAULT ''")
    if "statutory_body" not in [r[1] for r in cur.execute("PRAGMA table_info(svj_info)").fetchall()]:
        cur.execute("ALTER TABLE svj_info ADD COLUMN statutory_body TEXT DEFAULT 'chairman'")
        if cur.execute("SELECT 1 FROM apartments LIMIT 1").fetchone():
            cur.execute("UPDATE svj_info SET statutory_body = 'committee'")
        else:
            cur.execute("UPDATE svj_info SET chairman_spending_limit = 0")


MIGRATIONS = [
    _migration_1_inspections,
    _migration_2_accounting,
    _migration_3_ignored_months,
    _migration_4_normalize_expense_categories,
    _migration_5_residents_and_documents,
    _migration_bank_match_rules,
    _migration_finance_logic,
    _migration_debts,
    _migration_settlement_deliveries,
    _migration_meetings,
    _migration_obligations,
    _migration_meetings_founding_kind,
    _migration_bylaws_chairman,
    _migration_meetings_bylaws,
    _migration_settlement_payments,
    _migration_backup_second_dir,
    _migration_chairman_transfers,
    _migration_any_svj,
]


def run_migrations(conn):
    cur = conn.cursor()
    current = cur.execute("PRAGMA user_version").fetchone()[0]
    for version, migration in enumerate(MIGRATIONS, start=1):
        if version <= current:
            continue
        try:
            migration(cur)
            cur.execute(f"PRAGMA user_version = {version}")
            conn.commit()
        except Exception:
            conn.rollback()
            raise

def dict_from_row(row):
    return dict(row) if row else None
