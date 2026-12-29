import React from 'react';

/** Pole formuláře: ruční interní doklad (volba účtů MD / D). */
export default function ManualCaseFields({
  editCaseModal,
  setEditCaseModal,
  chart_of_accounts,
}) {
  return (
    <>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="block font-semibold text-fg-2 mb-1">Datum</label>
          <input
            type="date"
            required
            value={editCaseModal.form.date}
            onChange={(e) => setEditCaseModal({
              ...editCaseModal,
              form: { ...editCaseModal.form, date: e.target.value }
            })}
            className="w-full px-3 py-2 border border-line-strong rounded-md"
          />
        </div>
        <div>
          <label className="block font-semibold text-fg-2 mb-1">Číslo dokladu</label>
          <input
            type="text"
            value={editCaseModal.form.doc_number}
            onChange={(e) => setEditCaseModal({
              ...editCaseModal,
              form: { ...editCaseModal.form, doc_number: e.target.value }
            })}
            className="w-full px-3 py-2 border border-line-strong rounded-md"
          />
        </div>
      </div>

      <div>
        <label className="block font-semibold text-fg-2 mb-1">Popis účetního případu</label>
        <input
          type="text"
          required
          value={editCaseModal.form.description}
          onChange={(e) => setEditCaseModal({
            ...editCaseModal,
            form: { ...editCaseModal.form, description: e.target.value }
          })}
          className="w-full px-3 py-2 border border-line-strong rounded-md"
        />
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="block font-semibold text-fg-2 mb-1">Účet Má dáti (MD)</label>
          <select
            value={editCaseModal.form.debit_account}
            onChange={(e) => setEditCaseModal({
              ...editCaseModal,
              form: { ...editCaseModal.form, debit_account: e.target.value }
            })}
            className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface font-semibold"
          >
            {chart_of_accounts.map((a) => (
              <option key={a.code} value={a.code}>{a.code} – {a.name}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="block font-semibold text-fg-2 mb-1">Účet Dal (D)</label>
          <select
            value={editCaseModal.form.credit_account}
            onChange={(e) => setEditCaseModal({
              ...editCaseModal,
              form: { ...editCaseModal.form, credit_account: e.target.value }
            })}
            className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface font-semibold"
          >
            {chart_of_accounts.map((a) => (
              <option key={a.code} value={a.code}>{a.code} – {a.name}</option>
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
          <label className="block font-semibold text-fg-2 mb-1">Poznámka</label>
          <input
            type="text"
            value={editCaseModal.form.note}
            onChange={(e) => setEditCaseModal({
              ...editCaseModal,
              form: { ...editCaseModal.form, note: e.target.value }
            })}
            className="w-full px-3 py-2 border border-line-strong rounded-md"
          />
        </div>
      </div>
    </>
  );
}
