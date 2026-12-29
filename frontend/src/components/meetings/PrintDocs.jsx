import { bodyName, chairRole } from '../../lib/statutory';
import React, { useState } from 'react';
import Overlay from '../../design/Overlay';
import { FileDown, Printer } from 'lucide-react';
import { canSavePdf, savePagePdf } from '../../lib/desktop';
import { toast } from '../../ui/toast';
import { fmtDate, fmtPct, isPerRollam, perRollamDays, quorumSentence, todayIso, VOTE_LABEL } from './format';

/** Tiskový náhled – vždy bílý papír A4 (vzor: upomínka v Dlužnících). */
export function PrintOverlay({ title, filename, onClose, children, extraActions }) {
  const [saving, setSaving] = useState(false);
  const savePdf = async () => {
    setSaving(true);
    try {
      const path = await savePagePdf(filename);
      if (path) toast.success(`PDF uloženo: ${path}`);
    } catch (err) {
      toast.error(`PDF se nepodařilo uložit: ${err.message}`);
    } finally {
      setSaving(false);
    }
  };
  return (
    <Overlay onClose={onClose} label={title} className="p-4 sm:p-6 print:p-0 print:bg-surface print:static">
      <div className="paper max-w-3xl mx-auto bg-surface rounded-md print:border-none p-6 sm:p-8 space-y-6">
        <div className="no-print flex flex-wrap justify-between items-center gap-3 pb-4 border-b border-line">
          <span className="font-semibold">{title}</span>
          <div className="flex flex-wrap items-center gap-2">
            {extraActions}
            {canSavePdf() && (
              <button onClick={savePdf} disabled={saving} className="btn">
                <FileDown /> {saving ? 'Ukládám PDF…' : 'Uložit PDF'}
              </button>
            )}
            <button onClick={() => window.print()} className="btn btn-primary">
              <Printer /> {canSavePdf() ? 'Vytisknout' : 'Vytisknout / Uložit do PDF'}
            </button>
            <button onClick={onClose} className="btn">Zavřít</button>
          </div>
        </div>
        <div className="border border-line-strong rounded-md p-8 text-fg text-ui leading-relaxed space-y-5 print:border-none print:p-0 text-left">
          {children}
        </div>
      </div>
    </Overlay>
  );
}

function SvjHead({ svj, right }) {
  return (
    <div className="flex justify-between items-start border-b-2 border-fg pb-4 gap-6">
      <div>
        <div className="text-base font-semibold">{svj?.name || 'Společenství vlastníků jednotek'}</div>
        <div className="text-fg-2">{svj?.address}</div>
        <div className="text-fg-2">IČO: <span className="font-mono">{svj?.ico || '–'}</span></div>
      </div>
      <div className="text-right text-fg-2 text-xs">{right}</div>
    </div>
  );
}

function Signature({ name, role }) {
  return (
    <div className="text-center min-w-[200px]">
      <div className="border-t border-fg pt-1 font-semibold">{name || '……………………'}</div>
      <div className="text-fg-2 text-xs">{role}</div>
    </div>
  );
}

const cell = 'p-2 border-r border-line-strong';

export function InvitationDoc({ meeting: m, svj }) {
  return (
    <>
      <SvjHead svj={svj} right={<div>Dne {fmtDate(m.invitation_sent_date || todayIso())}</div>} />
      <h1 className="text-lg font-semibold tracking-tight">
        POZVÁNKA na {m.kind === 'founding' ? 'ustavující shromáždění' : m.is_substitute ? 'náhradní shromáždění vlastníků jednotek' : 'shromáždění vlastníků jednotek'}
      </h1>
      <p>Vážená paní, vážený pane,</p>
      <p>{bodyName(svj)} společenství Vás zve na {m.is_substitute ? 'náhradní shromáždění' : 'shromáždění'} vlastníků jednotek, které se koná:</p>
      <div className="border border-line-strong rounded-md p-4 grid grid-cols-[auto_1fr] gap-y-1 gap-x-6">
        <span className="text-fg-2">Datum</span>
        <span className="font-semibold">{fmtDate(m.meeting_date)}{m.meeting_time ? ` v ${m.meeting_time}` : ''}</span>
        <span className="text-fg-2">Místo</span>
        <span className="font-semibold">{m.location || '……………………'}</span>
      </div>
      <div>
        <div className="font-semibold mb-2">Program</div>
        {m.items.length === 0 ? (
          <p className="text-fg-3">Program zatím nebyl stanoven.</p>
        ) : (
          <ol className="space-y-2">
            {m.items.map((it) => (
              <li key={it.id}>
                <span className="font-semibold">{it.order_no}. {it.title}</span>
                {it.proposal && <div className="text-fg-2 pl-4">Návrh usnesení: {it.proposal}</div>}
              </li>
            ))}
          </ol>
        )}
      </div>
      {m.is_substitute && (
        <p className="border border-line-strong rounded-md p-3">
          <strong>Náhradní shromáždění.</strong> {quorumSentence(m)} Program je stejný jako u původního shromáždění.
        </p>
      )}
      <p>
        Nemůžete-li se shromáždění zúčastnit osobně, můžete se nechat zastoupit zmocněncem na základě písemné plné moci.
        {m.is_substitute
          ? ' Hlasy vlastníků odpovídají velikosti jejich spoluvlastnických podílů na společných částech domu; o usnesení rozhoduje většina hlasů přítomných, nevyžadují-li stanovy nebo zákon jinou většinu.'
          : ' Shromáždění je usnášeníschopné, jsou-li přítomni vlastníci jednotek, kteří mají většinu všech hlasů; hlasy vlastníků odpovídají velikosti jejich spoluvlastnických podílů na společných částech domu.'}
      </p>
      <div className="pt-8 flex justify-end">
        <Signature name={svj?.chairman_name} role={chairRole(svj)} />
      </div>
      <div className="print-page-break" />
      <ProxyForm meeting={m} svj={svj} />
    </>
  );
}

