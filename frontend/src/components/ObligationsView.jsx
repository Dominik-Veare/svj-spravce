import React, { useMemo, useState } from 'react';
import { Plus, Check, CalendarPlus, HelpCircle, Edit3, Trash2, RotateCcw, MessageSquare, ChevronRight } from 'lucide-react';
import Modal from './Modal';
import { toast } from '../ui/toast';
import { confirm } from '../ui/ConfirmDialog';
import { useApi, invalidate } from '../lib/useApi';
import { saveTextFile } from '../lib/desktop';
import {
  getObligations,
  setObligationStatus,
  clearObligationStatus,
  createObligationCustom,
  updateObligationCustom,
  deleteObligationCustom,
  completeObligationCustom,
  undoObligationCustom,
} from '../api';
import PageHeader from '../design/PageHeader';
import StatRow from '../design/StatRow';
import Notice from '../design/Notice';
import YearSwitch from '../design/YearSwitch';

/**
 * Kalendář povinností SVJ – roční přehled zákonných a vlastních termínů.
 * onNavigate(target) je volitelný: bez něj se prolinky na jiné obrazovky nezobrazují.
 * Cíle prolinků: 'meetings' | 'settlement' | 'accounting' | 'inspections' | 'documents' | 'expenses' | 'settings'.
 */

const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};
const fmtDate = (iso) => {
  if (!iso) return '—';
  const [y, m, d] = iso.split('-').map(Number);
  return `${d}. ${m}. ${y}`;
};
const fmtDays = (days) => {
  if (days === null || days === undefined) return '';
  if (days < 0) return `${Math.abs(days)} dní po termínu`;
  if (days === 0) return 'dnes';
  return `za ${days} dní`;
};

const STATUS = {
  overdue: { label: 'Po termínu', cls: 'status-bad' },
  soon: { label: 'Blíží se', cls: 'status-warn' },
  pending: { label: 'Nesplněno', cls: 'status-muted' },
  done: { label: 'Splněno', cls: 'status-ok' },
  not_required: { label: 'Není povinné', cls: 'status-muted' },
  info: { label: 'Informace', cls: 'status-muted' },
};
// Nápověda do poznámky u ručního stavu
const NOTE_PLACEHOLDER = {
  statements_publication: 'např. podáno přes justice.cz, č. j. …',
  insurance: 'např. pojistka č. 123456789, platnost do 31. 12. 2027',
  chairman_term: 'např. zvolen per rollam 10. 3., návrh na zápis do rejstříku podán …',
  budget: 'např. schváleno per rollam / mimo evidenci …',
  budget_current: 'např. schváleno per rollam / mimo evidenci …',
  chairman_limit: 'např. havárie vodovodu / krytý rozpočtem, usnesení ze dne …',
};

const KIND_LABEL = { builtin: 'Povinnost SVJ', inspection: 'Revize', custom: 'Vlastní termín', document: 'Dokument' };
const RECURRENCE = { none: 'Neopakuje se', yearly: 'Každý rok', months: 'Každých N měsíců' };

const inputCls = 'w-full px-2.5 py-1.5 border border-line-strong rounded-md text-ui bg-surface text-fg';

// ------------------------------------------------------------------
// Export do kalendáře (.ics)
// ------------------------------------------------------------------
const icsEscape = (s) => String(s || '').replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n');
const icsFold = (line) => {
  const out = [];
  let rest = line;
  while (rest.length > 73) {
    out.push(rest.slice(0, 73));
    rest = ` ${rest.slice(73)}`;
  }
  out.push(rest);
  return out.join('\r\n');
};
function buildIcs(items, year) {
  const stamp = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d{3}/, '');
  const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//SVJ Spravce//Kalendar povinnosti//CS', 'CALSCALE:GREGORIAN',
    `X-WR-CALNAME:Povinnosti SVJ ${year}`];
  for (const it of items) {
    if (!it.due_date || it.status === 'info') continue;
    const d = it.due_date.replace(/-/g, '');
    const [y, m, day] = it.due_date.split('-').map(Number);
    const next = new Date(y, m - 1, day + 1);
    const end = `${next.getFullYear()}${String(next.getMonth() + 1).padStart(2, '0')}${String(next.getDate()).padStart(2, '0')}`;
    const desc = [it.detail, it.warning, it.help, STATUS[it.status] ? `Stav: ${STATUS[it.status].label}` : ''].filter(Boolean).join('\n');
    lines.push(
      'BEGIN:VEVENT',
      `UID:${it.id}-${year}@svj-spravce`,
      `DTSTAMP:${stamp}`,
      `DTSTART;VALUE=DATE:${d}`,
      `DTEND;VALUE=DATE:${end}`,
      icsFold(`SUMMARY:${icsEscape(it.title)}`),
      icsFold(`DESCRIPTION:${icsEscape(desc)}`),
      'END:VEVENT',
    );
  }
  lines.push('END:VCALENDAR');
  return `${lines.join('\r\n')}\r\n`;
}

