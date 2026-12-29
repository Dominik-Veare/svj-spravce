import React, { useState } from 'react';
import { ChevronDown, ChevronRight, Plus } from 'lucide-react';
import PageHeader from '../design/PageHeader';
import StatRow from '../design/StatRow';
import Notice from '../design/Notice';
import YearSwitch from '../design/YearSwitch';
import Modal from './Modal';
import MeetingForm from './meetings/MeetingForm';
import MeetingDetail from './meetings/MeetingDetail';
import { createMeeting, getMeetings } from '../api';
import { invalidate, useApi } from '../lib/useApi';
import { toast } from '../ui/toast';
import { deadlineTone, fmtDate, fmtPct, STATUS_CLASS, STATUS_LABEL } from './meetings/format';

const TONE_CLASS = { ok: 'status-ok', info: 'status-muted', warn: 'status-warn', bad: 'status-bad' };

function DeadlineCell({ m }) {
  const inv = m.deadlines.invitation;
  const mins = m.deadlines.minutes;
  // Nejnaléhavější lhůta: u plánovaných pozvánka, jinak zápis
  const d = m.status === 'planned' && inv.status !== 'ok' ? { ...inv, what: m.kind === 'per_rollam' ? 'výzva' : 'pozvánka' }
    : mins.status !== 'na' ? { ...mins, what: 'zápis' } : { ...inv, what: m.kind === 'per_rollam' ? 'výzva' : 'pozvánka' };
  if (!d.status || d.status === 'na') return <span className="text-fg-3">–</span>;
  const text = {
    ok: `${d.what} v pořádku`,
    pending: d.what === 'zápis' ? `zápis do ${fmtDate(d.due_date)}` : `rozeslat do ${fmtDate(d.latest_send_date)}`,
    short: `${d.what} pozdě (${d.days_before} dní předem)`,
    overdue: d.what === 'zápis' ? 'zápis po lhůtě' : `${d.what} – lhůta propadla`,
    late: 'zápis vyhotoven pozdě',
    missing: `${d.what} – datum nezaznamenáno`,
  }[d.status];
  return <span className={`status ${TONE_CLASS[deadlineTone(d.status)]}`} title={d.message}>{text}</span>;
}

function LegalHelp({ settings }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="text-xs">
      <button type="button" className="inline-flex items-center gap-1 text-fg-2 hover:text-fg" onClick={() => setOpen(!open)} aria-expanded={open}>
        {open ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />} Nápověda – právní rámec
      </button>
      {open && (
        <div className="panel p-4 mt-2 space-y-1.5 text-fg-2 leading-relaxed">
          <p>Občanský zákoník č. 89/2012 Sb., § 1205–1214. Stanovy SVJ mohou určit jinak – lhůty upravíte v Nastavení.</p>
          <ul className="list-disc pl-5 space-y-1">
            <li>Shromáždění se svolává alespoň jednou ročně.</li>
            <li>Pozvánka s programem se rozesílá nejméně 15 dní před konáním.</li>
            <li>Shromáždění je usnášeníschopné, jsou-li přítomni vlastníci s většinou všech hlasů – přesně 50 % nestačí.</li>
            <li>Hlasy vlastníků odpovídají velikosti spoluvlastnických podílů na společných částech.</li>
            <li>Rozhoduje většina hlasů přítomných, nevyžadují-li zákon nebo stanovy jinou většinu; některá rozhodnutí vyžadují souhlas všech nebo kvalifikovanou většinu.</li>
            <li>Zápis se pořizuje do 30 dní od ukončení shromáždění.</li>
            <li>Rozhodování mimo zasedání – per rollam (zejm. § 1210 a násl.): lhůta pro vyjádření je 15 dní, nevyjádření = nesouhlas, většina se počítá ze všech hlasů.</li>
          </ul>
          <p>Podle stanov (upravíte v Nastavení):</p>
          <ul className="list-disc pl-5 space-y-1">
            <li>
              Není-li shromáždění usnášeníschopné, lze do {settings.substitute_days} dní svolat náhradní shromáždění se stejným programem.
              To je usnášeníschopné za přítomnosti vlastníků s alespoň {fmtPct(settings.substitute_quorum_percent)} všech hlasů; většiny se nemění.
            </li>
            <li>Per rollam: vlastník se vyjadřuje do {settings.per_rollam_days} dnů od doručení výzvy; pozdější odpovědi se nezapočítávají.</li>
          </ul>
          <p className="text-fg-3">Informace jsou orientační; v pochybnostech rozhodují stanovy a výklad zákona.</p>
        </div>
      )}
    </div>
  );
}

