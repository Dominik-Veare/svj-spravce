import React, { useState } from 'react';
import Modal from './Modal';
import { fmtDate, fmtNum } from '../lib/format';

/** Okna pro peníze mezi účtem SVJ a předsedou: přeplatek proplacení a hromadné označení proplacených výdajů. */

const inputCls = 'w-full px-3 py-2 border rounded-md text-ui';

export function OverpaymentModal({ expense, onClose, onSubmit }) {
  const originalTransfer = Number(expense.amount) + Number(expense.overpaid || 0);
  const alreadyReturned = Number(expense.overpaid_returned || 0);
  const [transferred, setTransferred] = useState(originalTransfer);
  const [cost, setCost] = useState(expense.overpaid > 0 ? expense.amount : '');
  const [date, setDate] = useState((expense.payer === 'chairman' && expense.reimbursement_date) || expense.date);
  const [returned, setReturned] = useState(false);
  const [returnDate, setReturnDate] = useState('');
  const [saving, setSaving] = useState(false);

  const diff = Math.round((Number(transferred) - Number(cost)) * 100) / 100;
  const valid = Number(cost) > 0 && diff >= 0;
  const rest = Math.round((diff - alreadyReturned) * 100) / 100;

  const submit = async (e) => {
    e.preventDefault();
    setSaving(true);
    await onSubmit({
      actual_cost: Number(cost),
      transferred: Number(transferred),
      transfer_date: date,
      returned_date: returned && rest > 0 ? returnDate : '',
    });
    setSaving(false);
  };

  return (
    <Modal
      title="Proplaceno víc, než byl náklad"
      subtitle={`${expense.description}, ${fmtDate(expense.date)}`}
      onClose={onClose}
      maxWidth="max-w-md"
    >
      <form onSubmit={submit} className="space-y-4 text-ui">
        <div className="grid grid-cols-2 gap-3">
          <label className="block space-y-1">
            <span className="label">Z účtu SVJ odešlo (Kč)</span>
            <input type="number" step="0.01" min="0.01" required value={transferred} onChange={(e) => setTransferred(e.target.value)} className={inputCls} />
          </label>
          <label className="block space-y-1">
            <span className="label">Skutečný náklad (Kč)</span>
            <input type="number" step="0.01" min="0.01" required value={cost} onChange={(e) => setCost(e.target.value)} className={inputCls} />
          </label>
        </div>
        <label className="block space-y-1">
          <span className="label">Datum převodu předsedovi</span>
          <input type="date" required value={date} onChange={(e) => setDate(e.target.value)} className={inputCls} />
        </label>

        {Number(cost) > 0 && diff < 0 && <p className="text-bad">Náklad nemůže být vyšší než převedená částka.</p>}
        {valid && rest > 0 && (
          <div className="space-y-3 border-t border-line pt-3">
            <p>Předseda vrací na účet SVJ <strong className="tabular-nums">{fmtNum(rest)} Kč</strong>.</p>
            <label className="flex items-start gap-2 cursor-pointer">
              <input type="checkbox" className="mt-0.5" checked={returned} onChange={(e) => setReturned(e.target.checked)} />
              <span>Peníze už na účet přišly a nechci čekat na import výpisu</span>
            </label>
            {returned && (
              <label className="block space-y-1">
                <span className="label">Datum připsání na účet SVJ</span>
                <input type="date" required value={returnDate} min={date} onChange={(e) => setReturnDate(e.target.value)} className={inputCls} />
              </label>
            )}
          </div>
        )}
        <p className="text-xs text-fg-3">
          Do nákladů a fondu oprav vstoupí jen skutečný náklad. Rozdíl ani jeho vrácení se nepočítá jako příspěvek vlastníka.
        </p>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="btn">Zrušit</button>
          <button type="submit" disabled={!valid || saving} className="btn btn-primary">Uložit opravu</button>
        </div>
      </form>
    </Modal>
  );
}

export function ViaChairmanModal({ expenses, onClose, onSubmit }) {
  const [ids, setIds] = useState(() => new Set(expenses.filter((e) => e.names_chairman).map((e) => e.id)));
  const [saving, setSaving] = useState(false);
  const chosen = expenses.filter((e) => ids.has(e.id));
  const sum = chosen.reduce((s, e) => s + Number(e.amount || 0), 0);
  const all = chosen.length === expenses.length;

  const toggle = (id) => setIds((prev) => {
    const next = new Set(prev);
    if (!next.delete(id)) next.add(id);
    return next;
  });

  const submit = async () => {
    setSaving(true);
    await onSubmit([...ids]);
    setSaving(false);
  };

  return (
    <Modal
      title="Výdaje zaplacené přes předsedu"
      subtitle="Předvybrané jsou převody se jménem předsedy. Zaškrtněte i ostatní, které předseda zaplatil ze svého."
      onClose={onClose}
      maxWidth="max-w-2xl"
    >
      <div className="space-y-4 text-ui">
        <div className="border border-line rounded-md max-h-[50vh] overflow-y-auto">
          <table className="table">
            <thead className="sticky top-0 bg-surface">
              <tr>
                <th className="w-10 text-center">
                  <input
                    type="checkbox"
                    checked={all}
                    onChange={() => setIds(new Set(all ? [] : expenses.map((e) => e.id)))}
                    aria-label="Vybrat všechny výdaje"
                  />
                </th>
                <th>Datum</th>
                <th>Popis</th>
                <th className="text-right">Částka</th>
              </tr>
            </thead>
            <tbody>
              {expenses.map((e) => (
                <tr key={e.id} onClick={() => toggle(e.id)} className="cursor-pointer">
                  <td className="text-center">
                    <input
                      type="checkbox"
                      checked={ids.has(e.id)}
                      onChange={() => toggle(e.id)}
                      onClick={(ev) => ev.stopPropagation()}
                      aria-label={`${e.description}, ${fmtNum(e.amount)} Kč`}
                    />
                  </td>
                  <td className="whitespace-nowrap">{fmtDate(e.date)}</td>
                  <td>{e.description}</td>
                  <td className="text-right whitespace-nowrap tabular-nums">{fmtNum(e.amount)} Kč</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-fg-3">
          Změní se jen to, kdo výdaj zaplatil. Zůstatek účtu, výše nákladů, fond oprav ani vyúčtování se nezmění.
        </p>
        <div className="flex items-center justify-between gap-3">
          <span className="text-fg-2 tabular-nums">Vybráno {chosen.length}, celkem {fmtNum(sum)} Kč</span>
          <span className="flex gap-2">
            <button type="button" onClick={onClose} className="btn">Zrušit</button>
            <button type="button" onClick={submit} disabled={!chosen.length || saving} className="btn btn-primary">Označit jako proplacené předsedovi</button>
          </span>
        </div>
      </div>
    </Modal>
  );
}
