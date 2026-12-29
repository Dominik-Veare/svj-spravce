import React, { useState } from 'react';
import {
  Upload,
  CheckCircle2,
  ArrowDownLeft,
  ArrowUpRight,
  HelpCircle,
  AlertCircle,
  Save,
  ClipboardPaste,
  FileText,
  Split,
  Plus,
  X,
  ListFilter,
} from 'lucide-react';
import Modal from './Modal';
import { BankRuleFormModal, fetchApartmentList } from './BankRulesView';
import { bankPreview, bankConfirm, bankRuleFromTransaction } from '../api';
import { useApi } from '../lib/useApi';
import { toast } from '../ui/toast';

const MONTH_NAMES = ["", "Leden", "Únor", "Březen", "Duben", "Květen", "Červen", "Červenec", "Srpen", "Září", "Říjen", "Listopad", "Prosinec"];

// Fiktivní ukázkový výpis (žádná skutečná jména ani účty)
const SAMPLE_YEAR = new Date().getFullYear();
const SAMPLE_CSV = `Datum provedení;Číslo účtu odesílatele;Kód banky odesílatele;Jméno odesílatele;Částka;Měna;Variabilní symbol;Zpráva pro příjemce
10.03.${SAMPLE_YEAR};;;JAN VZOROVÝ;1000.00;CZK;;1. vklad při založení účtu
15.03.${SAMPLE_YEAR};123456789;0100;JAN VZOROVÝ;2500.00;CZK;101;Příspěvek na správu domu Byt 1
15.03.${SAMPLE_YEAR};19-2000145399;0800;EVA UKÁZKOVÁ;7500.00;CZK;;Platba za tři byty
15.03.${SAMPLE_YEAR};987650000;0300;PAVEL TESTOVACÍ;2500.00;CZK;103;Příspěvek Byt 3
16.03.${SAMPLE_YEAR};35-123456;0100;Dodavatel elektřiny a.s.;-1250.00;CZK;;Záloha elektřina společné prostory
20.03.${SAMPLE_YEAR};;;Železářství Vzor;-860.00;CZK;;Nákup materiálu – proplacení předsedovi`;

const PASTE_PLACEHOLDER = [
  'Příklad:',
  `10. 3. ${SAMPLE_YEAR}`,
  'JAN VZOROVÝ',
  '1. vklad',
  '+1 000,00 CZK',
  '',
  `15. 3. ${SAMPLE_YEAR}`,
  'EVA UKÁZKOVÁ',
  '123456789/0100',
  'Platba za byty',
  '+5 000,00 CZK',
].join('\n');

