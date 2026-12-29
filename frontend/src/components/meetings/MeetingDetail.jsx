import React, { useState } from 'react';
import { ArrowLeft, CalendarPlus, FileText, Lock, Mail, Printer, Trash2, Unlock } from 'lucide-react';
import PageHeader from '../../design/PageHeader';
import Notice from '../../design/Notice';
import Modal from '../Modal';
import { closeMeeting, createSubstituteMeeting, deleteMeeting, getMeeting, reopenMeeting, updateMeeting } from '../../api';
import { invalidate, useApi } from '../../lib/useApi';
import { openMailto } from '../../lib/desktop';
import { toast } from '../../ui/toast';
import { confirm } from '../../ui/ConfirmDialog';
import MeetingForm from './MeetingForm';
import AgendaEditor from './AgendaEditor';
import AttendancePanel from './AttendancePanel';
import VotingPanel from './VotingPanel';
import { InvitationDoc, MinutesDoc, PerRollamDoc, PrintOverlay } from './PrintDocs';
import {
  addDaysIso, buildMailto, deadlineTone, fmtDate, fmtPct, inputCls, invitationText, isPerRollam, ownerEmails,
  perRollamText, STATUS_CLASS, STATUS_LABEL, todayIso,
} from './format';

function CloseDialog({ meeting, onClose }) {
  const [minutesDate, setMinutesDate] = useState(meeting.minutes_date || todayIso());
  const [createDoc, setCreateDoc] = useState(true);
  const [busy, setBusy] = useState(false);
  const pending = meeting.items.filter((i) => i.result === 'pending').length;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await closeMeeting(meeting.id, { minutes_date: minutesDate, create_document: createDoc });
      toast.success(createDoc ? 'Shromáždění uzavřeno, zápis je i v Dokumentech.' : 'Shromáždění uzavřeno.');
      invalidate('meetings', 'documents');
      onClose();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title="Uzavřít shromáždění" onClose={onClose}>
      <form onSubmit={submit} className="space-y-3 text-ui">
        <p className="text-fg-2">
          Uzavřením se zafixují podíly (hlasy) bytů a výsledky hlasování. Úpravy pak budou možné až po znovuotevření.
        </p>
        {pending > 0 && <Notice kind="warn">{pending} {pending === 1 ? 'bod není vyhodnocen' : 'body nejsou vyhodnoceny'} (bez hlasování).</Notice>}
        <label className="block">
          <span className="label block mb-1">{isPerRollam(meeting) ? 'Výsledek oznámen / zápis dne' : 'Zápis vyhotoven dne'}</span>
          <input type="date" value={minutesDate} onChange={(e) => setMinutesDate(e.target.value)} className={inputCls} />
        </label>
        <label className="flex items-start gap-2 cursor-pointer">
          <input type="checkbox" checked={createDoc} onChange={(e) => setCreateDoc(e.target.checked)} className="mt-0.5" />
          <span>
            Založit / aktualizovat záznam v Dokumentech (kategorie Schůze)
            {meeting.house_document_id ? <span className="text-fg-3"> – záznam už existuje, bude aktualizován</span> : null}
          </span>
        </label>
        <div className="flex justify-end gap-2 pt-3 border-t border-line">
          <button type="button" className="btn" onClick={onClose}>Zrušit</button>
          <button type="submit" className="btn btn-primary" disabled={busy}><Lock /> {busy ? 'Uzavírám…' : 'Uzavřít'}</button>
        </div>
      </form>
    </Modal>
  );
}

/** Svolání náhradního shromáždění: datum (předvyplněno tak, aby šla dodržet lhůta pozvánky), čas a místo.
 *  Lhůta stanov (např. 15 dní) se vztahuje na svolání = rozeslání pozvánky. */
