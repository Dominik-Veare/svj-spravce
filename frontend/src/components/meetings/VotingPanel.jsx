import React, { useState } from 'react';
import { Settings2 } from 'lucide-react';
import Notice from '../../design/Notice';
import { getSVJ, overrideMeetingItem, saveMeetingVotes, updateSVJ } from '../../api';
import { invalidate } from '../../lib/useApi';
import { toast } from '../../ui/toast';
import { confirm } from '../../ui/ConfirmDialog';
import { fmtDate, fmtPct, inputCls, isPerRollam, RESULT_CLASS, RESULT_LABEL, todayIso, VOTE_LABEL } from './format';

const VOTE_KEYS = ['for', 'against', 'abstain'];

/** Převezme odkaz na usnesení do Nastavení (svj_info.surplus_resolution_ref); ostatní pole zůstanou. */
async function applySurplusRef(text) {
  if (!(await confirm({
    title: 'Použít v Nastavení',
    message: `Do Nastavení → Přeplatky z vyúčtování se jako odkaz na usnesení vyplní:\n\n„${text}“\n\nOstatní údaje SVJ zůstanou beze změny.`,
    confirmLabel: 'Vyplnit odkaz',
  }))) return;
  try {
    const svj = await getSVJ();
    await updateSVJ({ ...svj, surplus_resolution_ref: text });
    invalidate('svj');
    toast.success(svj.surplus_handling === 'carry_over'
      ? 'Odkaz na usnesení byl uložen do Nastavení.'
      : 'Odkaz uložen. Režim „Převádět do dalšího roku“ zapněte v Nastavení.');
  } catch (err) {
    toast.error(`Chyba: ${err.message}`);
  }
}

