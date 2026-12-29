import React, { useState } from 'react';
import { Plus } from 'lucide-react';
import {
  getAccounting,
  createManualAccountingEntry,
  deleteManualAccountingEntry,
  convertAccountingEntry,
  deletePayment,
  setIgnoreMonth,
  deleteExpense
} from '../api';
import { toast } from '../ui/toast';
import { confirm } from '../ui/ConfirmDialog';
import { useApi, invalidate } from '../lib/useApi';
import { saveTextFile } from '../lib/desktop';
import { MONTH_NAMES_CS, EXPENSE_CATEGORIES, SOURCE_BADGES } from './accounting/constants';
import AccountingHeader from './accounting/AccountingHeader';
import AccountingChecks from './accounting/AccountingChecks';
import StatementsTab from './accounting/StatementsTab';
import LedgerTab from './accounting/LedgerTab';
import JournalTab from './accounting/JournalTab';
import EditCaseModal from './accounting/EditCaseModal';
import ManualEntryModal from './accounting/ManualEntryModal';
import PrintPreview from './accounting/PrintPreview';

export default function AccountingView({ currentYear = new Date().getFullYear() }) {
  const [year, setYear] = useState(currentYear);
  const [periodMode, setPeriodMode] = useState('to_date'); // 'to_date' | 'full_year'
  const [subTab, setSubTab] = useState('statements'); // 'statements' | 'ledger' | 'journal'

  // Filtry pro účetní deník
  const [accountFilter, setAccountFilter] = useState('all');
  const [sourceFilter, setSourceFilter] = useState('all');
  const [searchQuery, setSearchQuery] = useState('');

  // Tiskový náhled účetní závěrky ('all' | 'bs' | 'is' | 'annex' | null)
  const [printMode, setPrintMode] = useState(null);

  // Formulář pro ruční interní doklad
  const [showManualModal, setShowManualModal] = useState(false);
  const [manualForm, setManualForm] = useState({
    date: new Date().toISOString().slice(0, 10),
    doc_number: '',
    description: '',
    debit_account: '518',
    credit_account: '221',
    amount: '',
    note: ''
  });
  const [savingManual, setSavingManual] = useState(false);

  // Modal pro úpravu libovolného účetního případu po kliknutí v deníku
  const [editCaseModal, setEditCaseModal] = useState(null);
  const [savingCase, setSavingCase] = useState(false);

  const { data: loaded, loading, error: loadError, reload } = useApi(
    `accounting/${year}/${periodMode}`,
    () => getAccounting(year, periodMode),
    [year, periodMode],
    { keepPreviousData: true }
  );
  const data = loaded ?? null;
  const error = loadError ? loadError.message : null;

  // Po zápisu přenačíst účetnictví (a počkat na něj) + zneplatnit navázaná data ostatních pohledů
  const loadAccounting = async () => {
    invalidate('payments', 'expenses', 'settlement', 'dashboard');
    await reload().catch(() => {});
  };

  const handleCreateManual = async (e) => {
    e.preventDefault();
    if (!manualForm.description || !manualForm.amount) return;
    try {
      setSavingManual(true);
      await createManualAccountingEntry({
        year,
        date: manualForm.date,
        doc_number: manualForm.doc_number,
        description: manualForm.description,
        debit_account: manualForm.debit_account,
        credit_account: manualForm.credit_account,
        amount: parseFloat(manualForm.amount),
        note: manualForm.note
      });
      setShowManualModal(false);
      setManualForm({
        date: `${year}-12-31`,
        doc_number: '',
        description: '',
        debit_account: '518',
        credit_account: '221',
        amount: '',
        note: ''
      });
      await loadAccounting();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setSavingManual(false);
    }
  };

  const handleDeleteManual = async (id) => {
    if (!(await confirm({ title: 'Smazat ruční doklad', message: 'Opravdu smazat tento ruční interní doklad?', confirmLabel: 'Smazat', danger: true }))) return;
    try {
      await deleteManualAccountingEntry(id);
      setEditCaseModal(null);
      await loadAccounting();
    } catch (err) {
      toast.error(err.message);
    }
  };

  const openEditJournalEntry = (j) => {
    const meta = j.edit_meta || {};
    const originType = meta.type || 'info';
    const originId = meta.id || j.source_id || null;

    // Určení výchozí kategorie nákladu přesně podle syntetického účtu
    let initialCat = meta.category || 'repair_maintenance';
    if (!EXPENSE_CATEGORIES.some((c) => c.code === initialCat)) {
      const acc = meta.classified_account || j.debit_account || '511';
      if (acc === '501') initialCat = 'material';
      else if (acc === '518') initialCat = 'services';
      else if (acc === '549') initialCat = 'bank_fee';
      else if (acc === '314' || acc === '315') initialCat = 'electricity';
      else initialCat = 'repair_maintenance';
    }

    const rawAmt = Number(meta.amount ?? j.amount ?? 0);
    const defaultAptId = meta.apartment_id || j.apartment_id || (data?.apartments?.[0]?.id ?? 1);
    const dtMonth = j.date ? parseInt(j.date.slice(5, 7), 10) || 3 : 3;

    setEditCaseModal({
      entry: j,
      originType,
      originId,
      type: originType === ' settlement' ? 'info' : originType,
      form: {
        id: originId,
        year: meta.year || year,
        date: meta.payment_date || meta.date || meta.operations_start_date || j.date,
        payment_date: meta.payment_date || meta.date || j.date,
        apartment_id: defaultAptId,
        unit_number: meta.unit_number || j.unit_number || defaultAptId,
        owner_name: meta.owner_name || '',
        month: meta.month || dtMonth,
        amount: Math.abs(rawAmt),
        monthly_amount: meta.monthly_amount ?? Math.abs(rawAmt),
        payment_type: meta.payment_type || 'bank',
        variable_symbol: meta.variable_symbol || '',
        note: meta.note || j.note || '',
        category: initialCat,
        category_name: meta.category_name || '',
        supplier: meta.supplier || '',
        invoice_number: meta.invoice_number || '',
        description: meta.description || meta.note || j.description || '',
        is_income: originType === 'expense' ? rawAmt < 0 : false,
        payer: meta.payer || 'svj_bank',
        chairman_reimbursed: meta.chairman_reimbursed ? 1 : 0,
        reimbursement_date: meta.reimbursement_date || j.date,
        reimbursement_note: meta.reimbursement_note || '',
        allocation_key: meta.allocation_key || '',
        doc_number: meta.doc_number || j.doc_number || '',
        debit_account: meta.debit_account || j.debit_account || '518',
        credit_account: meta.credit_account || j.credit_account || '221',
        initial_bank_balance: meta.initial_bank_balance ?? Math.abs(rawAmt),
        initial_repair_fund: meta.initial_repair_fund ?? Math.abs(rawAmt),
        operations_start_date: meta.operations_start_date || j.date
      }
    });
  };


  const handleSaveCase = async (e) => {
    e.preventDefault();
    if (!editCaseModal) return;
    const { originType, originId, type, form } = editCaseModal;
    try {
      setSavingCase(true);
      const catObj = EXPENSE_CATEGORIES.find((c) => c.code === form.category);
      await convertAccountingEntry({
        origin_type: originType,
        origin_id: originId,
        target_type: type,
        year: Number(form.year || year),
        date: type === 'payment' ? form.payment_date : form.date,
        amount: parseFloat(form.amount) || 0,
        description: form.description || form.note || '',
        note: form.note || form.description || '',
        apartment_id: Number(form.apartment_id || 1),
        month: Number(form.month || 3),
        payment_type: form.payment_type || 'bank',
        variable_symbol: form.variable_symbol || '',
        monthly_amount: parseFloat(form.monthly_amount ?? form.amount) || 0,
        category: form.category || 'repair_maintenance',
        category_name: catObj ? catObj.shortName : (form.category_name || ''),
        supplier: form.supplier || '',
        invoice_number: form.invoice_number || '',
        is_income: Boolean(form.is_income),
        payer: form.payer || 'svj_bank',
        chairman_reimbursed: Number(form.chairman_reimbursed || 0),
        reimbursement_date: form.reimbursement_date || form.date,
        reimbursement_note: form.reimbursement_note || '',
        allocation_key: form.allocation_key || ''  /* '' = výchozí klíč druhu nákladu */,
        doc_number: form.doc_number || '',
        debit_account: form.debit_account || '518',
        credit_account: form.credit_account || '221',
        initial_bank_balance: parseFloat(form.initial_bank_balance ?? form.amount) || 0,
        initial_repair_fund: parseFloat(form.initial_repair_fund ?? form.amount) || 0,
        operations_start_date: form.operations_start_date || form.date
      });
      setEditCaseModal(null);
      await loadAccounting();
    } catch (err) {
      toast.error(`Chyba při ukládání: ${err.message}`);
    } finally {
      setSavingCase(false);
    }
  };

  const handleDeleteCase = async () => {
    if (!editCaseModal) return;
    const { originType, originId } = editCaseModal;
    try {
      setSavingCase(true);
      if (originType === 'payment') {
        if (!(await confirm({ title: 'Smazat platbu', message: 'Opravdu chcete smazat tuto platbu vlastníka?', confirmLabel: 'Smazat', danger: true }))) return;
        await deletePayment(originId);
      } else if (originType === 'expense') {
        if (!(await confirm({ title: 'Smazat náklad / výdaj', message: 'Opravdu chcete smazat tento náklad / výdaj (vč. souvisejícího čerpání fondu 955)?', confirmLabel: 'Smazat', danger: true }))) return;
        await deleteExpense(originId);
      } else if (originType === 'manual') {
        if (!(await confirm({ title: 'Smazat ruční doklad', message: 'Opravdu chcete smazat tento ruční interní doklad?', confirmLabel: 'Smazat', danger: true }))) return;
        await deleteManualAccountingEntry(originId);
      }
      setEditCaseModal(null);
      await loadAccounting();
    } catch (err) {
      toast.error(`Chyba při mazání: ${err.message}`);
    } finally {
      setSavingCase(false);
    }
  };

  const handleIgnorePrescriptionMonth = async () => {
    if (!editCaseModal) return;
    const { form } = editCaseModal;
    const aptId = Number(form.apartment_id);
    const m = Number(form.month);
    const yr = Number(form.year || year);
    if (!(await confirm({ title: 'Ignorovat měsíc', message: `Opravdu chcete ignorovat měsíc ${MONTH_NAMES_CS[m]} ${yr} u Bytu č. ${form.unit_number || aptId}?\n\nNebude vytvořen žádný předpis (závazek 311/955) a případná platba v tomto měsíci bude odstraněna.`, confirmLabel: 'Ignorovat měsíc', danger: true }))) return;
    try {
      setSavingCase(true);
      await setIgnoreMonth({
        apartment_id: aptId,
        year: yr,
        month: m,
        ignored: true,
        note: 'Ignorováno z účetního deníku',
        delete_existing_payments: true
      });
      setEditCaseModal(null);
      await loadAccounting();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    } finally {
      setSavingCase(false);
    }
  };

  const handleExportCsv = () => {
    if (!data?.journal) return;
    const headers = [
      'Pořadí',
      'Datum',
      'Číslo dokladu',
      'Text účetního případu',
      'Účet MD',
      'Název MD',
      'Účet D',
      'Název D',
      'Částka (Kč)',
      'Typ operace',
      'Byt'
    ];
    const rows = data.journal.map((j) => [
      j.row_number,
      j.date,
      `"${(j.doc_number || '').replace(/"/g, '""')}"`,
      `"${(j.description || '').replace(/"/g, '""')}"`,
      j.debit_account,
      `"${(j.debit_name || '').replace(/"/g, '""')}"`,
      j.credit_account,
      `"${(j.credit_name || '').replace(/"/g, '""')}"`,
      String(j.amount).replace('.', ','),
      SOURCE_BADGES[j.source_type]?.label || j.source_type,
      j.unit_number ? `Byt ${j.unit_number}` : ''
    ]);
    const csvContent = '\uFEFF' + [headers.join(';'), ...rows.map((r) => r.join(';'))].join('\r\n');
    saveTextFile(`ucetni_denik_SVJ_${year}.csv`, csvContent, 'text/csv;charset=utf-8;')
      .then((saved) => { if (saved) toast.success('Účetní deník byl uložen.'); })
      .catch((err) => toast.error(`Chyba při ukládání: ${err.message}`));
  };

  const openAccountInJournal = (accCode) => {
    setAccountFilter(accCode);
    setSubTab('journal');
  };

  if (loading && !data) {
    return <div className="p-8 text-center text-fg-3">Sestavuji podvojné účetnictví a zákonné výkazy...</div>;
  }

  if (error) {
    return (
      <div className="p-6 bg-bad-soft border border-bad/30 rounded-md text-bad">
        <p className="font-semibold">Chyba při sestavování účetnictví:</p>
        <p className="text-sm">{error}</p>
      </div>
    );
  }

  const {
    svj,
    apartments = [],
    checks,
    chart_of_accounts,
    ledger,
    apartments_analytical,
    balance_sheet,
    income_statement,
    annex,
    journal
  } = data;


  return (
    <div className="space-y-6">
      {/* HLAVNÍ OBRAZOVKA (MIMO TISK) */}
      <div className="no-print space-y-6">
        {/* Hlavička + kontrolní čísla (jeden blok jako na Nástěnce) */}
        <div>
          <AccountingHeader
            year={year}
            setYear={setYear}
            periodMode={periodMode}
            setPeriodMode={setPeriodMode}
            data={data}
            setPrintMode={setPrintMode}
            handleExportCsv={handleExportCsv}
          />
          <AccountingChecks checks={checks} journal={journal} />
        </div>

        {/* Přepínač 3 sekcí účetnictví */}
        <div className="flex flex-wrap items-end justify-between gap-3 border-b border-line">
          <div className="tabs border-b-0" role="tablist">
            {[
              ['statements', 'Účetní závěrka'],
              ['ledger', `Hlavní kniha a předvaha (${ledger.length})`],
              ['journal', `Účetní deník (${journal.length})`],
            ].map(([id, label]) => (
              <button key={id} role="tab" aria-selected={subTab === id} onClick={() => setSubTab(id)} className="tab">
                {label}
              </button>
            ))}
          </div>
          <button onClick={() => setShowManualModal(true)} className="btn btn-sm mb-1.5">
            <Plus /> Ruční interní doklad
          </button>
        </div>

        {/* ============================================================
            PODZÁLOŽKA 1: ZÁKONNÁ ÚČETNÍ ZÁVĚRKA (ROZVAHA, VÝSLEDOVKA, PŘÍLOHA)
           ============================================================ */}
        {subTab === 'statements' && (
          <StatementsTab
            year={year}
            setPrintMode={setPrintMode}
            checks={checks}
            balance_sheet={balance_sheet}
            income_statement={income_statement}
            annex={annex}
          />
        )}

        {/* ============================================================
            PODZÁLOŽKA 2: HLAVNÍ KNIHA & OBRATOVÁ PŘEDVAHA
           ============================================================ */}
        {subTab === 'ledger' && (
          <LedgerTab
            year={year}
            data={data}
            openAccountInJournal={openAccountInJournal}
            checks={checks}
            ledger={ledger}
            apartments_analytical={apartments_analytical}
          />
        )}

        {/* ============================================================
            PODZÁLOŽKA 3: ÚČETNÍ DENÍK (CHRONOLOGICKÉ ZÁPISY)
           ============================================================ */}
        {subTab === 'journal' && (
          <JournalTab
            year={year}
            journal={journal}
            chart_of_accounts={chart_of_accounts}
            accountFilter={accountFilter}
            setAccountFilter={setAccountFilter}
            sourceFilter={sourceFilter}
            setSourceFilter={setSourceFilter}
            searchQuery={searchQuery}
            setSearchQuery={setSearchQuery}
            handleDeleteManual={handleDeleteManual}
            openEditJournalEntry={openEditJournalEntry}
          />
        )}
      </div>

      {/* ============================================================
          MODAL PRO ÚPRAVU LIBOVOLNÉHO ÚČETNÍHO PŘÍPADU (KLIKEM V DENÍKU)
         ============================================================ */}
      {editCaseModal && (
        <EditCaseModal
          editCaseModal={editCaseModal}
          setEditCaseModal={setEditCaseModal}
          savingCase={savingCase}
          handleSaveCase={handleSaveCase}
          handleDeleteCase={handleDeleteCase}
          handleIgnorePrescriptionMonth={handleIgnorePrescriptionMonth}
          apartments={apartments}
          chart_of_accounts={chart_of_accounts}
        />
      )}

      {/* ============================================================
          MODAL PRO PŘIDÁNÍ RUČNÍHO INTERNÍHO DOKLADU
         ============================================================ */}
      {showManualModal && (
        <ManualEntryModal
          year={year}
          setShowManualModal={setShowManualModal}
          manualForm={manualForm}
          setManualForm={setManualForm}
          savingManual={savingManual}
          handleCreateManual={handleCreateManual}
          chart_of_accounts={chart_of_accounts}
        />
      )}

      {/* ============================================================
          TISKOVÝ MODAL ÚČETNÍ ZÁVĚRKY (PRO SBÍRKU LISTIN / JUSTICE.CZ)
         ============================================================ */}
      {printMode && (
        <PrintPreview
          year={year}
          printMode={printMode}
          setPrintMode={setPrintMode}
          svj={svj}
          checks={checks}
          balance_sheet={balance_sheet}
          income_statement={income_statement}
          annex={annex}
        />
      )}
    </div>
  );
}
