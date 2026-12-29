import React, { useMemo, useState } from 'react';
import { Save } from 'lucide-react';
import Notice from '../../design/Notice';
import StatRow from '../../design/StatRow';
import { saveMeetingAttendance } from '../../api';
import { invalidate } from '../../lib/useApi';
import { toast } from '../../ui/toast';
import { fmtPct, inputCls } from './format';

const toEntry = (a) => ({
  apartment_id: a.apartment_id,
  present: a.present,
  representation: a.representation || 'personal',
  attendee_name: a.attendee_name || '',
  proxy_name: a.proxy_name || '',
  proxy_document: a.proxy_document,
  note: a.note || '',
});

/** Prezenční listina: přítomnost, zastoupení zmocněncem, podíly a usnášeníschopnost. */
export default function AttendancePanel({ meeting, locked }) {
  const [rows, setRows] = useState(() => meeting.apartments.map(toEntry));
  const [busy, setBusy] = useState(false);
  const byId = Object.fromEntries(meeting.apartments.map((a) => [a.apartment_id, a]));
  const dirty = JSON.stringify(rows) !== JSON.stringify(meeting.apartments.map(toEntry));

  const upd = (id, patch) => setRows((rs) => rs.map((r) => (r.apartment_id === id ? { ...r, ...patch } : r)));

  // Živý přepočet před uložením (stejné pravidlo jako backend: > 50 % všech hlasů,
  // u náhradního shromáždění alespoň quorum_percent % všech hlasů – přesně vyhodnotí backend)
  const qp = meeting.is_substitute ? meeting.quorum_percent : null;
  const live = useMemo(() => {
    const total = meeting.apartments.reduce((s, a) => s + a.weight, 0);
    const present = rows.filter((r) => r.present).reduce((s, r) => s + (byId[r.apartment_id]?.weight || 0), 0);
    const quorate = total > 0 && (qp == null ? present * 2 > total + 1e-9 : present * 100 >= total * qp - 1e-9);
    return { total, present, pct: total ? (present / total) * 100 : 0, quorate };
  }, [rows, meeting.apartments, byId, qp]);

  const save = async () => {
    const missing = rows.find((r) => r.present && r.representation === 'proxy' && !r.proxy_name.trim());
    if (missing) {
      toast.error(`Byt č. ${byId[missing.apartment_id].unit_number}: vyplňte jméno zmocněnce.`);
      return;
    }
    setBusy(true);
    try {
      await saveMeetingAttendance(meeting.id, rows);
      toast.success('Prezenční listina uložena.');
      invalidate('meetings');
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  const presentCount = rows.filter((r) => r.present).length;

  return (
    <div className="space-y-4">
      <StatRow items={[
        { label: 'Přítomno hlasů', value: fmtPct(live.pct), tone: live.quorate ? 'ok' : 'bad', note: `${presentCount} z ${rows.length} jednotek` },
        { label: 'Usnášeníschopnost', value: live.quorate ? 'Ano' : 'Ne', tone: live.quorate ? 'ok' : 'bad', note: qp == null ? 'potřeba více než 50 % všech hlasů' : `náhradní shromáždění: potřeba alespoň ${fmtPct(qp)} všech hlasů` },
        { label: 'Hlasy celkem', value: '100 %', note: 'podle spoluvlastnických podílů' },
      ]} />

      {!live.quorate && presentCount > 0 && (
        <Notice kind="warn">
          {qp == null ? (
            <>
              Přítomní mají {fmtPct(live.pct)} hlasů. Shromáždění není usnášeníschopné – je třeba přítomnost vlastníků
              s většinou (více než polovinou) všech hlasů. Přesně 50 % nestačí.
            </>
          ) : (
            <>
              Přítomní mají {fmtPct(live.pct)} hlasů. Náhradní shromáždění je podle stanov usnášeníschopné za přítomnosti
              vlastníků, kteří mají alespoň {fmtPct(qp)} všech hlasů.
            </>
          )}
        </Notice>
      )}

      <div className="panel overflow-x-auto">
        <table className="table">
          <thead>
            <tr>
              <th>Jednotka</th>
              <th>Vlastník</th>
              <th className="text-right">Podíl</th>
              <th>Přítomen</th>
              <th>Zastoupení</th>
              <th>Jméno přítomného / zmocněnce</th>
              <th>Plná moc</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const a = byId[r.apartment_id];
              return (
                <tr key={r.apartment_id}>
                  <td className="whitespace-nowrap font-medium">č. {a.unit_number}</td>
                  <td>{a.owner_name}</td>
                  <td className="amount-cell tabular-nums" title={`${a.area_sqm} m²`}>{fmtPct(a.share_percent)}</td>
                  <td>
                    <label className="inline-flex items-center gap-1.5 cursor-pointer">
                      <input type="checkbox" checked={r.present} disabled={locked}
                        onChange={(e) => upd(r.apartment_id, { present: e.target.checked })} />
                      <span className="text-xs">{r.present ? 'ano' : 'ne'}</span>
                    </label>
                  </td>
                  <td>
                    <select value={r.representation} disabled={locked || !r.present} className={inputCls}
                      onChange={(e) => upd(r.apartment_id, { representation: e.target.value })}>
                      <option value="personal">Osobně</option>
                      <option value="proxy">Zmocněnec</option>
                    </select>
                  </td>
                  <td>
                    {r.representation === 'proxy' ? (
                      <input value={r.proxy_name} disabled={locked || !r.present} placeholder="jméno zmocněnce"
                        className={`${inputCls} w-full min-w-[160px]`}
                        onChange={(e) => upd(r.apartment_id, { proxy_name: e.target.value })} />
                    ) : (
                      <input value={r.attendee_name} disabled={locked || !r.present} placeholder="nepovinné (spoluvlastník)"
                        className={`${inputCls} w-full min-w-[160px]`}
                        onChange={(e) => upd(r.apartment_id, { attendee_name: e.target.value })} />
                    )}
                  </td>
                  <td>
                    {r.representation === 'proxy' && r.present ? (
                      <label className="inline-flex items-center gap-1.5 cursor-pointer">
                        <input type="checkbox" checked={r.proxy_document} disabled={locked}
                          onChange={(e) => upd(r.apartment_id, { proxy_document: e.target.checked })} />
                        <span className={`text-xs ${r.proxy_document ? '' : 'text-warn'}`}>{r.proxy_document ? 'doložena' : 'chybí'}</span>
                      </label>
                    ) : <span className="text-fg-3 text-xs">–</span>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {!locked && (
        <div className="flex items-center justify-end gap-3">
          {dirty && <span className="text-xs text-warn">Neuložené změny</span>}
          <button className="btn btn-sm" onClick={() => setRows((rs) => rs.map((r) => ({ ...r, present: true })))}>
            Všichni přítomni
          </button>
          <button className="btn btn-primary" onClick={save} disabled={busy || !dirty}>
            <Save /> {busy ? 'Ukládám…' : 'Uložit prezenci'}
          </button>
        </div>
      )}
      <p className="text-2xs text-fg-3">
        Hlasy odpovídají spoluvlastnickým podílům (podlahová plocha bytu / součet ploch, stejně jako ve vyúčtování).
        Při uložení se smažou hlasy bytů, které nejsou přítomné.
      </p>
    </div>
  );
}
