import React, { useState } from 'react';
import { ArrowDown, ArrowUp, Pencil, Plus, Trash2 } from 'lucide-react';
import Modal from '../Modal';
import { createMeetingItem, deleteMeetingItem, moveMeetingItem, updateMeetingItem } from '../../api';
import { invalidate } from '../../lib/useApi';
import { toast } from '../../ui/toast';
import { confirm } from '../../ui/ConfirmDialog';
import { inputCls, isPerRollam, MAJORITY_TYPES, RESOLUTION_TYPES, RESULT_CLASS, RESULT_LABEL, textareaCls, YEAR_TYPES } from './format';

const MAJORITY_HINT = {
  simple_present: 'Výchozí pravidlo – rozhoduje většina hlasů přítomných.',
  three_quarters_present: 'Kvalifikovaná většina (např. některé změny stanov nebo podílů – ověřte ve stanovách).',
  majority_all: 'Většina hlasů všech vlastníků, nejen přítomných.',
  unanimous: 'Souhlas všech vlastníků (např. změna podílů na společných částech).',
};

function ItemForm({ meeting, item, onClose }) {
  const [f, setF] = useState(() => ({
    title: item?.title || '',
    proposal: item?.proposal || '',
    resolution_text: item?.resolution_text || '',
    majority_type: item?.majority_type || 'simple_present',
    resolution_type: item?.resolution_type || 'general',
    resolution_year: item?.resolution_year ?? '',
  }));
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF((p) => ({ ...p, [k]: e.target.value }));
  const pr = isPerRollam(meeting);
  const showYear = YEAR_TYPES.has(f.resolution_type);

  const setType = (e) => {
    const t = e.target.value;
    setF((p) => ({
      ...p,
      resolution_type: t,
      resolution_year: p.resolution_year || (t === 'financial_statements'
        ? Number(meeting.meeting_date.slice(0, 4)) - 1
        : YEAR_TYPES.has(t) ? Number(meeting.meeting_date.slice(0, 4)) : ''),
      title: p.title || (t !== 'general' ? RESOLUTION_TYPES[t] : ''),
    }));
  };

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    const body = { ...f, resolution_year: showYear && f.resolution_year !== '' ? Number(f.resolution_year) : null };
    try {
      if (item) await updateMeetingItem(item.id, body);
      else await createMeetingItem(meeting.id, body);
      invalidate('meetings');
      onClose();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title={item ? `Bod ${item.order_no}` : 'Nový bod programu'} onClose={onClose} maxWidth="max-w-2xl">
      <form onSubmit={submit} className="space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="block">
            <span className="label block mb-1">Typ usnesení</span>
            <select value={f.resolution_type} onChange={setType} className={`${inputCls} w-full`}>
              {Object.entries(RESOLUTION_TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          {showYear ? (
            <label className="block">
              <span className="label block mb-1">
                {f.resolution_type === 'financial_statements' ? 'Závěrka za rok' : 'Týká se roku'}
              </span>
              <input type="number" min="1990" max="2200" value={f.resolution_year} onChange={set('resolution_year')}
                className={`${inputCls} w-full`} required={f.resolution_type === 'financial_statements'} />
            </label>
          ) : <div />}
        </div>
        <label className="block">
          <span className="label block mb-1">Název bodu</span>
          <input value={f.title} onChange={set('title')} required className={`${inputCls} w-full`} />
        </label>
        <label className="block">
          <span className="label block mb-1">Návrh usnesení</span>
          <textarea value={f.proposal} onChange={set('proposal')} rows={3} className={textareaCls}
            placeholder="Shromáždění schvaluje …" />
        </label>
        <label className="block">
          <span className="label block mb-1">Typ většiny</span>
          <select value={f.majority_type} onChange={set('majority_type')} className={`${inputCls} w-full`}>
            {Object.entries(MAJORITY_TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <span className="text-2xs text-fg-3 mt-0.5 block">
            {MAJORITY_HINT[f.majority_type]}
            {pr && ' U per rollam se většina vždy počítá ze všech hlasů.'}
          </span>
        </label>
        {item && (
          <label className="block">
            <span className="label block mb-1">Přijaté znění usnesení (prázdné = shodné s návrhem)</span>
            <textarea value={f.resolution_text} onChange={set('resolution_text')} rows={2} className={textareaCls} />
          </label>
        )}
        <div className="flex justify-end gap-2 pt-3 border-t border-line">
          <button type="button" className="btn" onClick={onClose}>Zrušit</button>
          <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? 'Ukládám…' : 'Uložit bod'}</button>
        </div>
      </form>
    </Modal>
  );
}

export default function AgendaEditor({ meeting, locked }) {
  const [editing, setEditing] = useState(null); // null | 'new' | item

  const run = async (fn) => {
    try {
      await fn();
      invalidate('meetings');
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const remove = async (it) => {
    if (!(await confirm({
      title: 'Smazat bod programu',
      message: `Smazat bod ${it.order_no}. ${it.title}${it.votes.length ? ' včetně zaznamenaných hlasů' : ''}?`,
      confirmLabel: 'Smazat',
      danger: true,
    }))) return;
    run(() => deleteMeetingItem(it.id));
  };

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold">{isPerRollam(meeting) ? 'Návrhy usnesení' : 'Program'}</h3>
        {!locked && (
          <button className="btn btn-sm" onClick={() => setEditing('new')}><Plus /> Přidat bod</button>
        )}
      </div>
      {meeting.items.length === 0 ? (
        <p className="text-xs text-fg-3">Zatím žádné body. Přidejte body programu s návrhem usnesení a typem většiny.</p>
      ) : (
        <div className="panel overflow-x-auto">
          <table className="table">
            <thead>
              <tr>
                <th className="w-10">Č.</th>
                <th>Bod a návrh usnesení</th>
                <th>Typ</th>
                <th>Většina</th>
                <th>Výsledek</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {meeting.items.map((it, idx) => (
                <tr key={it.id}>
                  <td className="tabular-nums">{it.order_no}.</td>
                  <td className="min-w-[240px]">
                    <div className="font-medium">{it.title}</div>
                    {it.proposal && <div className="text-xs text-fg-2 whitespace-pre-wrap">{it.proposal}</div>}
                  </td>
                  <td className="text-fg-2 text-xs">
                    {it.resolution_type_label}{it.resolution_year ? ` ${it.resolution_year}` : ''}
                  </td>
                  <td className="text-fg-2 text-xs">{MAJORITY_TYPES[it.majority_type]}</td>
                  <td><span className={`status ${RESULT_CLASS[it.result]}`}>{RESULT_LABEL[it.result]}</span></td>
                  <td className="text-right whitespace-nowrap">
                    {!locked && (
                      <div className="inline-flex gap-0.5">
                        <button className="btn btn-ghost btn-icon" disabled={idx === 0} aria-label="Posunout nahoru"
                          onClick={() => run(() => moveMeetingItem(it.id, -1))}><ArrowUp /></button>
                        <button className="btn btn-ghost btn-icon" disabled={idx === meeting.items.length - 1} aria-label="Posunout dolů"
                          onClick={() => run(() => moveMeetingItem(it.id, 1))}><ArrowDown /></button>
                        <button className="btn btn-ghost btn-icon" onClick={() => setEditing(it)} aria-label="Upravit bod"><Pencil /></button>
                        <button className="btn btn-ghost btn-icon" onClick={() => remove(it)} aria-label="Smazat bod"><Trash2 /></button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editing && (
        <ItemForm meeting={meeting} item={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />
      )}
    </div>
  );
}
