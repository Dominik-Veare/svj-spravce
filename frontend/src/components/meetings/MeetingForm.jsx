import React, { useState } from 'react';
import { Save } from 'lucide-react';
import Notice from '../../design/Notice';
import { addDaysIso, daysBetween, fmtDate, inputCls, todayIso } from './format';

const FIELDS = ['kind', 'title', 'meeting_date', 'meeting_time', 'location', 'invitation_sent_date',
  'minutes_date', 'chair_name', 'recorder_name', 'note'];

const pickForm = (m) => Object.fromEntries(FIELDS.map((f) => [f, m?.[f] ?? (f === 'kind' ? 'assembly' : '')]));

/**
 * Údaje shromáždění. `compact` = jen základ pro založení (Modal), jinak kompletní formulář v Přípravě.
 * Formulář se po uložení re-mountuje přes `key` v rodiči, takže lokální stav nemusí synchronizovat props.
 * `settings` = lhůty ze stanov (per_rollam_days, substitute_days) pro předvyplnění a živou kontrolu.
 */
export default function MeetingForm({ meeting, settings, onSubmit, compact = false, disabled = false, submitLabel = 'Uložit údaje' }) {
  const prDays = settings?.per_rollam_days ?? meeting?.settings?.per_rollam_days ?? 15;
  const subDays = settings?.substitute_days ?? meeting?.settings?.substitute_days ?? 15;
  const [f, setF] = useState(() => {
    const init = pickForm(meeting);
    // Per rollam: termín pro odpovědi = rozeslání výzvy (nebo dnešek) + lhůta pro vyjádření ze stanov
    if (init.kind === 'per_rollam' && !init.meeting_date) init.meeting_date = addDaysIso(init.invitation_sent_date || todayIso(), prDays);
    return init;
  });
  const [busy, setBusy] = useState(false);
  const pr = f.kind === 'per_rollam';
  const lockedKind = Boolean(meeting?.id);
  const set = (k) => (e) => {
    const value = e.target.value;
    setF((p) => {
      const next = { ...p, [k]: value };
      const autoDate = (sent) => addDaysIso(sent || todayIso(), prDays);
      if (k === 'kind' && value === 'per_rollam' && !p.meeting_date) next.meeting_date = autoDate(p.invitation_sent_date);
      // Posun data rozeslání posune i termín, pokud byl předvyplněný (nezměněný uživatelem)
      if (k === 'invitation_sent_date' && p.kind === 'per_rollam' && (!p.meeting_date || p.meeting_date === autoDate(p.invitation_sent_date))) {
        next.meeting_date = autoDate(value);
      }
      return next;
    });
  };

  // Živá kontrola lhůt ze stanov
  // Bez data rozeslání se počítá od dneška – jen u plánovaného / zakládaného hlasování
  const prBase = f.invitation_sent_date || (!meeting?.status || meeting.status === 'planned' ? todayIso() : '');
  const prWindow = pr && f.meeting_date && prBase ? daysBetween(prBase, f.meeting_date) : null;
  const prShort = prWindow != null && prWindow < prDays;
  const subOrig = meeting?.is_substitute ? meeting.substitute_for?.meeting_date : null;
  const subLatest = subOrig ? addDaysIso(subOrig, subDays) : '';
  const subLate = Boolean(subLatest && f.meeting_date && f.meeting_date > subLatest);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await onSubmit(f);
    } finally {
      setBusy(false);
    }
  };

  const field = (label, k, props = {}, hint) => (
    <label className="block">
      <span className="label block mb-1">{label}</span>
      <input value={f[k] || ''} onChange={set(k)} className={`${inputCls} w-full`} disabled={disabled} {...props} />
      {hint && <span className="text-2xs text-fg-3 mt-0.5 block">{hint}</span>}
    </label>
  );

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        <label className="block">
          <span className="label block mb-1">Druh</span>
          <select value={f.kind} onChange={set('kind')} className={`${inputCls} w-full`} disabled={disabled || lockedKind}>
            <option value="assembly">Shromáždění (zasedání)</option>
            <option value="founding">Ustavující shromáždění (založení SVJ)</option>
            <option value="per_rollam">Rozhodování per rollam</option>
          </select>
        </label>
        {field(pr ? 'Termín pro odpovědi' : 'Datum konání', 'meeting_date', { type: 'date', required: true },
          pr ? 'Do tohoto dne musí vlastníci doručit své vyjádření.' : undefined)}
        {!pr && field('Čas', 'meeting_time', { type: 'time' })}
        <div className="sm:col-span-2 lg:col-span-3">
          {field('Název', 'title', { placeholder: pr ? 'Rozhodování per rollam' : f.kind === 'founding' ? 'Ustavující shromáždění' : 'Výroční shromáždění vlastníků' })}
        </div>
        {!pr && <div className="sm:col-span-2">{field('Místo', 'location', { placeholder: 'např. společná místnost v přízemí' })}</div>}
        {!compact && (
          <>
            {field(pr ? 'Výzva rozeslána dne' : 'Pozvánka rozeslána dne', 'invitation_sent_date', { type: 'date' })}
            {field(pr ? 'Vyhodnotil (za SVJ)' : 'Předsedající', 'chair_name')}
            {field('Zapisovatel', 'recorder_name')}
            {field(pr ? 'Výsledek oznámen / zápis dne' : 'Zápis vyhotoven dne', 'minutes_date', { type: 'date' })}
            <div className="sm:col-span-2 lg:col-span-3">
              <label className="block">
                <span className="label block mb-1">Poznámka</span>
                <textarea value={f.note || ''} onChange={set('note')} rows={2} disabled={disabled}
                  className="w-full px-2.5 py-2 border border-line-strong rounded-md text-ui bg-surface text-fg" />
              </label>
            </div>
          </>
        )}
      </div>
      {!disabled && prShort && (
        <Notice kind="warn">
          Termín pro odpovědi je jen {prWindow} dní od {f.invitation_sent_date ? 'rozeslání výzvy' : 'dneška'} – podle stanov má mít
          vlastník na vyjádření nejméně {prDays} dní (tj. termín nejdříve {fmtDate(addDaysIso(prBase, prDays))}).
        </Notice>
      )}
      {!disabled && subLate && (
        <Notice kind="warn">
          Náhradní shromáždění se má podle stanov konat nejpozději do {subDays} dní od původního shromáždění
          ({fmtDate(subOrig)}), tj. do {fmtDate(subLatest)}.
        </Notice>
      )}
      {!disabled && (
        <div className="flex justify-end">
          <button type="submit" className="btn btn-primary" disabled={busy}>
            <Save /> {busy ? 'Ukládám…' : submitLabel}
          </button>
        </div>
      )}
    </form>
  );
}