/** Vzor plné moci jako druhá strana pozvánky. */
function ProxyForm({ meeting: m, svj }) {
  return (
    <div className="space-y-4 pt-6 border-t border-dashed border-line-strong print:border-none print:pt-0">
      <h2 className="text-base font-semibold">PLNÁ MOC</h2>
      <p>
        Já, níže podepsaný(á) …………………………………………, vlastník jednotky č. ……… v domě {svj?.address || '……………………'},
        zmocňuji …………………………………………, nar. ……………………, bytem …………………………………………,
        aby mě zastupoval(a) na {m.is_substitute ? 'náhradním shromáždění' : 'shromáždění'} vlastníků jednotek {svj?.name || 'SVJ'} dne {fmtDate(m.meeting_date)}
        a hlasoval(a) jménem mým ve všech bodech programu.
      </p>
      <div className="pt-8 flex justify-between gap-8">
        <Signature name="" role="podpis zmocnitele, datum" />
        <Signature name="" role="plnou moc přijímám – podpis zmocněnce" />
      </div>
    </div>
  );
}

export function PerRollamDoc({ meeting: m, svj, apartment }) {
  return (
    <>
      <SvjHead svj={svj} right={<div>Dne {fmtDate(m.invitation_sent_date || todayIso())}</div>} />
      <h1 className="text-lg font-semibold tracking-tight">VÝZVA k hlasování mimo zasedání (per rollam)</h1>
      <p>Vážená paní, vážený pane,</p>
      <p>
        předkládáme Vám k rozhodnutí mimo zasedání shromáždění tyto návrhy usnesení. Své vyjádření prosím doručte
        písemně s podpisem <strong>do {perRollamDays(m)} dnů od doručení výzvy, nejpozději do {fmtDate(m.meeting_date)}</strong>.
        Nevyjádříte-li se v této lhůtě, platí, že s návrhem nesouhlasíte; k vyjádření doručenému po lhůtě se nepřihlíží.
        Usnesení je přijato, vyjádří-li souhlas potřebná většina všech hlasů.
      </p>
      <table className="w-full border border-line-strong border-collapse text-xs">
        <thead>
          <tr className="border-b border-line-strong text-fg-2 text-left">
            <th className={`${cell} font-semibold`}>Návrh usnesení</th>
            <th className={`${cell} font-semibold text-center w-14`}>Pro</th>
            <th className={`${cell} font-semibold text-center w-14`}>Proti</th>
            <th className="p-2 font-semibold text-center w-20">Zdržuji se</th>
          </tr>
        </thead>
        <tbody>
          {m.items.map((it) => (
            <tr key={it.id} className="border-b border-line">
              <td className={cell}>
                <div className="font-semibold">{it.order_no}. {it.title}</div>
                <div className="text-fg-2">{it.proposal || it.title}</div>
                <div className="text-fg-3 text-2xs">Potřebná většina: {it.majority_rule}</div>
              </td>
              <td className={`${cell} text-center`}>☐</td>
              <td className={`${cell} text-center`}>☐</td>
              <td className="p-2 text-center">☐</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="border border-line-strong rounded-md p-4 grid grid-cols-[auto_1fr] gap-y-2 gap-x-6">
        <span className="text-fg-2">Jednotka č.</span>
        <span>{apartment ? `${apartment.unit_number} – ${apartment.designation}` : '……………………'}</span>
        <span className="text-fg-2">Vlastník</span>
        <span>{apartment ? apartment.owner_name : '……………………………………'}</span>
        <span className="text-fg-2">Datum a podpis</span>
        <span>……………………………………</span>
      </div>
      <div className="pt-6 flex justify-end">
        <Signature name={svj?.chairman_name} role={chairRole(svj)} />
      </div>
    </>
  );
}

const units = (ids, apts) =>
  ids.map((id) => apts.find((a) => a.apartment_id === id)).filter(Boolean).map((a) => `č. ${a.unit_number}`).join(', ');

export function MinutesDoc({ meeting: m, svj }) {
  const pr = isPerRollam(m);
  const apts = m.apartments;
  const present = apts.filter((a) => a.present);
  return (
    <>
      <SvjHead svj={svj} right={<div>{pr ? 'Termín pro odpovědi' : 'Datum konání'}: {fmtDate(m.meeting_date)}</div>} />
      <h1 className="text-lg font-semibold tracking-tight">
        {pr ? 'ZÁPIS o rozhodování mimo zasedání (per rollam)'
          : m.kind === 'founding' ? 'ZÁPIS z ustavujícího shromáždění společenství vlastníků jednotek'
            : m.is_substitute ? 'ZÁPIS z náhradního shromáždění vlastníků jednotek' : 'ZÁPIS ze shromáždění vlastníků jednotek'}
      </h1>
      <div className="grid grid-cols-[auto_1fr] gap-y-1 gap-x-6">
        {pr ? (
          <>
            <span className="text-fg-2">Výzva rozeslána</span><span>{fmtDate(m.invitation_sent_date)}</span>
            <span className="text-fg-2">Termín pro odpovědi</span><span>{fmtDate(m.meeting_date)}</span>
          </>
        ) : (
          <>
            <span className="text-fg-2">Datum a čas</span><span>{fmtDate(m.meeting_date)}{m.meeting_time ? ` v ${m.meeting_time}` : ''}</span>
            <span className="text-fg-2">Místo</span><span>{m.location || '–'}</span>
            <span className="text-fg-2">Pozvánka rozeslána</span><span>{fmtDate(m.invitation_sent_date)}</span>
            {m.is_substitute && m.substitute_for && (
              <>
                <span className="text-fg-2">Náhradní za</span>
                <span>shromáždění ze dne {fmtDate(m.substitute_for.meeting_date)}, které nebylo usnášeníschopné</span>
              </>
            )}
          </>
        )}
        <span className="text-fg-2">{pr ? 'Vyhodnotil' : 'Předsedající'}</span><span>{m.chair_name || '–'}</span>
        <span className="text-fg-2">Zapisovatel</span><span>{m.recorder_name || '–'}</span>
      </div>

      {/* Prezence / odpovědi */}
      <div>
        <div className="font-semibold mb-2">{pr ? 'Vlastníci a jejich podíly' : 'Prezenční listina'}</div>
        <table className="w-full border border-line-strong border-collapse text-xs">
          <thead>
            <tr className="border-b border-line-strong text-fg-2 text-left">
              <th className={`${cell} font-semibold`}>Jednotka</th>
              <th className={`${cell} font-semibold`}>Vlastník</th>
              <th className={`${cell} font-semibold text-right`}>Podíl (hlasy)</th>
              <th className="p-2 font-semibold">{pr ? 'Odpověď doručena' : 'Účast'}</th>
            </tr>
          </thead>
          <tbody>
            {apts.map((a) => {
              const dates = pr
                ? [...new Set(m.items.flatMap((it) => it.votes.filter((v) => v.apartment_id === a.apartment_id).map((v) => v.response_date)))].filter(Boolean)
                : [];
              return (
                <tr key={a.apartment_id} className="border-b border-line">
                  <td className={cell}>č. {a.unit_number}</td>
                  <td className={cell}>{a.owner_name}</td>
                  <td className={`${cell} text-right tabular-nums`}>{fmtPct(a.share_percent)}</td>
                  <td className="p-2">
                    {pr
                      ? (dates.length
                        ? dates.map((d) => (d > m.meeting_date ? `${fmtDate(d)} (po termínu – nezapočteno)` : fmtDate(d))).join(', ')
                        : 'nevyjádřil se')
                      : !a.present
                        ? 'nepřítomen'
                        : a.representation === 'proxy'
                          ? `zmocněnec ${a.proxy_name}${a.proxy_document ? ' (plná moc doložena)' : ' (plná moc NEdoložena)'}`
                          : `osobně${a.attendee_name ? ` (${a.attendee_name})` : ''}`}
                  </td>
                </tr>
              );
            })}
          </tbody>
          {!pr && (
            <tfoot>
              <tr className="border-t-2 border-fg">
                <td colSpan={2} className="p-2 font-semibold text-right">Přítomno ({present.length} z {apts.length} jednotek)</td>
                <td className={`${cell} font-semibold text-right tabular-nums`}>{fmtPct(m.present_percent)}</td>
                <td />
              </tr>
            </tfoot>
          )}
        </table>
      </div>

      {!pr && (
        <p>
          Přítomni jsou vlastníci jednotek s {fmtPct(m.present_percent)} všech hlasů. {m.is_substitute ? 'Náhradní shromáždění' : 'Shromáždění'}{' '}
          <strong>{m.quorate ? 'je usnášeníschopné' : 'NENÍ usnášeníschopné'}</strong>{' '}
          {m.is_substitute
            ? `(k usnášeníschopnosti náhradního shromáždění je podle stanov třeba přítomnost vlastníků s alespoň ${fmtPct(m.quorum_percent ?? 51)} všech hlasů).`
            : '(k usnášeníschopnosti je třeba přítomnost vlastníků s většinou všech hlasů).'}
        </p>
      )}
      {pr && (
        <p>
          Odpověď doručilo {m.responded_count} z {m.apartments_count} vlastníků. U rozhodování per rollam se většina počítá
          ze všech hlasů; kdo se ve lhůtě nevyjádřil, nesouhlasí.
        </p>
      )}

      {/* Body programu */}
      <div className="space-y-4">
        <div className="font-semibold">{pr ? 'Hlasování o návrzích usnesení' : 'Projednané body a hlasování'}</div>
        {m.items.map((it) => {
          const by = (k) => it.votes.filter((v) => v.vote === k && !v.late).map((v) => v.apartment_id);
          const base = pr ? m.total_votes : m.present_votes;
          const pct = (v) => (base ? (v / base) * 100 : 0);
          return (
            <div key={it.id} className="border border-line-strong rounded-md p-3 space-y-1.5 break-inside-avoid">
              <div className="font-semibold">{it.order_no}. {it.title}</div>
              {it.proposal && <div className="text-fg-2">Návrh usnesení: {it.proposal}</div>}
              <div className="text-xs grid grid-cols-3 gap-2">
                {['for', 'against', 'abstain'].map((k) => {
                  const val = k === 'for' ? it.votes_for : k === 'against' ? it.votes_against : it.votes_abstain;
                  return (
                    <div key={k}>
                      <span className="text-fg-2">{VOTE_LABEL[k]}:</span>{' '}
                      <span className="font-semibold tabular-nums">{fmtPct(pct(val))}</span>
                      {by(k).length > 0 && <span className="text-fg-3"> ({units(by(k), apts)})</span>}
                    </div>
                  );
                })}
              </div>
              <div className="text-xs text-fg-2">
                Potřebná většina: {it.majority_rule}{pr ? '' : ` (z ${fmtPct(m.present_percent)} přítomných hlasů)`}.
              </div>
              <div>
                Výsledek: <strong>{it.result === 'approved' ? 'USNESENÍ BYLO PŘIJATO' : it.result === 'rejected' ? 'USNESENÍ NEBYLO PŘIJATO' : 'nevyhodnoceno'}</strong>
                {it.result_override && <span className="text-fg-2"> – výsledek stanoven ručně: {it.override_note}</span>}
              </div>
              {it.result === 'approved' && (
                <div className="pl-3 border-l-2 border-fg">
                  <span className="text-fg-2">Přijaté znění usnesení: </span>
                  {it.resolution_text || it.proposal || it.title}
                </div>
              )}
            </div>
          );
        })}
        {m.items.length === 0 && <p className="text-fg-3">Žádné body programu.</p>}
      </div>

      {m.note && <p><span className="text-fg-2">Poznámka: </span>{m.note}</p>}

      <p className="text-fg-2">Zápis vyhotoven dne {m.minutes_date ? fmtDate(m.minutes_date) : '……………………'}.</p>
      <div className="pt-10 flex justify-between gap-8">
        <Signature name={m.recorder_name} role="zapisovatel" />
        <Signature name={m.chair_name} role={pr ? `za ${svj?.statutory_body === 'committee' ? 'výbor' : 'předsedu'} SVJ` : 'předsedající'} />
      </div>
    </>
  );
}
