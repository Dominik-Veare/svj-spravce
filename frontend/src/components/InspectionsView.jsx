import React, { useEffect, useMemo, useState } from 'react';
import {
  Plus,
  Settings2,
  AlertTriangle,
  CheckCircle2,
  Clock,
  XCircle,
  HelpCircle,
  Paperclip,
  Trash2,
  Edit3,
  History,
} from 'lucide-react';
import Modal from './Modal';
import { toast } from '../ui/toast';
import { confirm } from '../ui/ConfirmDialog';
import { useApi, invalidate } from '../lib/useApi';
import { attachmentClickHandler } from '../lib/desktop';
import {
  getInspectionTypes,
  createInspectionType,
  updateInspectionType,
  deleteInspectionType,
  getInspectionsOverview,
  getInspections,
  getInspectionExpenseCandidates,
  createInspection,
  updateInspection,
  deleteInspection,
  resolveInspectionDefects,
  uploadAttachment,
  attachmentUrl,
  deleteAttachment,
} from '../api';
import PageHeader from '../design/PageHeader';
import StatRow from '../design/StatRow';
import Notice from '../design/Notice';

const today = () => new Date().toISOString().split('T')[0];

export const fmtDate = (iso) => {
  if (!iso) return '—';
  const d = new Date(`${iso}T00:00:00`);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString('cs-CZ');
};

const fmtInterval = (m) => {
  if (m % 12 === 0) {
    const y = m / 12;
    return y === 1 ? '1 rok' : y < 5 ? `${y} roky` : `${y} let`;
  }
  return m === 1 ? '1 měsíc' : m < 5 ? `${m} měsíce` : `${m} měsíců`;
};

const fmtDays = (days) => {
  if (days === null || days === undefined) return '';
  if (days < 0) return `${Math.abs(days)} dní po termínu`;
  if (days === 0) return 'dnes';
  return `za ${days} dní`;
};

const STATUS = {
  overdue: { label: 'Po termínu', cls: 'status-bad', icon: XCircle },
  missing: { label: 'Bez záznamu', cls: 'status-muted', icon: HelpCircle },
  soon: { label: 'Blíží se', cls: 'status-warn', icon: Clock },
  ok: { label: 'V pořádku', cls: 'status-ok', icon: CheckCircle2 },
};

const RESULTS = {
  ok: { label: 'Bez závad', cls: 'text-ok' },
  defects: { label: 'Se závadami', cls: 'text-warn' },
  failed: { label: 'Nevyhovuje', cls: 'text-bad' },
};

const inputCls = 'w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40';
const labelCls = 'block font-semibold text-fg-2 mb-1';

function StatusBadge({ status }) {
  const s = STATUS[status] || STATUS.missing;
  return <span className={`status ${s.cls}`}>{s.label}</span>;
}