const fmtMoney = (v) => Number(v || 0).toLocaleString('cs-CZ', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const round2 = (v) => Math.round((Number(v) || 0) * 100) / 100;
const fmtDate = (iso) => (iso ? iso.split('-').reverse().join('. ') : '');

/** Ke kterému výdaji převod předsedovi (nebo jeho vratka) patří. */
function ChairmanExpensePicker({ item, expenses, onChange }) {
  const isReturn = item.matched_type === 'chairman_return';
  const amount = Number(item.amount) || 0;
  const field = isReturn ? 'return_expense_id' : 'reimburse_expense_id';
  const remaining = (e) => round2(e.overpaid - e.overpaid_returned);
  const paidOut = (e) => e.payer !== 'chairman' || e.chairman_reimbursed === 1;
  const options = expenses.filter((e) => (isReturn
    ? paidOut(e) && (e.overpaid > 0 ? remaining(e) >= amount : e.amount > amount)
    : e.payer === 'chairman' && !e.chairman_reimbursed && e.amount <= amount));
  if (!isReturn && !options.length) return null;
  const chosen = options.find((e) => e.id === item[field]);

  let hint = '';
  if (isReturn && !chosen) hint = 'Bez výběru se vratka zapíše na účet a výdaj k ní přiřadíte později ve Výdajích.';
  else if (isReturn && !(chosen.overpaid > 0)) hint = `Náklad se sníží z ${fmtMoney(chosen.amount)} na ${fmtMoney(chosen.amount - amount)} Kč.`;
  else if (!isReturn && chosen && amount > chosen.amount) hint = `Převedeno o ${fmtMoney(amount - chosen.amount)} Kč víc, než byl náklad. Rozdíl se zapíše jako dluh předsedy.`;

  return (
    <div className="space-y-1">
      <select
        value={String(item[field] || '')}
        onChange={(e) => onChange(field, e.target.value ? Number(e.target.value) : null)}
        className={`${selectCls} w-full max-w-[270px]`}
        aria-label={isReturn ? 'Výdaj, ke kterému vratka patří' : 'Proplácený výdaj předsedy'}
      >
        <option value="">{isReturn ? 'Vyberte výdaj' : 'Nový výdaj podle výpisu'}</option>
        {options.map((e) => (
          <option key={e.id} value={String(e.id)}>
            {fmtDate(e.date)} – {e.description} ({fmtMoney(e.amount + (e.overpaid || 0))} Kč)
          </option>
        ))}
      </select>
      {hint && <p className="text-fg-2 max-w-[270px] whitespace-normal">{hint}</p>}
    </div>
  );
}

/** Měsíc a rok položky – z náhledu, jinak z data platby. */
function monthOf(it) {
  if (it.month) return Number(it.month);
  const m = parseInt((it.date || '').slice(5, 7), 10);
  return m >= 1 && m <= 12 ? m : new Date().getMonth() + 1;
}
function yearOf(it) {
  if (it.year) return Number(it.year);
  const y = parseInt((it.date || '').slice(0, 4), 10);
  return y || new Date().getFullYear();
}

/** Rozdělí částku rovným dílem na n částí (rozdíl haléřů jde do poslední části). */
function equalShares(amount, n) {
  const share = round2(amount / n);
  const out = Array(n).fill(share);
  out[n - 1] = round2(amount - share * (n - 1));
  return out;
}

const MATCH_SOURCE_LABEL = {
  rule: 'pravidlo',
  account: 'účet vlastníka',
  vs: 'symbol platby',
  name: 'jméno vlastníka',
  text: 'text zprávy',
  supplier: 'dodavatel',
  bank_fee: 'bankovní poplatek',
  reimbursement: 'výdaj předsedy',
  chairman: 'převod předsedy',
};

// Inteligentní dekódování výpisu z banky s plnou podporou české diakritiky (Windows-1250 / UTF-8)
function decodeBuffer(buffer, chosenEncoding = 'auto') {
  const bytes = new Uint8Array(buffer);
  if (bytes.length >= 3 && bytes[0] === 0xEF && bytes[1] === 0xBB && bytes[2] === 0xBF) {
    return { text: new TextDecoder('utf-8').decode(buffer), label: 'UTF-8 (BOM)' };
  }
  if (chosenEncoding === 'windows-1250') return { text: new TextDecoder('windows-1250').decode(buffer), label: 'Windows-1250' };
  if (chosenEncoding === 'utf-8') return { text: new TextDecoder('utf-8').decode(buffer), label: 'UTF-8' };
  if (chosenEncoding === 'iso-8859-2') return { text: new TextDecoder('iso-8859-2').decode(buffer), label: 'ISO-8859-2' };
  // Automaticky: striktní UTF-8, jinak Windows-1250 (standard českých bank), nakonec ISO-8859-2
  try {
    return { text: new TextDecoder('utf-8', { fatal: true }).decode(buffer), label: 'UTF-8' };
  } catch {
    try {
      return { text: new TextDecoder('windows-1250').decode(buffer), label: 'Windows-1250' };
    } catch {
      return { text: new TextDecoder('iso-8859-2').decode(buffer), label: 'ISO-8859-2' };
    }
  }
}

function bufferToBase64(buffer) {
  try {
    let binary = '';
    const bytes = new Uint8Array(buffer);
    for (let i = 0; i < bytes.byteLength; i++) binary += String.fromCharCode(bytes[i]);
    return window.btoa(binary);
  } catch {
    return '';
  }
}

const selectCls = 'px-2 py-1 border rounded-md text-xs bg-surface';

export default function BankImportModal({ isOpen, onClose, onSuccess, apartments = [] }) {
  const [step, setStep] = useState('upload'); // 'upload' | 'review' | 'success'
  const [uploadTab, setUploadTab] = useState('file'); // 'file' | 'paste' | 'sample'
  const [lastPreview, setLastPreview] = useState(null); // { content, name, b64 } – pro opakování náhledu
  const [fileBuffer, setFileBuffer] = useState(null);
  const [fileEncoding, setFileEncoding] = useState('auto');
  const [detectedEncodingName, setDetectedEncodingName] = useState('Windows-1250');
  const [isDragging, setIsDragging] = useState(false);
  const [pastedText, setPastedText] = useState('');
  const [fileName, setFileName] = useState('');
  const [parsedData, setParsedData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [resultMsg, setResultMsg] = useState('');
  const [ruleDraft, setRuleDraft] = useState(null); // návrh pravidla z transakce

  // Aktuální seznam bytů přímo z databáze (načte se jen při otevřeném okně)
  const { data: dbApartments } = useApi(isOpen ? 'bank/apartments' : null, fetchApartmentList);

  if (!isOpen) return null;

  // Normalizovaný seznam bytů s garantovaným id, unit_number, owner_name, owner_bank_account
  const sourceApts = dbApartments?.length ? dbApartments : apartments;
  const effectiveApartments = (sourceApts || []).map(a => ({
    id: a.id || a.apartment_id,
    unit_number: a.unit_number,
    owner_name: a.owner_name,
    owner_bank_account: a.owner_bank_account || '',
    variable_symbol: a.variable_symbol || ''
  }));
  const aptById = (id) => effectiveApartments.find(a => a.id === Number(id));

  // Při zavření začne příští import znovu od výběru souboru
  const handleClose = () => {
    setStep('upload');
    setParsedData(null);
    setError('');
    setRuleDraft(null);
    onClose?.();
  };

  const processPreview = async (content, name, b64 = '') => {
    try {
      setLoading(true);
      setError('');
      const res = await bankPreview({ content, filename: name, base64_content: b64 });
      setLastPreview({ content, name, b64 });
      setParsedData(res);
      setStep('review');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleFileProcess = async (file) => {
    if (!file) return;
    setFileName(file.name);
    try {
      const buffer = await file.arrayBuffer();
      setFileBuffer(buffer);
      const { text, label } = decodeBuffer(buffer, fileEncoding);
      setDetectedEncodingName(label);
      processPreview(text, file.name, fileEncoding === 'auto' ? bufferToBase64(buffer) : '');
    } catch (err) {
      setError(`Chyba při čtení souboru: ${err.message}`);
    }
  };

  const handleFileUpload = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    await handleFileProcess(file);
    e.target.value = '';
  };

  const handleEncodingChange = (newEnc) => {
    setFileEncoding(newEnc);
    if (fileBuffer) {
      const { text, label } = decodeBuffer(fileBuffer, newEnc);
      setDetectedEncodingName(label);
      processPreview(text, fileName, newEnc === 'auto' ? bufferToBase64(fileBuffer) : '');
    }
  };

  const handlePasteSubmit = () => {
    if (!pastedText.trim()) {
      setError('Nejprve vložte zkopírovaný text z bankovnictví.');
      return;
    }
    setFileBuffer(null);
    setFileName("vlozeny_text.txt");
    processPreview(pastedText, "vlozeny_text.txt");
  };

  const handleLoadSample = () => {
    setFileBuffer(null);
    setFileName("ukazkovy_vypis.csv");
    processPreview(SAMPLE_CSV, "ukazkovy_vypis.csv");
  };

  // Úprava jedné položky náhledu (neměnná aktualizace stavu)
  const updateItem = (index, fn) => {
    setParsedData(prev => {
      const items = prev.items.map((it, i) => {
        if (i !== index) return it;
        const copy = { ...it, split_parts: (it.split_parts || []).map(p => ({ ...p })) };
        fn(copy);
        return copy;
      });
      return { ...prev, items };
    });
  };

  const handleToggleSelect = (index) => {
    updateItem(index, it => {
      it.selected = !it.selected;
      // Položka ignorovaná pravidlem se po zaškrtnutí zaúčtuje jako provozní příjem / náklad
      if (it.selected && it.matched_type === 'ignored') {
        it.matched_type = it.is_credit ? 'operational_income' : 'supplier_expense';
        it.suggested_category = it.suggested_category || 'other';
        it.suggested_category_name = it.suggested_category_name || 'Ostatní provozní náklady';
        it.status_text = it.is_credit ? 'Příjem v rámci provozních nákladů' : 'Provozní náklad SVJ';
      }
    });
  };

  const assignApartment = (it, aptId) => {
    const apt = aptById(aptId);
    it.matched_type = 'apartment_payment';
    it.settlement_year = null; // ruční přiřazení = běžná platba předpisu
    it.apartment_id = apt ? apt.id : null;
    it.split_parts = [];
    it.month = monthOf(it);
    it.year = yearOf(it);
    if (apt) {
      it.unit_number = apt.unit_number;
      it.owner_name = apt.owner_name;
      it.status_text = `Přiřazeno: Byt č. ${apt.unit_number} (${apt.owner_name})`;
    }
    it.selected = true;
  };

  const handleTargetChange = (index, targetVal) => {
    if (targetVal === 'split_payment') {
      handleSplitRow(index);
      return;
    }
    updateItem(index, it => {
      if (!targetVal) {
        it.apartment_id = null;
        it.matched_type = 'apartment_payment';
        it.status_text = 'Nevybrán žádný byt';
        return;
      }
      if (targetVal === 'initial_deposit') {
        it.matched_type = 'initial_deposit';
        it.status_text = '1. vklad při založení účtu';
        it.apartment_id = null;
        it.split_parts = [];
        it.selected = true;
      } else if (targetVal === 'operational_income') {
        it.matched_type = 'operational_income';
        it.apartment_id = null;
        it.split_parts = [];
        it.suggested_category = it.suggested_category || 'other';
        it.suggested_category_name = it.suggested_category_name || 'Provozní náklady';
        it.status_text = 'Příjem v rámci provozních nákladů';
        it.selected = true;
      } else if (targetVal === 'supplier_expense') {
        it.matched_type = 'supplier_expense';
        it.apartment_id = null;
        it.split_parts = [];
        it.suggested_category = it.suggested_category || 'other';
        it.suggested_category_name = it.suggested_category_name || 'Ostatní provozní náklady';
        it.status_text = 'Provozní náklad SVJ';
        it.selected = true;
      } else if (targetVal === 'chairman_reimbursement') {
        it.matched_type = 'chairman_reimbursement';
        it.apartment_id = null;
        it.split_parts = [];
        it.status_text = 'Proplacení výdaje předsedovi';
        it.selected = true;
        it.reimburse_expense_id = null;
      } else if (targetVal === 'chairman_return') {
        it.matched_type = 'chairman_return';
        it.apartment_id = null;
        it.settlement_year = null;
        it.split_parts = [];
        it.return_expense_id = it.return_expense_id || null;
        it.status_text = 'Vratka přeplatku od předsedy';
        it.selected = true;
      } else if (targetVal === 'ignore') {
        it.selected = false;
        it.status_text = 'Ignorovat platbu (nezaúčtovat)';
      } else {
        assignApartment(it, parseInt(targetVal, 10));
      }
    });
  };

  const handleMonthChange = (index, monthVal) => {
    updateItem(index, it => { it.month = parseInt(monthVal, 10); });
  };

  const makePart = (it, apt, amount) => ({
    apartment_id: apt ? apt.id : null,
    unit_number: apt ? apt.unit_number : '',
    owner_name: apt ? apt.owner_name : '',
    amount,
    month: monthOf(it),
    year: yearOf(it),
  });

  // Rozdělení platby mezi více bytů (výchozí: byty sdílející účet protistrany, jinak první dva byty)
  const handleSplitRow = (index) => {
    updateItem(index, it => {
      const acc = (it.counter_account || '').split('/')[0];
      const byAccount = acc
        ? effectiveApartments.filter(a => a.owner_bank_account && a.owner_bank_account.split(/[,;]/).some(x => x.trim().split('/')[0] === acc))
        : [];
      const chosen = byAccount.length >= 2 ? byAccount : effectiveApartments.slice(0, 2);
      const amounts = equalShares(it.amount, Math.max(chosen.length, 1));
      it.matched_type = 'split_payment';
      it.apartment_id = null;
      it.split_parts = chosen.map((apt, i) => makePart(it, apt, amounts[i]));
      it.status_text = `Platba ${fmtMoney(it.amount)} Kč rozdělená mezi víc bytů`;
      it.selected = true;
    });
  };

  // Zrušení rozdělení a sloučení zpět na jeden byt
  const handleUnsplitRow = (index) => {
    updateItem(index, it => {
      const firstAptId = it.split_parts?.[0]?.apartment_id || effectiveApartments[0]?.id;
      assignApartment(it, firstAptId);
    });
  };

  const handleSplitPartChange = (index, partIdx, field, value) => {
    updateItem(index, it => {
      const part = it.split_parts[partIdx];
      if (!part) return;
      if (field === 'apartment_id') {
        const apt = aptById(parseInt(value, 10));
        part.apartment_id = apt ? apt.id : null;
        part.unit_number = apt ? apt.unit_number : '';
        part.owner_name = apt ? apt.owner_name : '';
      } else if (field === 'month') {
        part.month = parseInt(value, 10);
      }
    });
  };

  // Změna částky části – zbytek se dopočte do poslední části (nebo první, pokud se mění poslední)
  const handleSplitAmountChange = (index, partIdx, value) => {
    updateItem(index, it => {
      const parts = it.split_parts;
      if (parts.length < 2) return;
      parts[partIdx].amount = round2(value);
      const other = partIdx === parts.length - 1 ? 0 : parts.length - 1;
      const rest = parts.reduce((s, p, i) => (i === other ? s : s + (Number(p.amount) || 0)), 0);
      parts[other].amount = Math.max(0, round2(it.amount - rest));
    });
  };

  const handleAddSplitPart = (index) => {
    updateItem(index, it => {
      const used = new Set(it.split_parts.map(p => p.apartment_id));
      const apt = effectiveApartments.find(a => !used.has(a.id));
      it.split_parts.push(makePart(it, apt, 0));
      const amounts = equalShares(it.amount, it.split_parts.length);
      it.split_parts.forEach((p, i) => { p.amount = amounts[i]; });
    });
  };

  const handleRemoveSplitPart = (index, partIdx) => {
    updateItem(index, it => {
      if (it.split_parts.length <= 2) return;
      const [removed] = it.split_parts.splice(partIdx, 1);
      const last = it.split_parts[it.split_parts.length - 1];
      last.amount = round2((Number(last.amount) || 0) + (Number(removed.amount) || 0));
    });
  };

  const handleEqualSplit = (index) => {
    updateItem(index, it => {
      const amounts = equalShares(it.amount, it.split_parts.length);
      it.split_parts.forEach((p, i) => { p.amount = amounts[i]; });
    });
  };

  // Návrh pravidla z transakce → formulář pravidla
  const handleCreateRule = async (it) => {
    try {
      const res = await bankRuleFromTransaction({ item: it, save: false });
      setRuleDraft(res.rule);
    } catch (err) {
      toast.error(`Z této transakce nelze sestavit pravidlo: ${err.message}`);
    }
  };

  const handleRuleSaved = async () => {
    setRuleDraft(null);
    if (lastPreview) {
      await processPreview(lastPreview.content, lastPreview.name, lastPreview.b64);
      toast.info('Náhled byl znovu spárován s novým pravidlem. Ruční úpravy v náhledu byly zahozeny.');
    }
  };

  const splitMismatch = (it) => {
    const sum = (it.split_parts || []).reduce((s, p) => s + (Number(p.amount) || 0), 0);
    return Math.abs(sum - Number(it.amount || 0)) >= 0.01;
  };

  const handleConfirm = async () => {
    if (!parsedData) return;
    const bad = parsedData.items.find(it => it.selected && it.matched_type === 'split_payment' && (splitMismatch(it) || it.split_parts.some(p => !p.apartment_id)));
    if (bad) {
      toast.error(`Rozdělená platba ze dne ${fmtDate(bad.date)} (${fmtMoney(bad.amount)} Kč) nemá vybrané všechny byty nebo součet částí nesedí.`);
      return;
    }
    try {
      setLoading(true);
      setError('');
      const res = await bankConfirm({ items: parsedData.items });
      setResultMsg(res.message);
      setStep('success');
      if (onSuccess) onSuccess();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const selectedCount = parsedData?.items.filter(i => i.selected).length || 0;
  const opsStart = parsedData?.operations_start_date;
  const opsStartMonth = opsStart ? parseInt(opsStart.slice(5, 7), 10) : parsedData?.detected_start_month;

  const aptOptions = effectiveApartments.map(a => (
    <option key={a.id} value={String(a.id)}>Byt {a.unit_number} – {a.owner_name}</option>
  ));
  const monthOptions = MONTH_NAMES.slice(1).map((m, mIdx) => (
    <option key={mIdx + 1} value={mIdx + 1}>{m}</option>
  ));

  return (
    <Modal
      title="Import bankovního výpisu"
      subtitle="Příchozí platby se párují podle pravidel, variabilního symbolu bytu a účtu vlastníka; odchozí podle dodavatelů a výdajů předsedy."
      onClose={handleClose}
      maxWidth="max-w-6xl"
    >
      <div className="text-ui text-fg">
        {error && (
          <div className="mb-4 p-3 bg-bad-soft border border-bad/30 text-bad rounded-md text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* KROK 1: VÝBĚR NEBO VLOŽENÍ VÝPISU */}
        {step === 'upload' && (
          <div className="space-y-5">
            <div className="tabs" role="tablist">
              <button type="button" role="tab" aria-selected={uploadTab === 'file'} onClick={() => setUploadTab('file')} className="tab">
                <Upload className="w-4 h-4" /> Soubor výpisu (.gpc / .csv / .xml)
              </button>
              <button type="button" role="tab" aria-selected={uploadTab === 'paste'} onClick={() => setUploadTab('paste')} className="tab">
                <ClipboardPaste className="w-4 h-4" /> Vložit text z bankovnictví
              </button>
              <button type="button" role="tab" aria-selected={uploadTab === 'sample'} onClick={() => setUploadTab('sample')} className="tab">
                <FileText className="w-4 h-4" /> Ukázkový výpis
              </button>
            </div>

            {uploadTab === 'file' && (
              <div className="space-y-3">
                <div
                  onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
                  onDragLeave={() => setIsDragging(false)}
                  onDrop={async (e) => {
                    e.preventDefault();
                    setIsDragging(false);
                    const file = e.dataTransfer?.files?.[0];
                    if (file) await handleFileProcess(file);
                  }}
                  className={`border border-dashed rounded-md p-8 text-center space-y-3 transition-colors ${
                    isDragging ? 'border-accent bg-accent-soft' : 'border-line-strong bg-surface-2'
                  }`}
                >
                  <Upload className="w-8 h-8 text-fg-3 mx-auto" />
                  <div>
                    <h3 className="font-semibold text-sm">Vyberte nebo přetáhněte soubor výpisu</h3>
                    <p className="text-xs text-fg-3 max-w-md mx-auto mt-1">
                      Podporovány jsou soubory <strong>GPC (ABO)</strong>, <strong>CSV</strong>, <strong>XML (camt.053)</strong> a <strong>MT940</strong> z kterékoli české banky.
                    </p>
                  </div>
                  <label className="btn btn-primary cursor-pointer">
                    <Upload /> Vybrat soubor
                    <input type="file" accept=".gpc,.abo,.csv,.txt,.xml,.sta,.mt940,.940" onChange={handleFileUpload} className="hidden" />
                  </label>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 border border-line rounded-md px-3 py-2 text-xs text-fg-2">
                  <span>Kódování diakritiky <span className="text-fg-3">(automaticky Windows-1250 nebo UTF-8)</span></span>
                  <select value={fileEncoding} onChange={(e) => handleEncodingChange(e.target.value)} className={selectCls}>
                    <option value="auto">Automaticky</option>
                    <option value="windows-1250">Windows-1250 (české banky)</option>
                    <option value="utf-8">UTF-8</option>
                    <option value="iso-8859-2">ISO-8859-2</option>
                  </select>
                </div>
              </div>
            )}

            {uploadTab === 'paste' && (
              <div className="space-y-3">
                <p className="text-xs text-fg-3">
                  V internetovém bankovnictví označte řádky transakcí, zkopírujte je (Ctrl+C) a vložte sem.
                </p>
                <textarea
                  rows="7"
                  value={pastedText}
                  onChange={(e) => setPastedText(e.target.value)}
                  placeholder={PASTE_PLACEHOLDER}
                  className="w-full p-3 font-mono text-xs border rounded-md"
                />
                <div className="flex justify-end">
                  <button type="button" onClick={handlePasteSubmit} disabled={loading || !pastedText.trim()} className="btn btn-primary">
                    <CheckCircle2 /> Zpracovat vložené pohyby
                  </button>
                </div>
              </div>
            )}

            {uploadTab === 'sample' && (
              <div className="border border-line rounded-md p-5 space-y-3">
                <h3 className="font-semibold text-sm">Vyzkoušet na fiktivním výpisu</h3>
                <p className="text-xs text-fg-2 max-w-xl">
                  Ukázka obsahuje 1. vklad při založení účtu, příspěvky vlastníků, jednu sloučenou platbu, kterou lze rozdělit mezi více bytů,
                  a dva výdaje. Jména a účty jsou smyšlené – párování podle účtu se projeví jen u bytů s odpovídajícím číslem účtu.
                </p>
                <button type="button" onClick={handleLoadSample} disabled={loading} className="btn btn-primary">
                  Načíst ukázkový výpis
                </button>
              </div>
            )}

            <div className="border-t border-line pt-4 text-xs space-y-2 text-fg-2">
              <div className="font-semibold text-fg flex items-center gap-1.5">
                <HelpCircle className="w-4 h-4 text-fg-3" /> Jak stáhnout výpis
              </div>
              <ol className="list-decimal list-inside space-y-1 pl-1">
                <li>V internetovém bankovnictví zvolte období v historii pohybů.</li>
                <li>Zvolte <strong>Export / Stáhnout</strong> ve formátu GPC (ABO), XML nebo CSV. Excel a PDF aplikace nečte.</li>
                <li>Soubor nahrajte sem. Platby se spárují podle pravidel (Nastavení → Pravidla párování), variabilního symbolu bytu a účtu vlastníka; platba za víc měsíců se rozepíše do měsíců a platba za více bytů z jednoho účtu se rozdělí podle předpisu.</li>
              </ol>
            </div>
          </div>
        )}

        {/* KROK 2: KONTROLA A SCHVÁLENÍ SPÁROVÁNÍ */}
        {step === 'review' && parsedData && (
          <div className="space-y-4 text-xs">
            <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3 border-b border-line pb-3">
              <div className="space-y-0.5 text-fg-2">
                <div>
                  <span className="label">Zahájení hospodaření: </span>
                  <span className="font-semibold text-fg">
                    {opsStartMonth ? MONTH_NAMES[opsStartMonth] : '–'} {opsStart ? `(${fmtDate(opsStart)})` : ''}
                  </span>
                  <span className="text-fg-3"> · měsíce před zahájením se neúčtují a netvoří nedoplatek</span>
                </div>
                <div>
                  <span className="label">Nejstarší pohyb ve výpisu: </span>{fmtDate(parsedData.detected_start_date)}
                  {parsedData.rules_count > 0 && (
                    <span className="text-fg-3"> · podle pravidel spárováno {parsedData.rules_matched_count || 0} z {parsedData.total_items}</span>
                  )}
                </div>
              </div>

              <div className="flex items-center gap-3 flex-wrap">
                {fileBuffer && (
                  <label className="flex items-center gap-1.5">
                    <span className="label">Kódování</span>
                    <select value={fileEncoding} onChange={(e) => handleEncodingChange(e.target.value)} className={selectCls} title="Pokud se diakritika nezobrazuje správně, změňte kódování výpisu">
                      <option value="auto">Auto ({detectedEncodingName})</option>
                      <option value="windows-1250">Windows-1250</option>
                      <option value="utf-8">UTF-8</option>
                      <option value="iso-8859-2">ISO-8859-2</option>
                    </select>
                  </label>
                )}
                <span className="font-semibold whitespace-nowrap">
                  Vybráno k zaúčtování: {selectedCount} / {parsedData.total_items}
                </span>
              </div>
            </div>

            {parsedData.duplicates_count > 0 && (
              <div className="flex items-center gap-2 bg-warn-soft border border-warn/30 text-warn px-3 py-2 rounded-md">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span>
                  <strong>Ochrana proti duplicitám:</strong> {parsedData.duplicates_count} položek už v databázi je, proto byly odškrtnuty.
                </span>
              </div>
            )}

            {parsedData.statement_summary && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-px bg-line border border-line rounded-md overflow-hidden">
                <div className="bg-surface p-3">
                  <div className="label">1. vklad / počáteční stav</div>
                  <div className="text-sm font-semibold tabular-nums">{fmtMoney(parsedData.statement_summary.initial_deposit)} Kč</div>
                </div>
                <div className="bg-surface p-3">
                  <div className="label">Příjmy ve výpisu</div>
                  <div className="text-sm font-semibold tabular-nums text-ok">+{fmtMoney(parsedData.statement_summary.total_credits)} Kč</div>
                </div>
                <div className="bg-surface p-3">
                  <div className="label">Výdaje ve výpisu</div>
                  <div className="text-sm font-semibold tabular-nums text-bad">−{fmtMoney(parsedData.statement_summary.total_debits)} Kč</div>
                </div>
                <div className="bg-surface p-3">
                  <div className="label">Konečný zůstatek výpisu</div>
                  <div className="text-sm font-semibold tabular-nums">{fmtMoney(parsedData.statement_summary.statement_final_balance)} Kč</div>
                </div>
              </div>
            )}

            <div className="overflow-x-auto max-h-[480px] border border-line rounded-md">
              <table className="table">
                <thead className="sticky top-0 bg-surface z-10">
                  <tr>
                    <th className="w-10 text-center">Uložit</th>
                    <th>Datum</th>
                    <th className="text-right">Částka</th>
                    <th>Protiúčet / zpráva</th>
                    <th>Přiřazení</th>
                    <th className="w-28">Měsíc</th>
                  </tr>
                </thead>
                <tbody>
                  {parsedData.items.map((it, idx) => {
                    const isCredit = it.is_credit;
                    const isInitial = it.matched_type === 'initial_deposit';
                    const isSplit = it.matched_type === 'split_payment' || (it.split_parts && it.split_parts.length > 0);
                    const suggestedApt = !it.apartment_id && it.suggested_apartment_id ? aptById(it.suggested_apartment_id) : null;

                    let selectVal = "";
                    if (isSplit) selectVal = 'split_payment';
                    else if (it.apartment_id) selectVal = String(it.apartment_id);
                    else if (['initial_deposit', 'operational_income', 'supplier_expense', 'chairman_reimbursement', 'chairman_return'].includes(it.matched_type)) selectVal = it.matched_type;
                    else if (it.matched_type === 'ignored' || !it.selected) selectVal = 'ignore';

                    return (
                      <tr key={idx} className={it.selected ? '' : 'text-fg-3'}>
                        <td className="text-center align-top">
                          <input type="checkbox" checked={!!it.selected} onChange={() => handleToggleSelect(idx)} aria-label="Zaúčtovat položku" />
                        </td>

                        <td className="align-top whitespace-nowrap">
                          <div>{fmtDate(it.date)}</div>
                          {it.is_duplicate && <span className="status status-warn mt-1">Již v databázi</span>}
                        </td>

                        <td className="align-top text-right whitespace-nowrap tabular-nums">
                          {isCredit ? (
                            <span className="inline-flex items-center gap-1 font-semibold text-ok">
                              <ArrowDownLeft className="w-3.5 h-3.5" /> +{fmtMoney(it.amount)} Kč
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 font-semibold text-bad">
                              <ArrowUpRight className="w-3.5 h-3.5" /> −{fmtMoney(it.amount)} Kč
                            </span>
                          )}
                        </td>

                        <td className="align-top max-w-xs">
                          {it.counter_account ? (
                            <span className="font-mono">{it.counter_account}</span>
                          ) : (
                            <span className="text-fg-3">Účet neuveden</span>
                          )}
                          {it.variable_symbol && <div className="font-mono text-fg-3">VS {it.variable_symbol}</div>}
                          {it.specific_symbol && <div className="font-mono text-fg-3">SS {it.specific_symbol}</div>}
                          {it.message && <div className="truncate text-fg-2" title={it.message}>{it.message}</div>}
                        </td>

                        <td className="align-top min-w-[300px]">
                          {isSplit ? (
                            <div className="border border-line rounded-md p-2 space-y-1.5">
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-semibold flex items-center gap-1">
                                  <Split className="w-3.5 h-3.5 text-fg-3" />
                                  Rozděleno na {it.split_parts.length} části
                                </span>
                                <span className="flex gap-1">
                                  <button type="button" onClick={() => handleEqualSplit(idx)} className="btn btn-ghost btn-sm">Rovným dílem</button>
                                  <button type="button" onClick={() => handleUnsplitRow(idx)} className="btn btn-ghost btn-sm">Zrušit rozdělení</button>
                                </span>
                              </div>

                              {it.split_parts.map((part, pIdx) => (
                                <div key={pIdx} className="flex items-center gap-1.5">
                                  <select
                                    value={String(part.apartment_id || '')}
                                    onChange={(e) => handleSplitPartChange(idx, pIdx, 'apartment_id', e.target.value)}
                                    className={`${selectCls} flex-1 min-w-0`}
                                    aria-label={`Byt ${pIdx + 1}. části`}
                                  >
                                    <option value="">Vyberte byt</option>
                                    {aptOptions}
                                  </select>
                                  <input
                                    type="number"
                                    step="0.01"
                                    value={part.amount ?? ''}
                                    onChange={(e) => handleSplitAmountChange(idx, pIdx, e.target.value)}
                                    className="w-24 px-2 py-1 border rounded-md text-xs text-right"
                                    aria-label={`Částka ${pIdx + 1}. části`}
                                  />
                                  <select
                                    value={part.month || monthOf(it)}
                                    onChange={(e) => handleSplitPartChange(idx, pIdx, 'month', e.target.value)}
                                    className={selectCls}
                                    aria-label={`Měsíc ${pIdx + 1}. části`}
                                  >
                                    {monthOptions}
                                  </select>
                                  {Number(part.year) !== yearOf(it) && <span className="text-fg-2">{part.year}</span>}
                                  <button
                                    type="button"
                                    onClick={() => handleRemoveSplitPart(idx, pIdx)}
                                    disabled={it.split_parts.length <= 2}
                                    className="btn btn-ghost btn-icon"
                                    aria-label="Odebrat část"
                                  >
                                    <X />
                                  </button>
                                </div>
                              ))}

                              <div className="flex items-center justify-between gap-2">
                                <button type="button" onClick={() => handleAddSplitPart(idx)} className="btn btn-sm">
                                  <Plus /> Přidat část
                                </button>
                                {splitMismatch(it)
                                  ? <span className="status status-bad">Součet částí nesedí s částkou platby</span>
                                  : <span className="status status-ok truncate max-w-[220px]" title={it.status_text}>{it.status_text}</span>}
                              </div>
                            </div>
                          ) : (
                            <div className="space-y-1">
                              <div className="flex items-center gap-1.5 flex-wrap">
                                <select
                                  value={selectVal}
                                  onChange={(e) => handleTargetChange(idx, e.target.value)}
                                  className={`${selectCls} w-full max-w-[270px]`}
                                  aria-label="Přiřazení platby"
                                >
                                  <option value="">Vyberte přiřazení</option>
                                  {isCredit && <option value="operational_income">Příjem v rámci provozních nákladů</option>}
                                  <optgroup label="Příspěvky vlastníků (byty)">
                                    {effectiveApartments.map(a => (
                                      <option key={a.id} value={String(a.id)}>
                                        Byt {a.unit_number} – {a.owner_name} {a.owner_bank_account ? `(${a.owner_bank_account})` : ''}
                                      </option>
                                    ))}
                                  </optgroup>
                                  <optgroup label="Ostatní možnosti">
                                    {isCredit && <option value="split_payment">Rozdělit mezi více bytů</option>}
                                    {isCredit && <option value="chairman_return">Vratka přeplatku od předsedy</option>}
                                    {isCredit && <option value="initial_deposit">1. vklad při založení účtu</option>}
                                    {!isCredit && <option value="supplier_expense">Provozní náklad SVJ (výdaj)</option>}
                                    {!isCredit && <option value="chairman_reimbursement">Proplacení výdaje předsedovi</option>}
                                    <option value="ignore">Ignorovat (nezaúčtovat)</option>
                                  </optgroup>
                                </select>

                                {isCredit && !isInitial && (
                                  <button type="button" onClick={() => handleSplitRow(idx)} className="btn btn-sm" title="Rozdělit tuto platbu mezi více bytů">
                                    <Split /> Rozdělit
                                  </button>
                                )}
                              </div>

                              {suggestedApt && (
                                <button type="button" onClick={() => handleTargetChange(idx, String(suggestedApt.id))} className="link">
                                  Přiřadit k bytu {suggestedApt.unit_number} (účet vlastníka)
                                </button>
                              )}

                              {['operational_income', 'supplier_expense', 'chairman_reimbursement'].includes(it.matched_type) && !it.reimburse_expense_id && it.suggested_category_name && (
                                <div className="text-fg-2">Kategorie: {it.suggested_category_name}</div>
                              )}

                              <div className={`status ${it.matched_type === 'ignored' || !it.selected ? 'status-muted' : it.matched_type === 'operational_income' || (it.matched_type === 'chairman_return' && !it.return_expense_id) ? 'status-warn' : 'status-ok'}`}>
                                <span className="truncate max-w-[270px]" title={it.status_text}>{it.status_text}</span>
                              </div>

                              {['chairman_return', 'chairman_reimbursement'].includes(it.matched_type) && !it.is_duplicate && (
                                <ChairmanExpensePicker
                                  item={it}
                                  expenses={parsedData.chairman_expenses || []}
                                  onChange={(field, value) => updateItem(idx, x => { x[field] = value; })}
                                />
                              )}

                              {isInitial && (
                                <label className="flex items-center gap-1.5 text-fg-2 cursor-pointer">
                                  <input
                                    type="checkbox"
                                    checked={!!it.is_chairman_loan}
                                    onChange={(e) => {
                                      const checked = e.target.checked;
                                      updateItem(idx, x => { x.is_chairman_loan = checked; });
                                    }}
                                  />
                                  <span>Vklad ze soukromých peněz předsedy (evidovat k vrácení)</span>
                                </label>
                              )}
                            </div>
                          )}

                          <div className="flex items-center gap-2 flex-wrap mt-1.5">
                            {it.matched_rule_name ? (
                              <span className="inline-flex items-center gap-1 text-fg-2 border border-line rounded-sm px-1.5 py-px" title="Spárováno uživatelským pravidlem">
                                <ListFilter className="w-3 h-3 text-fg-3" /> Pravidlo: {it.matched_rule_name}
                              </span>
                            ) : it.match_source ? (
                              <span className="text-fg-3">Spárováno: {MATCH_SOURCE_LABEL[it.match_source] || it.match_source}</span>
                            ) : null}
                            <button type="button" onClick={() => handleCreateRule(it)} className="link">
                              Vytvořit pravidlo
                            </button>
                          </div>
                        </td>

                        <td className="align-top">
                          {isSplit ? (
                            <span className="text-fg-3">U každé části</span>
                          ) : it.matched_type === 'apartment_payment' ? (
                            <select value={monthOf(it)} onChange={(e) => handleMonthChange(idx, e.target.value)} className={selectCls} aria-label="Měsíc platby">
                              {monthOptions}
                            </select>
                          ) : (
                            <span className="text-fg-3">–</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="flex justify-between items-center pt-3 border-t border-line">
              <button type="button" onClick={() => setStep('upload')} className="btn">
                Zpět k výběru souboru
              </button>
              <button type="button" onClick={handleConfirm} disabled={loading || selectedCount === 0} className="btn btn-primary">
                <Save />
                {loading ? 'Ukládám do databáze…' : `Zaúčtovat vybrané (${selectedCount})`}
              </button>
            </div>
          </div>
        )}

        {/* KROK 3: ÚSPĚCH */}
        {step === 'success' && (
          <div className="py-8 text-center space-y-4">
            <CheckCircle2 className="w-8 h-8 text-ok mx-auto" />
            <h3 className="text-base font-semibold">Platby byly zaúčtovány</h3>
            <p className="text-xs text-fg-2 max-w-lg mx-auto">
              {resultMsg || 'Všechny platby byly uloženy k příslušným bytům a měsíční přehled úhrad byl aktualizován.'}
            </p>
            <button type="button" onClick={handleClose} className="btn btn-primary">
              Zavřít a zobrazit přehled
            </button>
          </div>
        )}
      </div>

      {ruleDraft && (
        <BankRuleFormModal
          initial={ruleDraft}
          apartments={effectiveApartments}
          onClose={() => setRuleDraft(null)}
          onSaved={handleRuleSaved}
        />
      )}
    </Modal>
  );
}
