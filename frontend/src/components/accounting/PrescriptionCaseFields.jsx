import React from 'react';
import { Ban } from 'lucide-react';
import { MONTH_NAMES_CS } from './constants';

/** Pole formuláře: měsíční předpis záloh (MD 311 / D 955). */
export default function PrescriptionCaseFields({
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
            onChange={(e) => {
              const aptId = Number(e.target.value);
              const aptObj = apartments.find((a) => a.id === aptId);
              setEditCaseModal({
                ...editCaseModal,
                form: {
                  ...editCaseModal.form,
                  apartment_id: aptId,
                  unit_number: aptObj ? aptObj.unit_number : aptId,
                  owner_name: aptObj ? aptObj.owner_name : ''
                }
              });
            }}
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
          <label className="block font-semibold text-fg-2 mb-1">
            Měsíční předpis (Kč / měs.)
          </label>
          <input
            type="number"
            step="100"
            required
            value={editCaseModal.form.monthly_amount}
            onChange={(e) => setEditCaseModal({
              ...editCaseModal,
              form: { ...editCaseModal.form, monthly_amount: e.target.value, amount: e.target.value }
            })}
            className="w-full px-3 py-2 border border-line-strong rounded-md font-semibold text-sm"
          />
        </div>
      </div>

      {editCaseModal.originType === 'prescription' && (
        <div className="pt-2">
          <button
            type="button"
            onClick={handleIgnorePrescriptionMonth}
            className="btn btn-danger w-full justify-center"
          >
            <Ban className="w-4 h-4" />
            Ignorovat měsíc {MONTH_NAMES_CS[editCaseModal.form.month]} {editCaseModal.form.year} u Bytu č. {editCaseModal.form.unit_number} (neřešit předpis ani platbu)
          </button>
        </div>
      )}
    </>
  );
}
