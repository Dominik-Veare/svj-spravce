import React from 'react';

/** Pole formuláře: počáteční stav účtu 221 a fondu oprav 955. */
export default function OpeningBalanceFields({
  editCaseModal,
  setEditCaseModal,
}) {
  return (
    <>
      <div className="bg-surface-2 border border-line rounded-md p-3 text-2xs text-fg-2">
        Úprava počátečního stavu bankovního účtu (221) a fondu oprav (955) při zahájení účtování SVJ (např. 1. vklad 10 760,60 Kč).
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="block font-semibold text-fg-2 mb-1">Počáteční stav banky 221 (Kč)</label>
          <input
            type="number"
            step="0.01"
            required
            value={editCaseModal.form.initial_bank_balance}
            onChange={(e) => {
              const val = e.target.value;
              setEditCaseModal({
                ...editCaseModal,
                form: {
                  ...editCaseModal.form,
                  initial_bank_balance: val,
                  initial_repair_fund: val,
                  amount: val
                }
              });
            }}
            className="w-full px-3 py-2 border border-line-strong rounded-md font-semibold text-sm"
          />
        </div>
        <div>
          <label className="block font-semibold text-fg-2 mb-1">Počáteční stav fondu 955 (Kč)</label>
          <input
            type="number"
            step="0.01"
            required
            value={editCaseModal.form.initial_repair_fund}
            onChange={(e) => setEditCaseModal({
              ...editCaseModal,
              form: { ...editCaseModal.form, initial_repair_fund: e.target.value }
            })}
            className="w-full px-3 py-2 border border-line-strong rounded-md font-semibold text-sm"
          />
        </div>
      </div>
      <div>
        <label className="block font-semibold text-fg-2 mb-1">Datum zahájení (počátečního stavu)</label>
        <input
          type="date"
          value={editCaseModal.form.operations_start_date}
          onChange={(e) => setEditCaseModal({
            ...editCaseModal,
            form: { ...editCaseModal.form, operations_start_date: e.target.value, date: e.target.value }
          })}
          className="w-full px-3 py-2 border border-line-strong rounded-md"
        />
      </div>
    </>
  );
}