function OverrideBox({ item, locked }) {
  const [open, setOpen] = useState(false);
  const [result, setResult] = useState(item.computed_result === 'approved' ? 'rejected' : 'approved');
  const [note, setNote] = useState('');

  const save = async (value) => {
    try {
      await overrideMeetingItem(item.id, value, note);
      invalidate('meetings');
      setOpen(false);
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  if (item.result_override) {
    return (
      <div className="text-xs text-fg-2 flex flex-wrap items-center gap-2">
        <span>Výsledek přepsán ručně: {item.override_note}</span>
        <span className="text-fg-3">(automaticky: {RESULT_LABEL[item.computed_result]})</span>
        {!locked && <button className="btn btn-sm" onClick={() => save(null)}>Vrátit automatické vyhodnocení</button>}
      </div>
    );
  }
  if (locked) return null;
  if (!open) {
    return <button className="btn btn-ghost btn-sm" onClick={() => setOpen(true)}>Přepsat výsledek ručně…</button>;
  }
  return (
    <div className="flex flex-wrap items-end gap-2">
      <select value={result} onChange={(e) => setResult(e.target.value)} className={inputCls}>
        <option value="approved">Přijato</option>
        <option value="rejected">Nepřijato</option>
      </select>
      <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Odůvodnění (povinné)"
        className={`${inputCls} flex-1 min-w-[220px]`} />
      <button className="btn btn-sm btn-primary" disabled={!note.trim()} onClick={() => save(result)}>Uložit</button>
      <button className="btn btn-sm" onClick={() => setOpen(false)}>Zrušit</button>
    </div>
  );
}

function ItemVoting({ meeting, item, locked }) {
  const pr = isPerRollam(meeting);
  const [respDate, setRespDate] = useState({});
  const voters = pr ? meeting.apartments : meeting.apartments.filter((a) => a.present);
  const voteOf = (aid) => item.votes.find((v) => v.apartment_id === aid);

  const send = async (votes) => {
    try {
      await saveMeetingVotes(item.id, votes);
      invalidate('meetings');
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };
  const setVote = (aid, vote) =>
    send([{ apartment_id: aid, vote, response_date: pr ? (respDate[aid] || voteOf(aid)?.response_date || todayIso()) : '' }]);
  const allFor = () => send(voters.map((a) => ({ apartment_id: a.apartment_id, vote: 'for', response_date: pr ? (respDate[a.apartment_id] || todayIso()) : '' })));

  const base = item.base_votes || 0;
  const pctOf = (v) => (base ? (v / base) * 100 : 0);

  return (
    <div className="panel p-4 space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="font-semibold">{item.order_no}. {item.title}</div>
          {item.proposal && <div className="text-xs text-fg-2 whitespace-pre-wrap">{item.proposal}</div>}
          <div className="text-2xs text-fg-3 mt-0.5">
            {item.resolution_type_label}{item.resolution_year ? ` ${item.resolution_year}` : ''} · potřeba {item.majority_rule}
          </div>
        </div>
        <span className={`status ${RESULT_CLASS[item.result]} text-ui`}>{RESULT_LABEL[item.result]}</span>
      </div>

      {voters.length === 0 ? (
        <p className="text-xs text-fg-3">Nejprve vyplňte prezenční listinu – hlasovat mohou jen přítomné byty.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="table">
            <thead>
              <tr>
                <th>Jednotka</th>
                <th>Vlastník</th>
                <th className="text-right">Hlasy</th>
                <th>Hlas</th>
                {pr && <th>Odpověď doručena</th>}
              </tr>
            </thead>
            <tbody>
              {voters.map((a) => {
                const v = voteOf(a.apartment_id);
                return (
                  <tr key={a.apartment_id}>
                    <td className="whitespace-nowrap">č. {a.unit_number}</td>
                    <td>{a.owner_name}{a.representation === 'proxy' && a.present && !pr ? <span className="text-fg-3 text-2xs"> (zmocněnec {a.proxy_name})</span> : null}</td>
                    <td className="amount-cell tabular-nums">{fmtPct(a.share_percent)}</td>
                    <td>
                      <div className="inline-flex gap-1" role="radiogroup" aria-label={`Hlas bytu č. ${a.unit_number}`}>
                        {VOTE_KEYS.map((k) => (
                          <button key={k} type="button" disabled={locked} role="radio" aria-checked={v?.vote === k}
                            className={`btn btn-sm ${v?.vote === k ? 'btn-primary' : ''}`}
                            onClick={() => setVote(a.apartment_id, v?.vote === k ? null : k)}>
                            {VOTE_LABEL[k]}
                          </button>
                        ))}
                      </div>
                    </td>
                    {pr && (
                      <td>
                        <input type="date" disabled={locked} className={inputCls}
                          value={respDate[a.apartment_id] ?? v?.response_date ?? ''}
                          onChange={(e) => {
                            const d = e.target.value;
                            setRespDate((p) => ({ ...p, [a.apartment_id]: d }));
                            if (v && d) send([{ apartment_id: a.apartment_id, vote: v.vote, response_date: d }]);
                          }} />
                        {v?.late && (
                          <span className="status status-bad ml-2" title={`Odpověď doručena po termínu ${fmtDate(meeting.meeting_date)} – nezapočítává se.`}>
                            po termínu
                          </span>
                        )}
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
        <div><span className="label">Pro</span><div className="font-semibold tabular-nums">{fmtPct(pctOf(item.votes_for))}</div></div>
        <div><span className="label">Proti</span><div className="font-semibold tabular-nums">{fmtPct(pctOf(item.votes_against))}</div></div>
        <div><span className="label">Zdržel se</span><div className="font-semibold tabular-nums">{fmtPct(pctOf(item.votes_abstain))}</div></div>
        <div><span className="label">{pr ? 'Nevyjádřili se' : 'Nehlasovali'}</span><div className="font-semibold tabular-nums">{fmtPct(pctOf(item.votes_not_cast))}</div></div>
      </div>
      <div className="text-2xs text-fg-3">
        Procenta {pr ? 'ze všech hlasů' : 'z hlasů přítomných'}. Pro: {fmtPct(item.for_percent_of_all)} všech hlasů.
        {item.computed_reason && <> Stav: {item.computed_reason}.</>}
      </div>

      <div className="flex flex-wrap items-center gap-2 justify-between">
        <div className="flex flex-wrap gap-2">
          {!locked && voters.length > 0 && <button className="btn btn-sm" onClick={allFor}>Všichni pro</button>}
          {item.surplus_ref_text && (
            <button className="btn btn-sm" onClick={() => applySurplusRef(item.surplus_ref_text)}
              title={item.surplus_ref_text}>
              <Settings2 /> Použít v Nastavení
            </button>
          )}
        </div>
        <OverrideBox key={`${item.result_override}-${item.computed_result}`} item={item} locked={locked} />
      </div>
    </div>
  );
}

export default function VotingPanel({ meeting, locked }) {
  const pr = isPerRollam(meeting);
  return (
    <div className="space-y-3">
      {!pr && !meeting.quorate && meeting.present_count > 0 && (
        <Notice kind="bad">
          {meeting.is_substitute ? 'Náhradní shromáždění' : 'Shromáždění'} není usnášeníschopné ({fmtPct(meeting.present_percent)} hlasů,
          potřeba {meeting.quorum_rule}) – žádné usnesení nemůže být přijato.
        </Notice>
      )}
      {pr && (
        <Notice kind="info">
          Odpovědi vlastníků zaznamenávejte s datem doručení. Většina se počítá ze všech hlasů; po termínu
          {` ${fmtDate(meeting.meeting_date)} `}se nevyjádření počítá jako nesouhlas a odpovědi doručené později se nezapočítávají.
          {meeting.late_responses_count > 0 && ` Pozdě doručené odpovědi (nezapočítány): ${meeting.late_responses_count}.`}
        </Notice>
      )}
      {meeting.items.length === 0 && <p className="text-xs text-fg-3">Program nemá žádné body.</p>}
      {meeting.items.map((it) => <ItemVoting key={it.id} meeting={meeting} item={it} locked={locked} />)}
    </div>
  );
}
