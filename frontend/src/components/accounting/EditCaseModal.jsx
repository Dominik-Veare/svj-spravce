import Overlay from '../../design/Overlay';
import React from 'react';
import { Trash2 } from 'lucide-react';
import { fmt, getLiveAccountingPreview } from './constants';
import PaymentCaseFields from './PaymentCaseFields';
import ExpenseCaseFields from './ExpenseCaseFields';
import PrescriptionCaseFields from './PrescriptionCaseFields';
import OpeningBalanceFields from './OpeningBalanceFields';
import ManualCaseFields from './ManualCaseFields';

/** Modal pro úpravu libovolného účetního případu (otevírá se klikem v deníku). */
export default function EditCaseModal({
  editCaseModal,
  setEditCaseModal,
  savingCase,
  handleSaveCase,
  handleDeleteCase,
  handleIgnorePrescriptionMonth,
  apartments,
  chart_of_accounts,
}) {
  const livePreview = getLiveAccountingPreview(editCaseModal);

  return (
    <Overlay onClose={() => setEditCaseModal(null)} label="Úprava dokladu" className="no-print flex items-center justify-center p-4">
      <div className="bg-surface rounded-md max-w-lg w-full p-6 space-y-4 border border-line max-h-[90vh] overflow-y-auto">
        <div className="flex justify-between items-start border-b border-line pb-3">
          <div>
            <div className="flex items-center gap-2">
              <span className="font-mono text-xs font-semibold px-2 py-0.5 rounded bg-accent-soft text-accent border border-accent/30">
                {editCaseModal.entry.doc_number}
              </span>
              <h3 className="font-semibold text-base text-fg">Upravit účetní případ & agendu</h3>
            </div>
            <p className="text-xs text-fg-3 mt-1">
              Původní zápis: <strong>MD {editCaseModal.entry.debit_account} / D {editCaseModal.entry.credit_account}</strong> • Původní částka: <strong>{fmt(editCaseModal.entry.amount)} Kč</strong>
            </p>
          </div>
          <button
            onClick={() => setEditCaseModal(null)}
            className="icon-btn" aria-label="Zavřít"
          >
            ✕
          </button>
        </div>

        <form onSubmit={handleSaveCase} className="space-y-3 text-xs">
          {/* VÝBĚR TYPU ÚČETNÍHO PŘÍPADU (AGENDY) */}
          {editCaseModal.type !== 'info' && (
            <div className="bg-surface-2 p-3 rounded-md border border-line space-y-2">
              <div>
                <label className="block font-semibold text-fg mb-1">
                  Typ účetního případu (účetní agenda)
                </label>
                <select
                  value={
                    editCaseModal.type === 'expense' && editCaseModal.form.is_income
                      ? 'expense_refund'
                      : editCaseModal.type
                  }
                  onChange={(e) => {
                    const val = e.target.value;
                    if (val === 'expense_refund') {
                      setEditCaseModal({
                        ...editCaseModal,
                        type: 'expense',
                        form: { ...editCaseModal.form, is_income: true }
                      });
                    } else if (val === 'expense') {
                      setEditCaseModal({
                        ...editCaseModal,
                        type: 'expense',
                        form: { ...editCaseModal.form, is_income: false }
                      });
                    } else {
                      setEditCaseModal({
                        ...editCaseModal,
                        type: val
                      });
                    }
                  }}
                  className="w-full px-3 py-2 border border-accent rounded-md bg-surface font-semibold text-fg focus:ring-2 focus:ring-accent/40"
                >
                  <option value="expense">Náklad / Faktura (výdaj – MD 315, 501, 511, 518, 549 / D 221, 325)</option>
                  <option value="expense_refund">Vratka nákladu / Příjem do nákladů (MD 221, 325 / D 315, 501, 511, 518, 549)</option>
                  <option value="payment">Platba vlastníka – úhrada zálohy bytu (MD 221 / D 311)</option>
                  <option value="opening">Počáteční stav účtu a fondu oprav – 1. vklad (MD 221 / D 961 a 955)</option>
                  <option value="prescription">Měsíční předpis záloh bytu (MD 311 / D 955)</option>
                  <option value="manual">Ruční interní doklad – vlastní volba účtů MD / D</option>
                </select>
              </div>

              {/* ŽIVÝ NÁHLED NOVÉHO ZAÚČTOVÁNÍ MD / D */}
              <div className="bg-accent-soft/90 border border-accent/30 rounded-md p-2.5 text-2xs space-y-0.5">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-accent">Nové zaúčtování (MD / D):</span>
                  <span className="font-mono font-semibold text-xs text-accent bg-surface px-2 py-0.5 rounded border border-accent/30">
                    MD {livePreview.md} / D {livePreview.d}
                  </span>
                </div>
                <div className="font-medium text-accent">{livePreview.label}</div>
                {livePreview.extra && (
                  <div className="text-accent/90 italic">{livePreview.extra}</div>
                )}
              </div>
            </div>
          )}

          {/* 1. PLATBA VLASTNÍKA */}
          {editCaseModal.type === 'payment' && (
            <PaymentCaseFields editCaseModal={editCaseModal} setEditCaseModal={setEditCaseModal} handleIgnorePrescriptionMonth={handleIgnorePrescriptionMonth} apartments={apartments} />
          )}

          {/* 2. NÁKLAD / VÝDAJ / VRATKA / ČERPÁNÍ 955 */}
          {editCaseModal.type === 'expense' && (
            <ExpenseCaseFields editCaseModal={editCaseModal} setEditCaseModal={setEditCaseModal} />
          )}

          {/* 3. PŘEDPIS ZÁLOH */}
          {editCaseModal.type === 'prescription' && (
            <PrescriptionCaseFields editCaseModal={editCaseModal} setEditCaseModal={setEditCaseModal} handleIgnorePrescriptionMonth={handleIgnorePrescriptionMonth} apartments={apartments} />
          )}

          {/* 4. POČÁTEČNÍ STAV */}
          {editCaseModal.type === 'opening' && (
            <OpeningBalanceFields editCaseModal={editCaseModal} setEditCaseModal={setEditCaseModal} />
          )}

          {/* 5. RUČNÍ INTERNÍ DOKLAD */}
          {editCaseModal.type === 'manual' && (
            <ManualCaseFields editCaseModal={editCaseModal} setEditCaseModal={setEditCaseModal} chart_of_accounts={chart_of_accounts} />
          )}

          {editCaseModal.type === 'info' && (
            <div className="p-3 bg-surface-2 border border-line rounded-md text-fg-2">
              {editCaseModal.entry.source_type === 'opening'
                ? 'Počáteční zůstatek se přebírá automaticky z konečného stavu účtu v minulém roce. Upravit ho lze opravou zápisů v minulém roce.'
                : 'Roční vypořádání záloh k 31. 12. se počítá automaticky z výdajů, předpisů a plateb. Změníte ho opravou konkrétního výdaje, předpisu nebo platby.'}
            </div>
          )}

          <div className="flex justify-between items-center pt-3 border-t border-line">
            <div>
              {(editCaseModal.originType === 'payment' || editCaseModal.originType === 'expense' || editCaseModal.originType === 'manual') && (
                <button
                  type="button"
                  disabled={savingCase}
                  onClick={handleDeleteCase}
                  className="btn btn-danger"
                >
                  <Trash2 className="w-4 h-4" /> Smazat záznam
                </button>
              )}
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setEditCaseModal(null)}
                className="btn"
              >
                Zavřít
              </button>
              {editCaseModal.type !== 'info' && (
                <button
                  type="submit"
                  disabled={savingCase}
                  className="btn btn-primary"
                >
                  {savingCase ? 'Ukládám...' : 'Uložit změny & přepočítat MD/D'}
                </button>
              )}
            </div>
          </div>
        </form>
      </div>
    </Overlay>
  );
}