function AttachmentLinks({ attachments, onDelete }) {
  if (!attachments?.length) return <span className="text-fg-3">—</span>;
  return (
    <ul className="space-y-0.5">
      {attachments.map((a) => (
        <li key={a.id} className="flex items-center gap-1">
          <a
            href={attachmentUrl(a.id)}
            target="_blank"
            rel="noreferrer"
            onClick={attachmentClickHandler(a.id, (err) => toast.error(`Přílohu nelze otevřít: ${err.message || err}`))}
            className="inline-flex items-center gap-1 text-accent hover:underline max-w-[180px] truncate"
            title={a.filename}
          >
            <Paperclip className="w-3 h-3 shrink-0" /> {a.filename}
          </a>
          {onDelete && (
            <button
              type="button"
              onClick={() => onDelete(a)}
              className="text-fg-3 hover:text-bad"
              aria-label={`Smazat přílohu ${a.filename}`}
            >
              ✕
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}

// ------------------------------------------------------------------
// Formulář revize
// ------------------------------------------------------------------
function InspectionForm({ initial, types, onClose, onSaved }) {
  const isNew = !initial.id;
  const [form, setForm] = useState(initial);
  const [files, setFiles] = useState([]);
  const [attachments, setAttachments] = useState(initial.attachments || []);
  const [candidates, setCandidates] = useState([]);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    getInspectionExpenseCandidates().then(setCandidates).catch(() => setCandidates([]));
  }, []);

  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const selectedType = types.find((t) => t.id === Number(form.type_id));
  const selectableTypes = types.filter((t) => t.active || t.id === Number(initial.type_id));

  const computedNextDue = useMemo(() => {
    if (!selectedType || !form.date_performed) return '';
    const d = new Date(`${form.date_performed}T00:00:00`);
    if (Number.isNaN(d.getTime())) return '';
    const day = d.getDate();
    d.setDate(1);
    d.setMonth(d.getMonth() + selectedType.interval_months);
    const lastDay = new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate();
    d.setDate(Math.min(day, lastDay));
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }, [selectedType, form.date_performed]);

  const handleExpenseChange = (value) => {
    const exp = candidates.find((c) => c.id === Number(value));
    set({
      expense_id: value ? Number(value) : null,
      ...(exp && !form.technician ? { technician: exp.supplier || '' } : {}),
      ...(exp && !form.report_number ? { report_number: exp.invoice_number || '' } : {}),
    });
  };

  const handleDeleteAttachment = async (att) => {
    if (!(await confirm({ title: 'Smazat přílohu', message: `Smazat přílohu „${att.filename}“?`, confirmLabel: 'Smazat', danger: true }))) return;
    try {
      await deleteAttachment(att.id);
      setAttachments((list) => list.filter((a) => a.id !== att.id));
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = {
        type_id: Number(form.type_id),
        date_performed: form.date_performed,
        technician: form.technician || '',
        report_number: form.report_number || '',
        result: form.result,
        defects: form.defects || '',
        defects_deadline: form.defects_deadline || '',
        defects_resolved: form.defects_resolved ? 1 : 0,
        defects_resolved_date: form.defects_resolved_date || '',
        next_due_override: form.next_due_override || '',
        expense_id: form.expense_id || null,
        note: form.note || '',
      };
      const saved = isNew ? await createInspection(payload) : await updateInspection(initial.id, payload);
      const failed = [];
      for (const file of files) {
        try {
          await uploadAttachment('inspection', saved.id, file);
        } catch (err) {
          failed.push(`${file.name}: ${err.message}`);
        }
      }
      if (failed.length) toast.error(`Revize uložena, ale některé přílohy se nepodařilo nahrát:\n${failed.join('\n')}`);
      onSaved(isNew ? 'Revize byla zaznamenána.' : 'Záznam revize byl upraven.');
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      title={isNew ? 'Zaznamenat provedenou revizi' : 'Úprava záznamu revize'}
      subtitle="Termín příští revize se dopočítá z intervalu typu revize."
      onClose={onClose}
      maxWidth="max-w-2xl"
    >
      <form onSubmit={handleSubmit} className="space-y-3.5 text-xs">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className={labelCls} htmlFor="insp-type">Typ revize / kontroly</label>
            <select id="insp-type" value={form.type_id} onChange={(e) => set({ type_id: e.target.value })} className={inputCls} required>
              <option value="" disabled>— vyberte —</option>
              {selectableTypes.map((t) => (
                <option key={t.id} value={t.id}>{t.name} ({fmtInterval(t.interval_months)})</option>
              ))}
            </select>
          </div>
          <div>
            <label className={labelCls} htmlFor="insp-date">Datum provedení</label>
            <input id="insp-date" type="date" value={form.date_performed} max={today()} onChange={(e) => set({ date_performed: e.target.value })} className={inputCls} required />
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className={labelCls} htmlFor="insp-tech">Revizní technik / firma</label>
            <input id="insp-tech" type="text" value={form.technician} onChange={(e) => set({ technician: e.target.value })} placeholder="např. Kominictví Novotný s.r.o." className={inputCls} />
          </div>
          <div>
            <label className={labelCls} htmlFor="insp-report">Číslo revizní zprávy</label>
            <input id="insp-report" type="text" value={form.report_number} onChange={(e) => set({ report_number: e.target.value })} placeholder="např. RZ-2026/014" className={inputCls} />
          </div>
        </div>

        <fieldset>
          <legend className={labelCls}>Výsledek</legend>
          <div className="flex flex-wrap gap-2">
            {Object.entries(RESULTS).map(([key, r]) => (
              <label
                key={key}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md border cursor-pointer ${form.result === key ? 'border-accent bg-accent-soft' : 'border-line-strong'}`}
              >
                <input type="radio" name="insp-result" value={key} checked={form.result === key} onChange={() => set({ result: key })} />
                <span className={`font-semibold ${r.cls}`}>{r.label}</span>
              </label>
            ))}
          </div>
        </fieldset>

        {form.result !== 'ok' && (
          <div className="p-3 rounded-md border border-warn/30 bg-warn-soft/60 space-y-3">
            <div>
              <label className={labelCls} htmlFor="insp-defects">Zjištěné závady</label>
              <textarea id="insp-defects" rows={3} value={form.defects} onChange={(e) => set({ defects: e.target.value })} placeholder="Popis závad z revizní zprávy" className={inputCls} required />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className={labelCls} htmlFor="insp-deadline">Termín odstranění</label>
                <input id="insp-deadline" type="date" value={form.defects_deadline} onChange={(e) => set({ defects_deadline: e.target.value })} className={inputCls} />
              </div>
              <div className="flex items-end gap-2 pb-2">
                <label className="flex items-center gap-1.5 font-semibold text-fg-2">
                  <input type="checkbox" checked={!!form.defects_resolved} onChange={(e) => set({ defects_resolved: e.target.checked ? 1 : 0, defects_resolved_date: e.target.checked ? (form.defects_resolved_date || today()) : '' })} />
                  Závady odstraněny
                </label>
                {!!form.defects_resolved && (
                  <input type="date" aria-label="Datum odstranění závad" value={form.defects_resolved_date} onChange={(e) => set({ defects_resolved_date: e.target.value })} className="px-2 py-1 border border-line-strong rounded-md" />
                )}
              </div>
            </div>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <span className={labelCls}>Příští revize (vypočteno)</span>
            <div className="px-3 py-2 rounded-md bg-surface-2 border border-line font-semibold text-fg">
              {form.next_due_override ? <s className="text-fg-3 mr-1">{fmtDate(computedNextDue)}</s> : null}
              {fmtDate(form.next_due_override || computedNextDue)}
            </div>
          </div>
          <div>
            <label className={labelCls} htmlFor="insp-override">Jiný termín (dle revizní zprávy)</label>
            <input id="insp-override" type="date" value={form.next_due_override} onChange={(e) => set({ next_due_override: e.target.value })} className={inputCls} />
          </div>
        </div>

        <div>
          <label className={labelCls} htmlFor="insp-expense">Navázaná faktura (výdaj „Revize a kontroly“)</label>
          <select id="insp-expense" value={form.expense_id || ''} onChange={(e) => handleExpenseChange(e.target.value)} className={inputCls}>
            <option value="">— bez vazby na výdaj —</option>
            {candidates
              .filter((c) => !c.linked_inspection_id || c.linked_inspection_id === initial.id || c.id === initial.expense_id)
              .map((c) => (
                <option key={c.id} value={c.id}>
                  {fmtDate(c.date)} • {c.description} • {c.amount.toLocaleString('cs-CZ')} Kč
                </option>
              ))}
          </select>
        </div>

        <div>
          <label className={labelCls} htmlFor="insp-note">Poznámka</label>
          <textarea id="insp-note" rows={2} value={form.note} onChange={(e) => set({ note: e.target.value })} className={inputCls} />
        </div>

        <div>
          <label className={labelCls} htmlFor="insp-files">Revizní zpráva / přílohy (PDF, foto – max. 20 MB)</label>
          {!isNew && attachments.length > 0 && (
            <div className="mb-2"><AttachmentLinks attachments={attachments} onDelete={handleDeleteAttachment} /></div>
          )}
          <input
            id="insp-files"
            type="file"
            multiple
            accept=".pdf,image/*,.doc,.docx"
            onChange={(e) => setFiles(Array.from(e.target.files || []))}
            className="block w-full text-xs file:mr-3 file:px-3 file:py-1.5 file:rounded-lg file:border-0 file:bg-accent-soft file:text-accent file:font-semibold"
          />
        </div>

        <div className="flex justify-end gap-2 pt-2">
          <button type="button" onClick={onClose} className="btn">
            Zrušit
          </button>
          <button type="submit" disabled={saving} className="btn btn-primary disabled:opacity-60">
            {saving ? 'Ukládám…' : 'Uložit revizi'}
          </button>
        </div>
      </form>
    </Modal>
  );
}

// ------------------------------------------------------------------
// Správa typů revizí
// ------------------------------------------------------------------
function TypesManager({ types, onClose, onChanged }) {
  const [rows, setRows] = useState(types.map((t) => ({ ...t })));
  const [newType, setNewType] = useState({ name: '', interval_months: 12, legal_basis: '', note: '', active: 1 });

  useEffect(() => setRows(types.map((t) => ({ ...t }))), [types]);

  const patchRow = (id, patch) => setRows((rs) => rs.map((r) => (r.id === id ? { ...r, ...patch } : r)));

  const saveRow = async (row) => {
    try {
      await updateInspectionType(row.id, {
        name: row.name,
        interval_months: Number(row.interval_months),
        legal_basis: row.legal_basis || '',
        note: row.note || '',
        active: row.active ? 1 : 0,
        sort_order: row.sort_order,
      });
      onChanged();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const removeRow = async (row) => {
    if (!(await confirm({ title: 'Smazat typ revize', message: `Smazat typ revize „${row.name}“?`, confirmLabel: 'Smazat', danger: true }))) return;
    try {
      await deleteInspectionType(row.id);
      onChanged();
    } catch (err) {
      toast.error(err.message);
    }
  };

  const addType = async (e) => {
    e.preventDefault();
    try {
      await createInspectionType({ ...newType, interval_months: Number(newType.interval_months), sort_order: 200 });
      setNewType({ name: '', interval_months: 12, legal_basis: '', note: '', active: 1 });
      onChanged();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const isDirty = (row) => {
    const orig = types.find((t) => t.id === row.id);
    return orig && ['name', 'interval_months', 'legal_basis', 'note', 'active'].some((k) => String(orig[k] ?? '') !== String(row[k] ?? ''));
  };

  return (
    <Modal
      title="Typy revizí a intervaly"
      subtitle="Výchozí intervaly jsou orientační – upravte je podle revizních zpráv a technika. Neaktivní typy se nesledují."
      onClose={onClose}
      maxWidth="max-w-4xl"
    >
      <div className="overflow-x-auto">
        <table className="w-full text-xs text-left">
          <thead>
            <tr className="border-b border-line text-fg-2 font-semibold">
              <th className="py-2 px-2">Sledovat</th>
              <th className="py-2 px-2">Název</th>
              <th className="py-2 px-2">Interval (měs.)</th>
              <th className="py-2 px-2">Předpis</th>
              <th className="py-2 px-2">Poznámka</th>
              <th className="py-2 px-2"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows.map((row) => (
              <tr key={row.id} className={row.active ? '' : 'opacity-60'}>
                <td className="py-2 px-2 text-center">
                  <input type="checkbox" aria-label={`Sledovat ${row.name}`} checked={!!row.active} onChange={(e) => patchRow(row.id, { active: e.target.checked ? 1 : 0 })} />
                </td>
                <td className="py-2 px-2 min-w-[200px]">
                  <input type="text" aria-label="Název" value={row.name} onChange={(e) => patchRow(row.id, { name: e.target.value })} className="w-full px-2 py-1 border border-line-strong rounded-md" />
                </td>
                <td className="py-2 px-2 w-24">
                  <input type="number" min="1" max="240" aria-label="Interval v měsících" value={row.interval_months} onChange={(e) => patchRow(row.id, { interval_months: e.target.value })} className="w-20 px-2 py-1 border border-line-strong rounded-md" />
                  <div className="text-3xs text-fg-3 mt-0.5">{fmtInterval(Number(row.interval_months) || 1)}</div>
                </td>
                <td className="py-2 px-2 min-w-[140px]">
                  <input type="text" aria-label="Předpis" value={row.legal_basis || ''} onChange={(e) => patchRow(row.id, { legal_basis: e.target.value })} className="w-full px-2 py-1 border border-line-strong rounded-md" />
                </td>
                <td className="py-2 px-2 min-w-[200px]">
                  <input type="text" aria-label="Poznámka" value={row.note || ''} onChange={(e) => patchRow(row.id, { note: e.target.value })} className="w-full px-2 py-1 border border-line-strong rounded-md" />
                </td>
                <td className="py-2 px-2 whitespace-nowrap">
                  <button type="button" onClick={() => saveRow(row)} disabled={!isDirty(row)} className="btn btn-primary btn-sm disabled:opacity-30 mr-1">
                    Uložit
                  </button>
                  <button
                    type="button"
                    onClick={() => removeRow(row)}
                    disabled={row.inspections_count > 0}
                    title={row.inspections_count > 0 ? 'Typ má záznamy revizí – lze jej jen deaktivovat' : 'Smazat typ'}
                    className="p-1 text-fg-3 hover:text-bad disabled:opacity-30"
                    aria-label={`Smazat typ ${row.name}`}
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <form onSubmit={addType} className="mt-4 p-3 rounded-md bg-surface-2 border border-line grid grid-cols-1 sm:grid-cols-[2fr_100px_1fr_auto] gap-2 items-end text-xs">
        <div>
          <label className={labelCls} htmlFor="nt-name">Nový typ revize</label>
          <input id="nt-name" type="text" value={newType.name} onChange={(e) => setNewType({ ...newType, name: e.target.value })} placeholder="např. Revize vodoměrů" className={inputCls} required />
        </div>
        <div>
          <label className={labelCls} htmlFor="nt-int">Interval (měs.)</label>
          <input id="nt-int" type="number" min="1" max="240" value={newType.interval_months} onChange={(e) => setNewType({ ...newType, interval_months: e.target.value })} className={inputCls} required />
        </div>
        <div>
          <label className={labelCls} htmlFor="nt-legal">Předpis</label>
          <input id="nt-legal" type="text" value={newType.legal_basis} onChange={(e) => setNewType({ ...newType, legal_basis: e.target.value })} className={inputCls} />
        </div>
        <button type="submit" className="btn btn-primary">
          <Plus className="w-4 h-4" /> Přidat
        </button>
      </form>
    </Modal>
  );
}

// ------------------------------------------------------------------
// Hlavní pohled
// ------------------------------------------------------------------
const EMPTY_LIST = [];

export default function InspectionsView() {
  const [historyType, setHistoryType] = useState('');
  const [formData, setFormData] = useState(null);
  const [typesOpen, setTypesOpen] = useState(false);
  const [resolveModal, setResolveModal] = useState(null);
  const [resolveDate, setResolveDate] = useState(today());
  const [resolveNote, setResolveNote] = useState('');
  const [msg, setMsg] = useState('');

  const base = useApi('inspections/overview', async () => {
    const [ov, ts] = await Promise.all([getInspectionsOverview(), getInspectionTypes()]);
    return { ov, ts };
  });
  const hist = useApi(
    `inspections/history/${historyType || 'all'}`,
    () => getInspections(historyType || undefined),
    [historyType],
    { keepPreviousData: true }
  );
  const overview = base.data?.ov ?? null;
  const types = base.data?.ts ?? EMPTY_LIST;
  const history = hist.data ?? EMPTY_LIST;
  const loading = base.loading || hist.loading;
  const loadErr = base.error || hist.error;
  const error = loadErr ? loadErr.message : null;
  const loadAll = () => {
    base.reload().catch(() => {});
    hist.reload().catch(() => {});
  };

  const flash = (text) => {
    setMsg(text);
    setTimeout(() => setMsg(''), 4000);
  };

  const afterChange = (text) => {
    if (text) flash(text);
    invalidate('inspections', 'dashboard', 'expenses');
  };

  const openNew = (typeId = '') =>
    setFormData({
      type_id: typeId ? String(typeId) : '',
      date_performed: today(),
      technician: '',
      report_number: '',
      result: 'ok',
      defects: '',
      defects_deadline: '',
      defects_resolved: 0,
      defects_resolved_date: '',
      next_due_override: '',
      expense_id: null,
      note: '',
      attachments: [],
    });

  const openEdit = (insp) =>
    setFormData({
      ...insp,
      type_id: String(insp.type_id),
      technician: insp.technician || '',
      report_number: insp.report_number || '',
      defects: insp.defects || '',
      defects_deadline: insp.defects_deadline || '',
      defects_resolved_date: insp.defects_resolved_date || '',
      next_due_override: insp.next_due_override || '',
      note: insp.note || '',
    });

  const handleDelete = async (insp) => {
    if (!(await confirm({ title: 'Smazat záznam revize', message: `Opravdu smazat záznam revize „${insp.type_name}“ ze dne ${fmtDate(insp.date_performed)} včetně příloh?`, confirmLabel: 'Smazat', danger: true }))) return;
    try {
      await deleteInspection(insp.id);
      afterChange('Záznam revize byl smazán.');
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const handleResolve = async (e) => {
    e.preventDefault();
    try {
      await resolveInspectionDefects(resolveModal.id, { resolved_date: resolveDate, note: resolveNote });
      setResolveModal(null);
      afterChange('Závady byly označeny jako odstraněné.');
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  if (loading && !overview) {
    return (
      <div className="flex items-center justify-center p-12 text-fg-3">
        <Clock className="w-6 h-6 animate-spin mr-2 text-accent" /> Načítám revize…
      </div>
    );
  }

  if (error) {
    return (
      <div className="p-6 bg-bad-soft border border-bad/30 rounded-md text-bad">
        <p className="font-semibold">Chyba při načítání revizí:</p>
        <p className="text-sm">{error}</p>
        <button onClick={loadAll} className="btn btn-danger-solid mt-3">Zkusit znovu</button>
      </div>
    );
  }

  const { counts, items, open_defects, overdue_defects, warn_days } = overview;
  const openDefectRows = history.filter((h) => h.has_open_defects);

  const stats = [
    { key: 'overdue', label: 'Po termínu', value: counts.overdue, tone: counts.overdue ? 'bad' : undefined, note: 'revize, které měly proběhnout' },
    { key: 'soon', label: `Do ${warn_days} dní`, value: counts.soon, tone: counts.soon ? 'warn' : undefined, note: 'čas objednat technika' },
    { key: 'missing', label: 'Bez záznamu', value: counts.missing, note: 'zadejte poslední provedenou' },
    {
      key: 'defects',
      label: 'Neodstraněné závady',
      value: open_defects,
      tone: overdue_defects ? 'bad' : open_defects ? 'warn' : undefined,
      note: overdue_defects ? `${overdue_defects} po termínu odstranění` : 'ze všech revizí',
    },
  ];

  return (
    <div className="space-y-6">
      {msg && <Notice kind="ok" onClose={() => setMsg('')}>{msg}</Notice>}

      <div>
        <PageHeader
          title="Revize a termíny"
          meta="Zákonné revize a kontroly společných zařízení domu, závady a příští termíny"
          actions={
            <>
              <button onClick={() => setTypesOpen(true)} className="btn">
                <Settings2 className="w-4 h-4" /> Typy revizí a intervaly
              </button>
              <button onClick={() => openNew()} className="btn btn-primary">
                <Plus className="w-4 h-4" /> Zaznamenat revizi
              </button>
            </>
          }
        />
        <StatRow items={stats} />
      </div>

      {/* Přehled sledovaných revizí */}
      <div className="panel p-6">
        <h2 className="text-base font-semibold text-fg mb-4">Sledované revize</h2>
        {items.length === 0 ? (
          <p className="text-sm text-fg-3 italic">Nesledujete žádný typ revize. Aktivujte je v „Typy revizí a intervaly“.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-line bg-surface-2 text-fg-2 font-semibold">
                  <th className="py-3 px-3">Stav</th>
                  <th className="py-3 px-3">Revize / kontrola</th>
                  <th className="py-3 px-3">Interval</th>
                  <th className="py-3 px-3">Poslední provedení</th>
                  <th className="py-3 px-3">Příští termín</th>
                  <th className="py-3 px-3 text-center">Akce</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {items.map((it) => (
                  <tr key={it.type.id} className="hover:bg-surface-2/70">
                    <td className="py-3 px-3"><StatusBadge status={it.status} /></td>
                    <td className="py-3 px-3">
                      <div className="font-semibold text-fg">{it.type.name}</div>
                      <div className="text-2xs text-fg-3">{it.type.legal_basis}</div>
                      {it.open_defects.length > 0 && (
                        <div className="mt-1 inline-flex items-center gap-1 text-2xs font-semibold text-warn">
                          <AlertTriangle className="w-3.5 h-3.5" /> {it.open_defects.length}× neodstraněné závady
                        </div>
                      )}
                    </td>
                    <td className="py-3 px-3 whitespace-nowrap text-fg-2">{fmtInterval(it.type.interval_months)}</td>
                    <td className="py-3 px-3">
                      {it.last_inspection ? (
                        <>
                          <div className="font-medium text-fg">{fmtDate(it.last_inspection.date_performed)}</div>
                          <div className="text-2xs text-fg-3">
                            {it.last_inspection.technician || '—'} •{' '}
                            <span className={RESULTS[it.last_inspection.result]?.cls}>{RESULTS[it.last_inspection.result]?.label}</span>
                          </div>
                        </>
                      ) : (
                        <span className="text-fg-3 italic">zatím nezadáno</span>
                      )}
                    </td>
                    <td className="py-3 px-3 whitespace-nowrap">
                      <div className="font-semibold text-fg">{fmtDate(it.next_due)}</div>
                      <div className={`text-2xs ${it.status === 'overdue' ? 'text-bad font-semibold' : it.status === 'soon' ? 'text-warn' : 'text-fg-3'}`}>
                        {fmtDays(it.days_left)}
                      </div>
                    </td>
                    <td className="py-3 px-3 text-center whitespace-nowrap">
                      <button onClick={() => openNew(it.type.id)} className="btn btn-sm mr-1">
                        <Plus className="w-3.5 h-3.5 inline -mt-0.5" /> Zaznamenat
                      </button>
                      <button onClick={() => setHistoryType(String(it.type.id))} className="icon-btn align-middle" title="Zobrazit historii" aria-label={`Historie ${it.type.name}`}>
                        <History className="w-4 h-4" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Neodstraněné závady */}
      {openDefectRows.length > 0 && !historyType && (
        <div className="bg-surface border border-warn/30 rounded-md p-6">
          <h2 className="text-base font-semibold text-fg mb-3">
            Závady k odstranění
          </h2>
          <ul className="divide-y divide-line">
            {openDefectRows.map((d) => {
              const late = d.defects_deadline && d.defects_deadline < today();
              return (
                <li key={d.id} className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
                  <div>
                    <div className="font-semibold text-fg">{d.type_name} <span className="font-normal text-fg-3">({fmtDate(d.date_performed)})</span></div>
                    <div className="text-fg-2 whitespace-pre-line">{d.defects}</div>
                    {d.defects_deadline && (
                      <div className={`mt-0.5 ${late ? 'text-bad font-semibold' : 'text-fg-3'}`}>
                        Termín odstranění: {fmtDate(d.defects_deadline)}{late ? ' – po termínu!' : ''}
                      </div>
                    )}
                  </div>
                  <button
                    onClick={() => { setResolveModal(d); setResolveDate(today()); setResolveNote(''); }}
                    className="shrink-0 px-3 py-1.5 rounded-md bg-ok hover:bg-ok text-surface font-semibold"
                  >
                    Označit jako odstraněné
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {/* Historie revizí */}
      <div className="panel p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <h2 className="text-base font-semibold text-fg">Historie revizí</h2>
          <select value={historyType} onChange={(e) => setHistoryType(e.target.value)} aria-label="Filtr typu revize" className="px-2.5 py-1.5 border border-line-strong rounded-md text-xs bg-surface">
            <option value="">Všechny typy</option>
            {types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-line bg-surface-2 text-fg-2 font-semibold">
                <th className="py-3 px-3">Datum</th>
                <th className="py-3 px-3">Typ</th>
                <th className="py-3 px-3">Technik / č. zprávy</th>
                <th className="py-3 px-3">Výsledek</th>
                <th className="py-3 px-3">Příští</th>
                <th className="py-3 px-3">Přílohy</th>
                <th className="py-3 px-3">Faktura</th>
                <th className="py-3 px-2 text-center">Akce</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {history.length === 0 ? (
                <tr><td colSpan="8" className="py-8 text-center text-fg-3 italic">Zatím žádné záznamy revizí.</td></tr>
              ) : (
                history.map((h) => (
                  <tr key={h.id} className="hover:bg-surface-2/70 align-top">
                    <td className="py-3 px-3 font-medium text-fg-2 whitespace-nowrap">{fmtDate(h.date_performed)}</td>
                    <td className="py-3 px-3 text-fg">{h.type_name}</td>
                    <td className="py-3 px-3">
                      <div className="text-fg-2">{h.technician || '—'}</div>
                      {h.report_number && <div className="text-2xs text-fg-3">{h.report_number}</div>}
                    </td>
                    <td className="py-3 px-3">
                      <span className={`font-semibold ${RESULTS[h.result]?.cls}`}>{RESULTS[h.result]?.label}</span>
                      {h.result !== 'ok' && (
                        <div className={`text-2xs ${h.defects_resolved ? 'text-ok' : 'text-warn'}`}>
                          {h.defects_resolved ? `odstraněno ${fmtDate(h.defects_resolved_date)}` : 'závady neodstraněny'}
                        </div>
                      )}
                    </td>
                    <td className="py-3 px-3 whitespace-nowrap text-fg-2">{fmtDate(h.next_due)}</td>
                    <td className="py-3 px-3"><AttachmentLinks attachments={h.attachments} /></td>
                    <td className="py-3 px-3 text-fg-2">
                      {h.expense_id ? (
                        <span title={h.expense_description}>{(h.expense_amount || 0).toLocaleString('cs-CZ')} Kč</span>
                      ) : <span className="text-fg-3">—</span>}
                    </td>
                    <td className="py-3 px-2 text-center whitespace-nowrap">
                      <button onClick={() => openEdit(h)} className="p-1 text-fg-3 hover:text-accent" aria-label="Upravit záznam"><Edit3 className="w-4 h-4" /></button>
                      <button onClick={() => handleDelete(h)} className="p-1 text-fg-3 hover:text-bad" aria-label="Smazat záznam"><Trash2 className="w-4 h-4" /></button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <p className="text-2xs text-fg-3">
        Intervaly revizí jsou výchozí orientační hodnoty. Konkrétní lhůty se mohou lišit podle typu zařízení, prostředí a revizní zprávy – ověřte je u revizního technika.
      </p>

      {formData && (
        <InspectionForm
          initial={formData}
          types={types}
          onClose={() => setFormData(null)}
          onSaved={(text) => { setFormData(null); afterChange(text); }}
        />
      )}

      {typesOpen && <TypesManager types={types} onClose={() => setTypesOpen(false)} onChanged={() => afterChange()} />}

      {resolveModal && (
        <Modal title="Odstranění závad" subtitle={`${resolveModal.type_name} ze dne ${fmtDate(resolveModal.date_performed)}`} onClose={() => setResolveModal(null)}>
          <form onSubmit={handleResolve} className="space-y-3 text-xs">
            <div className="p-3 rounded-md bg-surface-2 border border-line whitespace-pre-line text-fg-2">{resolveModal.defects}</div>
            <div>
              <label className={labelCls} htmlFor="res-date">Datum odstranění</label>
              <input id="res-date" type="date" value={resolveDate} onChange={(e) => setResolveDate(e.target.value)} className={inputCls} required />
            </div>
            <div>
              <label className={labelCls} htmlFor="res-note">Jak bylo odstraněno (nepovinné)</label>
              <input id="res-note" type="text" value={resolveNote} onChange={(e) => setResolveNote(e.target.value)} placeholder="např. vyměněna dvířka – firma XY" className={inputCls} />
            </div>
            <div className="flex justify-end gap-2 pt-1">
              <button type="button" onClick={() => setResolveModal(null)} className="btn">Zrušit</button>
              <button type="submit" className="px-4 py-2 rounded-md bg-ok hover:bg-ok text-surface font-semibold">Potvrdit</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
