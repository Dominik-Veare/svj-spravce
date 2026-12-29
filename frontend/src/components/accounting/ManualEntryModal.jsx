import Overlay from '../../design/Overlay';
import React from 'react';

/** Modal pro přidání ručního interního dokladu. */
export default function ManualEntryModal({
  year,
  setShowManualModal,
  manualForm,
  setManualForm,
  savingManual,
  handleCreateManual,
  chart_of_accounts,
}) {
  return (
    <Overlay onClose={() => setShowManualModal(false)} label="Ruční interní doklad" className="no-print flex items-center justify-center p-4">
      <div className="bg-surface rounded-md max-w-lg w-full p-6 space-y-4 border border-line">
        <div className="flex justify-between items-center border-b border-line pb-3">
          <h3 className="font-semibold text-base text-fg">Nový ruční interní doklad (ID)</h3>
          <button
            onClick={() => setShowManualModal(false)}
            className="icon-btn" aria-label="Zavřít"
          >
            ✕
          </button>
        </div>

        <form onSubmit={handleCreateManual} className="space-y-3 text-xs">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-semibold text-fg-2 mb-1">Datum účetního případu</label>
              <input
                type="date"
                required
                value={manualForm.date}
                onChange={(e) => setManualForm({ ...manualForm, date: e.target.value })}
                className="w-full px-3 py-2 border border-line-strong rounded-md"
              />
            </div>
            <div>
              <label className="block font-semibold text-fg-2 mb-1">Číslo dokladu (volitelné)</label>
              <input
                type="text"
                placeholder={`ID-M${year}-001`}
                value={manualForm.doc_number}
                onChange={(e) => setManualForm({ ...manualForm, doc_number: e.target.value })}
                className="w-full px-3 py-2 border border-line-strong rounded-md"
              />
            </div>
          </div>

          <div>
            <label className="block font-semibold text-fg-2 mb-1">Popis účetního případu</label>
            <input
              type="text"
              required
              placeholder="Např. Připsaný kreditní úrok banky / Interní přeúčtování"
              value={manualForm.description}
              onChange={(e) => setManualForm({ ...manualForm, description: e.target.value })}
              className="w-full px-3 py-2 border border-line-strong rounded-md"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-semibold text-fg-2 mb-1">Účet Má dáti (MD)</label>
              <select
                value={manualForm.debit_account}
                onChange={(e) => setManualForm({ ...manualForm, debit_account: e.target.value })}
                className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface"
              >
                {chart_of_accounts.map((a) => (
                  <option key={a.code} value={a.code}>
                    {a.code} – {a.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-semibold text-fg-2 mb-1">Účet Dal (D)</label>
              <select
                value={manualForm.credit_account}
                onChange={(e) => setManualForm({ ...manualForm, credit_account: e.target.value })}
                className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface"
              >
                {chart_of_accounts.map((a) => (
                  <option key={a.code} value={a.code}>
                    {a.code} – {a.name}
                  </option>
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
                min="0.01"
                required
                placeholder="0.00"
                value={manualForm.amount}
                onChange={(e) => setManualForm({ ...manualForm, amount: e.target.value })}
                className="w-full px-3 py-2 border border-line-strong rounded-md"
              />
            </div>
            <div>
              <label className="block font-semibold text-fg-2 mb-1">Poznámka</label>
              <input
                type="text"
                value={manualForm.note}
                onChange={(e) => setManualForm({ ...manualForm, note: e.target.value })}
                className="w-full px-3 py-2 border border-line-strong rounded-md"
              />
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-3 border-t border-line">
            <button
              type="button"
              onClick={() => setShowManualModal(false)}
              className="btn"
            >
              Zrušit
            </button>
            <button
              type="submit"
              disabled={savingManual}
              className="btn btn-primary"
            >
              {savingManual ? 'Ukládám...' : 'Uložit interní doklad'}
            </button>
          </div>
        </form>
      </div>
    </Overlay>
  );
}