function SubstituteDialog({ meeting, onClose, onCreated }) {
  const days = meeting.settings?.substitute_days ?? 15;
  const latest = meeting.substitute_latest_date || addDaysIso(meeting.meeting_date, days);
  const [date, setDate] = useState(meeting.substitute_suggested_date || latest);
  const [time, setTime] = useState(meeting.meeting_time || '');
  const [location, setLocation] = useState(meeting.location || '');
  const [busy, setBusy] = useState(false);
  const tooEarly = Boolean(date && date <= meeting.meeting_date);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const s = await createSubstituteMeeting(meeting.id, { meeting_date: date, meeting_time: time, location });
      toast.success(`Náhradní shromáždění naplánováno na ${fmtDate(s.meeting_date)}, program zkopírován.`);
      invalidate('meetings');
      onCreated(s.id);
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title="Svolat náhradní shromáždění" onClose={onClose}>
      <form onSubmit={submit} className="space-y-3 text-ui">
        <p className="text-fg-2">
          Shromáždění {fmtDate(meeting.meeting_date)} nebylo usnášeníschopné ({fmtPct(meeting.present_percent)} hlasů).
          Podle stanov lze do {days} dní (tj. pozvánku rozeslat nejpozději {fmtDate(latest)}) svolat náhradní shromáždění
          se stejným programem; pozvánka musí jako obvykle odejít s dostatečným předstihem. Je usnášeníschopné za přítomnosti
          vlastníků s alespoň {fmtPct(meeting.settings?.substitute_quorum_percent ?? 51)} všech hlasů.
          Body programu se zkopírují bez hlasů.
        </p>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="block">
            <span className="label block mb-1">Datum konání</span>
            <input type="date" required value={date} onChange={(e) => setDate(e.target.value)} className={`${inputCls} w-full`} />
            <span className="text-2xs text-fg-3 mt-0.5 block">pozvánku rozešlete nejpozději {fmtDate(latest)}</span>
          </label>
          <label className="block">
            <span className="label block mb-1">Čas</span>
            <input type="time" value={time} onChange={(e) => setTime(e.target.value)} className={`${inputCls} w-full`} />
          </label>
          <label className="block sm:col-span-2">
            <span className="label block mb-1">Místo</span>
            <input value={location} onChange={(e) => setLocation(e.target.value)} className={`${inputCls} w-full`} />
          </label>
        </div>
        {tooEarly && <Notice kind="bad">Náhradní shromáždění se musí konat až po původním shromáždění.</Notice>}
        {todayIso() > latest && (
          <Notice kind="warn">
            Lhůta pro svolání už uplynula – podle stanov se má náhradní shromáždění svolat (rozeslat pozvánku) nejpozději do {days} dní od původního, tj. do {fmtDate(latest)}.
          </Notice>
        )}
        <div className="flex justify-end gap-2 pt-3 border-t border-line">
          <button type="button" className="btn" onClick={onClose}>Zrušit</button>
          <button type="submit" className="btn btn-primary" disabled={busy || tooEarly || !date}>
            <CalendarPlus /> {busy ? 'Zakládám…' : 'Svolat'}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function DeadlineNotice({ d }) {
  if (!d?.message || d.status === 'na') return null;
  return <Notice kind={deadlineTone(d.status)}>{d.message}</Notice>;
}

export default function MeetingDetail({ meetingId: initialId, onBack }) {
  // Přechod mezi původním a náhradním shromážděním zůstává v detailu
  const [meetingId, setMeetingId] = useState(initialId);
  const { data: m, loading, error, reload } = useApi(`meetings/detail/${meetingId}`, () => getMeeting(meetingId), [meetingId]);
  const [substituting, setSubstituting] = useState(false);
  const [tab, setTab] = useState('prep');
  const [print, setPrint] = useState(null); // 'invitation' | 'minutes'
  const [closing, setClosing] = useState(false);

  if (loading && !m) return <div className="py-16 text-center text-sm text-fg-3">Načítám shromáždění…</div>;
  if (error && !m) {
    return (
      <div className="panel p-6">
        <p className="font-semibold text-bad">Shromáždění se nepodařilo načíst</p>
        <p className="text-sm text-fg-2 mt-1">{error.message}</p>
        <div className="flex gap-2 mt-3">
          <button onClick={() => reload().catch(() => {})} className="btn">Zkusit znovu</button>
          <button onClick={onBack} className="btn">Zpět na seznam</button>
        </div>
      </div>
    );
  }

  const pr = isPerRollam(m);
  const locked = m.status === 'closed';
  const svj = m.svj;
  const emails = ownerEmails(m);
  const tabs = [
    { id: 'prep', label: 'Příprava' },
    ...(pr ? [] : [{ id: 'attendance', label: 'Prezenční listina' }]),
    { id: 'voting', label: pr ? 'Odpovědi a vyhodnocení' : 'Hlasování' },
    { id: 'minutes', label: 'Zápis' },
  ];

  const save = async (patch, msg) => {
    try {
      await updateMeeting(m.id, patch);
      if (msg) toast.success(msg);
      invalidate('meetings');
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const sendEmail = async () => {
    const subject = pr
      ? `Hlasování per rollam – ${svj?.name || 'SVJ'} (odpovědi do ${fmtDate(m.meeting_date)})`
      : `Pozvánka na ${m.is_substitute ? 'náhradní ' : ''}shromáždění vlastníků ${fmtDate(m.meeting_date)} – ${svj?.name || 'SVJ'}`;
    const body = pr ? perRollamText(m, svj) : invitationText(m, svj);
    try {
      await openMailto(buildMailto(emails, subject, body));
    } catch (err) {
      toast.error(`E-mail se nepodařilo otevřít: ${err.message}`);
      return;
    }
    if (m.invitation_sent_date || locked) return;
    const ok = await confirm({
      title: pr ? 'Zaznamenat rozeslání výzvy?' : 'Zaznamenat rozeslání pozvánky?',
      message: `E-mail pro ${emails.length} ${emails.length === 1 ? 'vlastníka' : 'vlastníků'} byl připraven v poštovním programu.\n\nZaznamenat jako datum rozeslání dnešek (${fmtDate(todayIso())})?`,
      confirmLabel: 'Zaznamenat',
      cancelLabel: 'Nezaznamenávat',
    });
    if (ok) save({ invitation_sent_date: todayIso() }, 'Datum rozeslání zaznamenáno.');
  };

  const remove = async () => {
    if (!(await confirm({
      title: 'Smazat shromáždění',
      message: `Smazat „${m.title}“ včetně programu, prezence a hlasů? Akci nelze vrátit.${m.house_document_id ? '\n\nZáznam v Dokumentech zůstane zachován.' : ''}`,
      confirmLabel: 'Smazat',
      danger: true,
    }))) return;
    try {
      await deleteMeeting(m.id);
      invalidate('meetings');
      onBack();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const reopen = async () => {
    try {
      await reopenMeeting(m.id);
      invalidate('meetings');
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const fileBase = `${pr ? 'per-rollam' : m.is_substitute ? 'nahradni-shromazdeni' : 'shromazdeni'}-${m.meeting_date}`;
  const inv = m.deadlines.invitation;
  const mins = m.deadlines.minutes;

  return (
    <div className="space-y-6">
      <div className="no-print space-y-5">
        <PageHeader
          title={m.title}
          meta={
            <>
              <span className={`status ${STATUS_CLASS[m.status]} mr-2`}>{STATUS_LABEL[m.status]}</span>
              {m.kind_label} · {pr ? `odpovědi do ${fmtDate(m.meeting_date)}` : `${fmtDate(m.meeting_date)}${m.meeting_time ? ` v ${m.meeting_time}` : ''}${m.location ? ` · ${m.location}` : ''}`}
              {!pr && m.attendance_recorded && ` · přítomno ${fmtPct(m.present_percent)} hlasů`}
            </>
          }
          actions={
            <>
              <button className="btn" onClick={onBack}><ArrowLeft /> Seznam</button>
              {m.status === 'planned' && (
                <button className="btn" onClick={() => save({ status: 'held' }, pr ? 'Hlasování označeno jako ukončené.' : 'Shromáždění označeno jako proběhlé.')}>
                  {pr ? 'Ukončit sběr odpovědí' : 'Označit jako proběhlé'}
                </button>
              )}
              {m.can_call_substitute && (
                <button className="btn" onClick={() => setSubstituting(true)}><CalendarPlus /> Svolat náhradní shromáždění</button>
              )}
              {m.status === 'held' && <button className="btn btn-primary" onClick={() => setClosing(true)}><Lock /> Uzavřít</button>}
              {locked && <button className="btn" onClick={reopen}><Unlock /> Znovu otevřít</button>}
              <button className="btn btn-ghost btn-icon" onClick={remove} aria-label="Smazat shromáždění" title="Smazat"><Trash2 /></button>
            </>
          }
        />

        {m.is_substitute && (
          <Notice kind={m.substitute_deadline?.status === 'late' ? 'warn' : 'info'}>
            Náhradní shromáždění za{' '}
            {m.substitute_for
              ? <button type="button" className="link" onClick={() => { setTab('prep'); setMeetingId(m.substitute_for.id); }}>shromáždění {fmtDate(m.substitute_for.meeting_date)}</button>
              : 'původní shromáždění'}
            , které nebylo usnášeníschopné. Usnášeníschopné je za přítomnosti vlastníků s alespoň {fmtPct(m.quorum_percent)} všech hlasů.
            {m.substitute_deadline?.message && ` ${m.substitute_deadline.message}`}
          </Notice>
        )}
        {m.substitutes?.length > 0 && (
          <Notice kind="info">
            Shromáždění nebylo usnášeníschopné – svoláno náhradní shromáždění{' '}
            {m.substitutes.map((s, i) => (
              <React.Fragment key={s.id}>
                {i > 0 && ', '}
                <button type="button" className="link" onClick={() => { setTab('prep'); setMeetingId(s.id); }}>{fmtDate(s.meeting_date)}</button>
              </React.Fragment>
            ))}.
          </Notice>
        )}
        {m.can_call_substitute && (
          <Notice kind="warn">
            Shromáždění nebylo usnášeníschopné. Podle stanov lze do {m.settings?.substitute_days ?? 15} dní
            (nejpozději {fmtDate(m.substitute_latest_date)}) svolat náhradní shromáždění se stejným programem.
          </Notice>
        )}

        {locked && (
          <Notice kind="info">
            Shromáždění je uzavřené{m.house_document_id ? ' a zápis je uložen i v Dokumentech' : ''}. Pro úpravy ho znovu otevřete.
          </Notice>
        )}

        <div className="tabs" role="tablist">
          {tabs.map((t) => (
            <button key={t.id} role="tab" aria-selected={tab === t.id} className="tab" onClick={() => setTab(t.id)}>
              {t.label}
            </button>
          ))}
        </div>

        {tab === 'prep' && (
          <div className="space-y-6">
            <div className="space-y-2">
              <DeadlineNotice d={inv} />
              <div className="flex flex-wrap gap-2">
                <button className="btn" onClick={() => setPrint('invitation')} disabled={!m.items.length}>
                  <Printer /> {pr ? 'Výzva k hlasování (tisk)' : 'Pozvánka (tisk)'}
                </button>
                <button className="btn" onClick={sendEmail} disabled={!emails.length || !m.items.length}
                  title={emails.length ? `E-mail pro: ${emails.join(', ')}` : 'Žádný vlastník nemá vyplněný e-mail (Byty a vlastníci)'}>
                  <Mail /> E-mail vlastníkům ({emails.length})
                </button>
              </div>
              {!m.items.length && <p className="text-2xs text-fg-3">{pr ? 'Výzvu' : 'Pozvánku'} lze vytvořit, až bude mít program aspoň jeden bod.</p>}
            </div>
            <AgendaEditor meeting={m} locked={locked} />
            <div className="space-y-2">
              <h3 className="text-sm font-semibold">Údaje</h3>
              <div className="panel p-4">
                <MeetingForm
                  key={`${m.id}-${m.status}-${m.invitation_sent_date}-${m.minutes_date}-${m.title}-${m.meeting_date}`}
                  meeting={m}
                  disabled={locked}
                  onSubmit={(f) => save(f, 'Údaje uloženy.')}
                />
              </div>
            </div>
          </div>
        )}

        {tab === 'attendance' && !pr && (
          <AttendancePanel key={JSON.stringify(m.apartments)} meeting={m} locked={locked} />
        )}

        {tab === 'voting' && <VotingPanel meeting={m} locked={locked} />}

        {tab === 'minutes' && (
          <div className="space-y-4">
            <DeadlineNotice d={mins} />
            {mins.status === 'na' && <p className="text-xs text-fg-3">Lhůta pro zápis ({mins.required_days} dní) začne běžet dnem {pr ? 'termínu pro odpovědi' : 'konání'}.</p>}
            <div className="panel p-4 space-y-2 text-ui">
              <div className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1">
                <span className="text-fg-3">{pr ? 'Vyhodnotil' : 'Předsedající'}</span><span>{m.chair_name || <span className="text-warn">nevyplněno</span>}</span>
                <span className="text-fg-3">Zapisovatel</span><span>{m.recorder_name || <span className="text-warn">nevyplněno</span>}</span>
                <span className="text-fg-3">Zápis vyhotoven</span><span>{m.minutes_date ? fmtDate(m.minutes_date) : <span className="text-fg-3">zatím ne (lhůta do {fmtDate(mins.due_date)})</span>}</span>
                {!pr && <><span className="text-fg-3">Usnášeníschopnost</span><span className={m.quorate ? 'text-ok' : 'text-bad'}>{m.quorate ? 'ano' : 'ne'} ({fmtPct(m.present_percent)} hlasů)</span></>}
                <span className="text-fg-3">Výsledky</span>
                <span>
                  {m.items.filter((i) => i.result === 'approved').length} přijato, {m.items.filter((i) => i.result === 'rejected').length} nepřijato
                  {m.items.some((i) => i.result === 'pending') && `, ${m.items.filter((i) => i.result === 'pending').length} nevyhodnoceno`}
                </span>
              </div>
              <p className="text-2xs text-fg-3">Předsedajícího, zapisovatele a datum zápisu upravíte v záložce Příprava → Údaje.</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button className="btn btn-primary" onClick={() => setPrint('minutes')}><FileText /> Zobrazit zápis (tisk / PDF)</button>
              {!locked && !m.minutes_date && (
                <button className="btn" onClick={() => save({ minutes_date: todayIso() }, 'Datum vyhotovení zápisu uloženo.')}>
                  Zápis vyhotoven dnes
                </button>
              )}
              {m.status === 'held' && <button className="btn" onClick={() => setClosing(true)}><Lock /> Uzavřít shromáždění</button>}
            </div>
          </div>
        )}
      </div>

      {print === 'invitation' && (
        <PrintOverlay
          title={pr ? 'Výzva k hlasování per rollam' : m.is_substitute ? 'Pozvánka na náhradní shromáždění' : 'Pozvánka na shromáždění'}
          filename={`${pr ? 'vyzva' : 'pozvanka'}-${fileBase}.pdf`}
          onClose={() => setPrint(null)}
        >
          {pr
            ? m.apartments.map((a, i) => (
              <React.Fragment key={a.apartment_id}>
                {i > 0 && <div className="print-page-break border-t border-dashed border-line-strong print:border-none" />}
                <PerRollamDoc meeting={m} svj={svj} apartment={a} />
              </React.Fragment>
            ))
            : <InvitationDoc meeting={m} svj={svj} />}
        </PrintOverlay>
      )}
      {print === 'minutes' && (
        <PrintOverlay title="Zápis" filename={`zapis-${fileBase}.pdf`} onClose={() => setPrint(null)}>
          <MinutesDoc meeting={m} svj={svj} />
        </PrintOverlay>
      )}
      {closing && <CloseDialog meeting={m} onClose={() => setClosing(false)} />}
      {substituting && (
        <SubstituteDialog
          meeting={m}
          onClose={() => setSubstituting(false)}
          onCreated={(id) => { setSubstituting(false); setTab('prep'); setMeetingId(id); }}
        />
      )}
    </div>
  );
}