export default function MeetingsView() {
  const [year, setYear] = useState(() => new Date().getFullYear());
  const [allYears, setAllYears] = useState(false);
  const [selected, setSelected] = useState(null);
  const [creating, setCreating] = useState(null); // null | 'assembly' | 'per_rollam'

  const key = `meetings/list/${allYears ? 'all' : year}`;
  const { data, loading, error, reload } = useApi(key, () => getMeetings(allYears ? null : year), [year, allYears], { keepPreviousData: true });

  if (selected) {
    return <MeetingDetail meetingId={selected} onBack={() => setSelected(null)} />;
  }

  if (loading && !data) return <div className="py-16 text-center text-sm text-fg-3">Načítám shromáždění…</div>;
  if (error && !data) {
    return (
      <div className="panel p-6">
        <p className="font-semibold text-bad">Seznam shromáždění se nepodařilo načíst</p>
        <p className="text-sm text-fg-2 mt-1">{error.message}</p>
        <button onClick={() => reload().catch(() => {})} className="btn mt-3">Zkusit znovu</button>
      </div>
    );
  }

  const meetings = data.meetings;
  const create = async (f) => {
    try {
      const m = await createMeeting(f);
      toast.success(f.kind === 'per_rollam' ? 'Rozhodování per rollam založeno.' : 'Shromáždění naplánováno.');
      invalidate('meetings');
      setCreating(null);
      setSelected(m.id);
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const planned = meetings.filter((m) => m.status === 'planned').length;
  const held = meetings.filter((m) => m.status !== 'planned' && m.kind !== 'per_rollam').length;
  const perRollam = meetings.filter((m) => m.kind === 'per_rollam').length;
  const minutesDue = meetings.filter((m) => ['overdue', 'pending'].includes(m.deadlines.minutes.status)).length;

  return (
    <div className="space-y-6">
      <div>
        <PageHeader
          title="Shromáždění"
          meta={`Shromáždění vlastníků a rozhodování per rollam · pozvánka ${data.settings.invitation_days} dní předem, zápis do ${data.settings.minutes_days} dní`}
          actions={
            <>
              {!allYears && <YearSwitch year={year} onChange={setYear} />}
              <button className={`btn ${allYears ? 'btn-primary' : ''}`} onClick={() => setAllYears(!allYears)} aria-pressed={allYears}>
                Všechny roky
              </button>
              <button className="btn" onClick={() => setCreating('per_rollam')}><Plus /> Per rollam</button>
              <button className="btn btn-primary" onClick={() => setCreating('assembly')}><Plus /> Nové shromáždění</button>
            </>
          }
        />
        <StatRow items={[
          { label: allYears ? 'Shromáždění celkem' : `Proběhlá shromáždění ${year}`, value: String(held), note: 'proběhlá nebo uzavřená' },
          { label: 'Plánovaná', value: String(planned), tone: planned ? 'accent' : undefined },
          { label: 'Per rollam', value: String(perRollam) },
          { label: 'Zápis k vyhotovení', value: String(minutesDue), tone: minutesDue ? 'warn' : undefined, note: `lhůta ${data.settings.minutes_days} dní` },
        ]} />
      </div>

      {data.held_in_current_year === 0 && (
        <Notice kind="warn">
          V roce {data.current_year} zatím neproběhlo žádné shromáždění vlastníků. Shromáždění se má konat alespoň jednou ročně
          {data.planned_in_current_year > 0 ? ' – jedno je naplánované.' : '. Naplánujte ho tlačítkem „Nové shromáždění“.'}
        </Notice>
      )}

      {meetings.length === 0 ? (
        <div className="panel p-6 text-center">
          <p className="text-sm font-medium">{allYears ? 'Zatím žádná shromáždění' : `V roce ${year} žádná shromáždění`}</p>
          <p className="text-xs text-fg-3 mt-1">Naplánujte shromáždění: program, pozvánka, prezence, hlasování a zápis na jednom místě.</p>
        </div>
      ) : (
        <div className="panel overflow-x-auto">
          <table className="table">
            <thead>
              <tr>
                <th>Datum</th>
                <th>Název</th>
                <th>Druh</th>
                <th>Stav</th>
                <th>Body</th>
                <th>Usnášeníschopnost</th>
                <th>Lhůty</th>
              </tr>
            </thead>
            <tbody>
              {meetings.map((m) => (
                <tr key={m.id} className="cursor-pointer" onClick={() => setSelected(m.id)}>
                  <td className="whitespace-nowrap">{fmtDate(m.meeting_date)}</td>
                  <td className="min-w-[200px]">
                    <button type="button" className="link text-left" onClick={(e) => { e.stopPropagation(); setSelected(m.id); }}>{m.title}</button>
                    {m.location && <div className="text-2xs text-fg-3">{m.location}</div>}
                    {m.substitute_for && (
                      <div className="text-2xs text-fg-2">
                        náhradní za{' '}
                        <button type="button" className="link" onClick={(e) => { e.stopPropagation(); setSelected(m.substitute_for.id); }}>
                          shromáždění {fmtDate(m.substitute_for.meeting_date)}
                        </button>
                        {m.substitute_deadline?.status === 'late' && (
                          <span className="status status-warn ml-1" title={m.substitute_deadline.message}>po lhůtě</span>
                        )}
                      </div>
                    )}
                    {m.substitutes?.map((s) => (
                      <div key={s.id} className="text-2xs text-fg-2">
                        nebylo usnášeníschopné →{' '}
                        <button type="button" className="link" onClick={(e) => { e.stopPropagation(); setSelected(s.id); }}>
                          náhradní {fmtDate(s.meeting_date)}
                        </button>
                      </div>
                    ))}
                  </td>
                  <td className="text-fg-2">{m.kind_label}</td>
                  <td><span className={`status ${STATUS_CLASS[m.status]}`}>{STATUS_LABEL[m.status]}</span></td>
                  <td className="text-fg-2 whitespace-nowrap">
                    {m.items_count === 0 ? <span className="text-fg-3">bez programu</span> : (
                      <>
                        {m.items_count} {m.items_count === 1 ? 'bod' : m.items_count < 5 ? 'body' : 'bodů'}
                        {(m.approved_count > 0 || m.rejected_count > 0) && (
                          <span className="text-fg-3"> · {m.approved_count} přijato{m.rejected_count ? `, ${m.rejected_count} ne` : ''}</span>
                        )}
                      </>
                    )}
                  </td>
                  <td className="whitespace-nowrap">
                    {m.kind === 'per_rollam'
                      ? <span className="text-fg-2">odpovědělo {m.responded_count}/{m.apartments_count}</span>
                      : !m.attendance_recorded
                        ? <span className="text-fg-3">–</span>
                        : <span className={`status ${m.quorate ? 'status-ok' : 'status-bad'}`}>{m.quorate ? 'ano' : 'ne'} ({fmtPct(m.present_percent)})</span>}
                  </td>
                  <td><DeadlineCell m={m} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <LegalHelp settings={data.settings} />

      {creating && (
        <Modal title={creating === 'per_rollam' ? 'Nové rozhodování per rollam' : 'Nové shromáždění'} onClose={() => setCreating(null)} maxWidth="max-w-2xl">
          <MeetingForm
            meeting={{ kind: creating, chair_name: data.svj?.chairman_name || '' }}
            settings={data.settings}
            compact
            onSubmit={create}
            submitLabel="Založit"
          />
        </Modal>
      )}
    </div>
  );
}