// ------------------------------------------------------------------
// Ruční stav vestavěné povinnosti
// ------------------------------------------------------------------
function StatusForm({ item, initialMode, onClose }) {
  const modes = item.manual_modes || [];
  const autoDone = item.auto_status === 'done';
  const [status, setStatus] = useState(
    initialMode || item.manual?.status || (autoDone || !modes.includes('done') ? 'note' : 'done'),
  );
  const [doneDate, setDoneDate] = useState(item.manual?.done_date || todayIso());
  const [note, setNote] = useState(item.manual?.note || '');
  const [saving, setSaving] = useState(false);

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      await setObligationStatus({
        code: item.code,
        year: item.year,
        status,
        done_date: status === 'done' ? doneDate : '',
        note,
      });
      toast.success('Uloženo.');
      invalidate('obligations');
      onClose();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  const clear = async () => {
    try {
      await clearObligationStatus(item.code, item.year);
      toast.success('Ruční stav byl zrušen.');
      invalidate('obligations');
      onClose();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  return (
    <Modal
      title={item.title}
      subtitle={item.manual_only ? 'Splnění se eviduje ručně.' : 'Automatické vyhodnocení lze ručně potvrdit nebo doplnit poznámkou.'}
      onClose={onClose}
      maxWidth="max-w-md"
    >
      <form onSubmit={save} className="space-y-3 text-ui">
        <fieldset className="space-y-1.5">
          <legend className="label mb-1">Stav</legend>
          {modes.includes('done') && !autoDone && (
            <label className="flex items-center gap-2">
              <input type="radio" name="st" checked={status === 'done'} onChange={() => setStatus('done')} />
              {item.manual_only ? 'Splněno' : 'Splněno (potvrzeno ručně)'}
            </label>
          )}
          {modes.includes('not_required') && (
            <label className="flex items-center gap-2">
              <input type="radio" name="st" checked={status === 'not_required'} onChange={() => setStatus('not_required')} />
              Není povinné
            </label>
          )}
          <label className="flex items-center gap-2">
            <input type="radio" name="st" checked={status === 'note'} onChange={() => setStatus('note')} />
            Jen poznámka (stav se vyhodnocuje {item.manual_only ? 'podle termínu' : 'automaticky'})
          </label>
        </fieldset>
        {status === 'not_required' && item.code === 'tax_return' && (
          <p className="text-xs text-fg-3">
            SVJ, které má jen příspěvky vlastníků a úroky, přiznání obvykle nepodává. Povinné je např. při příjmu z pronájmu společných částí.
          </p>
        )}
        {status === 'done' && (
          <label className="block">
            <span className="label block mb-1">Datum splnění</span>
            <input type="date" value={doneDate} onChange={(e) => setDoneDate(e.target.value)} className={inputCls} required />
          </label>
        )}
        <label className="block">
          <span className="label block mb-1">Poznámka</span>
          <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={3} className={inputCls}
            placeholder={NOTE_PLACEHOLDER[item.code] || ''} />
        </label>
        <div className="flex justify-between gap-2 pt-2">
          <div>
            {item.manual && <button type="button" onClick={clear} className="btn btn-danger">Zrušit ruční stav</button>}
          </div>
          <div className="flex gap-2">
            <button type="button" onClick={onClose} className="btn">Zrušit</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>Uložit</button>
          </div>
        </div>
      </form>
    </Modal>
  );
}

// ------------------------------------------------------------------
// Vlastní termín – formulář a odškrtnutí
// ------------------------------------------------------------------
const EMPTY_CUSTOM = { title: '', due_date: '', recurrence: 'none', interval_months: 6, note: '', remind_days: 30 };

function CustomForm({ initial, onClose }) {
  const isNew = !initial.id;
  const [form, setForm] = useState({ ...EMPTY_CUSTOM, ...initial, interval_months: initial.interval_months || 6 });
  const [saving, setSaving] = useState(false);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    const payload = {
      title: form.title,
      due_date: form.due_date,
      recurrence: form.recurrence,
      interval_months: form.recurrence === 'months' ? Number(form.interval_months) : null,
      note: form.note,
      remind_days: Number(form.remind_days) || 0,
    };
    try {
      if (isNew) await createObligationCustom(payload);
      else await updateObligationCustom(initial.id, payload);
      toast.success(isNew ? 'Termín byl přidán.' : 'Termín byl upraven.');
      invalidate('obligations');
      onClose();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      title={isNew ? 'Nový termín' : 'Upravit termín'}
      subtitle="Např. konec pojistky, výročí smlouvy, odečet vodoměrů."
      onClose={onClose}
      maxWidth="max-w-md"
    >
      <form onSubmit={save} className="space-y-3 text-ui">
        <label className="block">
          <span className="label block mb-1">Název</span>
          <input value={form.title} onChange={(e) => set({ title: e.target.value })} className={inputCls} required autoFocus />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="block">
            <span className="label block mb-1">Datum</span>
            <input type="date" value={form.due_date} onChange={(e) => set({ due_date: e.target.value })} className={inputCls} required />
          </label>
          <label className="block">
            <span className="label block mb-1">Upozornit dní předem</span>
            <input type="number" min={0} max={365} value={form.remind_days}
              onChange={(e) => set({ remind_days: e.target.value })} className={inputCls} />
          </label>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <label className="block">
            <span className="label block mb-1">Opakování</span>
            <select value={form.recurrence} onChange={(e) => set({ recurrence: e.target.value })} className={inputCls}>
              {Object.entries(RECURRENCE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          {form.recurrence === 'months' && (
            <label className="block">
              <span className="label block mb-1">Počet měsíců</span>
              <input type="number" min={1} max={240} value={form.interval_months}
                onChange={(e) => set({ interval_months: e.target.value })} className={inputCls} required />
            </label>
          )}
        </div>
        <label className="block">
          <span className="label block mb-1">Poznámka</span>
          <textarea value={form.note || ''} onChange={(e) => set({ note: e.target.value })} rows={2} className={inputCls} />
        </label>
        {form.recurrence !== 'none' && (
          <p className="text-xs text-fg-3">Po odškrtnutí se automaticky vytvoří další výskyt.</p>
        )}
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" onClick={onClose} className="btn">Zrušit</button>
          <button type="submit" className="btn btn-primary" disabled={saving}>{isNew ? 'Přidat' : 'Uložit'}</button>
        </div>
      </form>
    </Modal>
  );
}

function CompleteCustom({ item, onClose }) {
  const c = item.custom;
  const [doneDate, setDoneDate] = useState(todayIso());
  const [note, setNote] = useState('');
  const save = async (e) => {
    e.preventDefault();
    try {
      const res = await completeObligationCustom(c.id, { done_date: doneDate, note });
      toast.success(res.next ? `Splněno. Další termín: ${fmtDate(res.next.due_date)}.` : 'Splněno.');
      invalidate('obligations');
      onClose();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };
  return (
    <Modal title={c.title} subtitle={`Termín ${fmtDate(c.due_date)}`} onClose={onClose} maxWidth="max-w-md">
      <form onSubmit={save} className="space-y-3 text-ui">
        <label className="block">
          <span className="label block mb-1">Datum splnění</span>
          <input type="date" value={doneDate} onChange={(e) => setDoneDate(e.target.value)} className={inputCls} required />
        </label>
        <label className="block">
          <span className="label block mb-1">Poznámka</span>
          <input value={note} onChange={(e) => setNote(e.target.value)} className={inputCls} />
        </label>
        {c.recurrence !== 'none' && !c.next_id && (
          <p className="text-xs text-fg-3">Vytvoří se další výskyt ({RECURRENCE[c.recurrence].toLowerCase()}{c.recurrence === 'months' ? `: ${c.interval_months}` : ''}).</p>
        )}
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" onClick={onClose} className="btn">Zrušit</button>
          <button type="submit" className="btn btn-primary">Odškrtnout</button>
        </div>
      </form>
    </Modal>
  );
}

// ------------------------------------------------------------------
// Obrazovka
// ------------------------------------------------------------------
export default function ObligationsView({ onNavigate }) {
  const [year, setYear] = useState(() => new Date().getFullYear());
  const [hideDone, setHideDone] = useState(false);
  const [helpOpen, setHelpOpen] = useState({});
  const [statusItem, setStatusItem] = useState(null); // { item, mode }
  const [customForm, setCustomForm] = useState(null);
  const [completeItem, setCompleteItem] = useState(null);

  const { data, loading, error, reload } = useApi(`obligations/${year}`, () => getObligations(year), [year], { keepPreviousData: true });

  const items = useMemo(() => {
    const list = data?.items || [];
    return hideDone ? list.filter((i) => !['done', 'not_required'].includes(i.status)) : list;
  }, [data, hideDone]);

  if (loading && !data) {
    return <div className="py-16 text-center text-sm text-fg-3">Načítám povinnosti…</div>;
  }
  if (error && !data) {
    return (
      <div className="panel p-6">
        <p className="font-semibold text-bad">Kalendář povinností se nepodařilo načíst</p>
        <p className="text-sm text-fg-2 mt-1">{error.message}</p>
        <button onClick={() => reload().catch(() => {})} className="btn mt-3">Zkusit znovu</button>
      </div>
    );
  }

  const c = data.counts || {};
  const kpis = [
    { label: 'Splněno', value: `${c.done || 0}`, tone: 'ok',
      note: c.not_required ? `dalších ${c.not_required} není povinné` : `z ${data.items.filter((i) => i.status !== 'info').length} položek` },
    { label: 'Blíží se', value: `${c.soon || 0}`, tone: c.soon ? 'warn' : undefined, note: 'do 30 dní, shromáždění od 1. 10.' },
    { label: 'Po termínu', value: `${c.overdue || 0}`, tone: c.overdue ? 'bad' : undefined, note: c.overdue ? 'vyžaduje pozornost' : 'nic po termínu' },
    { label: 'Nesplněno', value: `${c.pending || 0}`, tone: 'muted', note: 'termín je ještě daleko' },
  ];

  const exportIcs = async () => {
    try {
      const saved = await saveTextFile(`povinnosti-svj-${year}.ics`, buildIcs(data.items, year), 'text/calendar;charset=utf-8');
      if (saved) toast.success('Kalendář byl uložen. Otevřete ho v Outlooku nebo Google Kalendáři.');
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const handleUndo = async (it) => {
    try {
      await undoObligationCustom(it.custom.id);
      invalidate('obligations');
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const handleDelete = async (it) => {
    if (!(await confirm({
      title: 'Smazat termín',
      message: `Smazat termín „${it.title}“ (${fmtDate(it.due_date)})? Další výskyty zůstanou.`,
      confirmLabel: 'Smazat',
      danger: true,
    }))) return;
    try {
      await deleteObligationCustom(it.custom.id);
      invalidate('obligations');
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <PageHeader
          title="Kalendář povinností"
          meta={`Rok ${year} · zákonné povinnosti SVJ, revize a vlastní termíny · lhůty jsou orientační, ověřte ve stanovách`}
          actions={
            <>
              <YearSwitch year={year} onChange={setYear} />
              <button onClick={exportIcs} className="btn" disabled={!data.items.some((i) => i.due_date)}>
                <CalendarPlus /> Export do kalendáře
              </button>
              <button onClick={() => setCustomForm({})} className="btn btn-primary">
                <Plus /> Přidat termín
              </button>
            </>
          }
        />
        <StatRow items={kpis} />
      </div>

      {data.meetings_available === false && (
        <Notice kind="info">
          Evidence shromáždění zatím není k dispozici – shromáždění, zápisy a schválení závěrky nelze ověřit automaticky. Lze je potvrdit ručně.
        </Notice>
      )}

      <div className="flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold">Povinnosti podle termínu</h2>
        <label className="inline-flex items-center gap-2 text-ui text-fg-2">
          <input type="checkbox" checked={hideDone} onChange={(e) => setHideDone(e.target.checked)} />
          Skrýt splněné
        </label>
      </div>

      {items.length === 0 ? (
        <div className="panel p-6 text-center text-sm text-fg-3">Žádné nesplněné povinnosti.</div>
      ) : (
        <div className="panel overflow-x-auto">
          <table className="table">
            <thead>
              <tr>
                <th className="whitespace-nowrap">Termín</th>
                <th>Povinnost</th>
                <th>Stav</th>
                <th className="text-right">Akce</th>
              </tr>
            </thead>
            <tbody>
              {items.map((it) => {
                const st = STATUS[it.status] || STATUS.pending;
                const open = !!helpOpen[it.id];
                const canManual = (it.manual_modes || []).length > 0;
                const isCustom = it.kind === 'custom';
                const links = onNavigate ? it.links || [] : [];
                return (
                  <React.Fragment key={it.id}>
                    <tr>
                      <td className="whitespace-nowrap align-top tabular-nums">
                        <div className="font-medium">{it.due_date ? fmtDate(it.due_date) : '—'}</div>
                        {it.due_date && !['done', 'not_required', 'info'].includes(it.status) && (
                          <div className={`text-2xs ${it.status === 'overdue' ? 'text-bad' : it.status === 'soon' ? 'text-warn' : 'text-fg-3'}`}>
                            {fmtDays(it.days_left)}
                          </div>
                        )}
                        {it.recommended_deadline && <div className="text-2xs text-fg-3">doporučení</div>}
                      </td>
                      <td className="align-top min-w-[260px]">
                        <div className="flex items-start gap-1.5">
                          <span className="font-medium">{it.title}</span>
                          {it.help && (
                            <button
                              type="button"
                              onClick={() => setHelpOpen((h) => ({ ...h, [it.id]: !open }))}
                              className="text-fg-3 hover:text-fg mt-0.5"
                              aria-expanded={open}
                              aria-label={open ? 'Skrýt nápovědu' : 'Zobrazit nápovědu'}
                              title="Nápověda"
                            >
                              <HelpCircle className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                        <div className="text-2xs text-fg-3">{KIND_LABEL[it.kind]}</div>
                        {it.detail && <div className="text-xs text-fg-2 mt-0.5">{it.detail}</div>}
                        {it.warning && <div className="text-xs text-warn mt-0.5">{it.warning}</div>}
                        {it.notes?.map((n) => <div key={n} className="text-xs text-fg-3 mt-0.5">{n}</div>)}
                        {it.manual && (
                          <div className="text-xs text-fg-2 mt-0.5">
                            {it.manual.status === 'done' && `Ručně potvrzeno ${fmtDate(it.manual.done_date)}`}
                            {it.manual.status === 'not_required' && 'Ručně označeno: není povinné'}
                            {it.manual.status !== 'note' && it.manual.note && ' – '}
                            {it.manual.note && <span className="italic">{it.manual.note}</span>}
                          </div>
                        )}
                        {open && <p className="text-xs text-fg-2 mt-1.5 pl-2 border-l border-line-strong max-w-[640px]">{it.help}</p>}
                      </td>
                      <td className="align-top whitespace-nowrap">
                        <span className={`status ${st.cls}`}>{st.label}</span>
                        {it.status === 'done' && it.done_date && <div className="text-2xs text-fg-3 tabular-nums">{fmtDate(it.done_date)}</div>}
                      </td>
                      <td className="align-top text-right whitespace-nowrap">
                        <div className="inline-flex flex-wrap justify-end gap-1">
                          {canManual && !['done', 'not_required'].includes(it.status) && (it.manual_modes.includes('done') || it.manual_modes.includes('not_required')) && (
                            <button className="btn btn-sm" onClick={() => setStatusItem({ item: it, mode: it.manual_modes.includes('done') ? 'done' : 'not_required' })}>
                              <Check /> Odškrtnout
                            </button>
                          )}
                          {canManual && (
                            <button className="btn btn-sm btn-ghost" onClick={() => setStatusItem({ item: it, mode: null })} title="Poznámka / ruční stav">
                              <MessageSquare />
                            </button>
                          )}
                          {isCustom && !it.done_date && (
                            <button className="btn btn-sm" onClick={() => setCompleteItem(it)}>
                              <Check /> Odškrtnout
                            </button>
                          )}
                          {isCustom && it.done_date && (
                            <button className="btn btn-sm btn-ghost" onClick={() => handleUndo(it)} title="Vrátit odškrtnutí">
                              <RotateCcw />
                            </button>
                          )}
                          {isCustom && (
                            <>
                              <button className="btn btn-sm btn-ghost" onClick={() => setCustomForm(it.custom)} aria-label="Upravit termín">
                                <Edit3 />
                              </button>
                              <button className="btn btn-sm btn-danger" onClick={() => handleDelete(it)} aria-label="Smazat termín">
                                <Trash2 />
                              </button>
                            </>
                          )}
                          {links.map((l) => (
                            <button key={l.target} className="btn btn-sm btn-ghost" onClick={() => onNavigate(l.target)} title={`Přejít: ${l.label}`}>
                              {l.label} <ChevronRight />
                            </button>
                          ))}
                        </div>
                      </td>
                    </tr>
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {statusItem && <StatusForm item={statusItem.item} initialMode={statusItem.mode} onClose={() => setStatusItem(null)} />}
      {customForm && <CustomForm initial={customForm} onClose={() => setCustomForm(null)} />}
      {completeItem && <CompleteCustom item={completeItem} onClose={() => setCompleteItem(null)} />}
    </div>
  );
}
