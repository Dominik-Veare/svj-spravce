import React from 'react';
import { Ban } from 'lucide-react';
import { MONTH_NAMES_CS } from './constants';

/** Pole formuláře: platba vlastníka (MD 221 / D 311). */
export default function PaymentCaseFields({
  editCaseModal,
  setEditCaseModal,
  handleIgnorePrescriptionMonth,
  apartments,
}) {
  return (
    <>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="block font-semibold text-fg-2 mb-1">Bytová jednotka</label>
          <select
            value={editCaseModal.form.apartment_id}
            onChange={(e) => setEditCaseModal({
              ...editCaseModal,
              form: { ...editCaseModal.form, apartment_id: Number(e.target.value) }
            })}
            className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface"
          >
            {apartments.map((a) => (
              <option key={a.id} value={a.id}>
                Byt č. {a.unit_number} – {a.owner_name}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block font-semibold text-fg-2 mb-1">Měsíc předpisu</label>
          <select
            value={editCaseModal.form.month}
            onChange={(e) => setEditCaseModal({
              ...editCaseModal,
              form: { ...editCaseModal.form, month: Number(e.target.value) }
            })}
            className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface"
          >
            {MONTH_NAMES_CS.slice(1).map((m, idx) => (
              <option key={idx + 1} value={idx + 1}>{m}</option>
            ))}
          </select>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="block font-semibold text-fg-2 mb-1">Částka (Kč)</label>
          <input
            type="number"
            step="0.01"
            required
            value={editCaseModal.form.amount}
            onChange={(e) => setEditCaseModal({
              ...editCaseModal,
              form: { ...editCaseModal.form, amount: e.target.value }
            })}
            className="w-full px-3 py-2 border border-line-strong rounded-md font-semibold text-sm"
          />
        </div>
        <div>
          <label className="block font-semibold text-fg-2 mb-1">Datum přijetí platby</label>
          <input
            type="date"
            required
            value={editCaseModal.form.payment_date}
            onChange={(e) => setEditCaseModal({
              ...editCaseModal,
              form: { ...editCaseModal.form, payment_date: e.target.value, date: e.target.value }
            })}
            className="w-full px-3 py-2 border border-line-strong rounded-md"
          />
        </div>
      </div>

      <div>
        <label className="block font-semibold text-fg-2 mb-1">Poznámka / Popis platby</label>
        <input
          type="text"
          value={editCaseModal.form.note}
          onChange={(e) => setEditCaseModal({
            ...editCaseModal,
            form: { ...editCaseModal.form, note: e.target.value, description: e.target.value }
          })}
          className="w-full px-3 py-2 border border-line-strong rounded-md"
        />
      </div>

      {editCaseModal.originType === 'payment' && (
        <div className="pt-2">
          <button
            type="button"
            onClick={handleIgnorePrescriptionMonth}
            className="btn w-full justify-center"
          >
            <Ban className="w-4 h-4" />
            Ignorovat tento měsíc u tohoto bytu (neřešit závazek ani platbu)
          </button>
        </div>
      )}
    </>
  );
}
