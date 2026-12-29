import React from 'react';
import { EXPENSE_CATEGORIES } from './constants';

/** Pole formuláře: náklad / výdaj / vratka / čerpání 955. */
export default function ExpenseCaseFields({
  editCaseModal,
  setEditCaseModal,
}) {
  return (
    <>
      <div>
        <label className="block font-semibold text-fg-2 mb-1">
          Druh nákladu & syntetický účet (určuje účet MD / D)
        </label>
        <select
          value={editCaseModal.form.category}
          onChange={(e) => setEditCaseModal({
            ...editCaseModal,
            form: {
              ...editCaseModal.form,
              category: e.target.value,
              allocation_key: EXPENSE_CATEGORIES.find((c) => c.code === e.target.value)?.defaultKey || '',
            }
          })}
          className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface font-semibold text-fg"
        >
          {EXPENSE_CATEGORIES.map((c) => (
            <option key={c.code} value={c.code}>{c.name}</option>
          ))}
        </select>
      </div>

      <div>
        <label htmlFor="case-allocation-key" className="block font-semibold text-fg-2 mb-1">Klíč rozúčtování</label>
        <select
          id="case-allocation-key"
          value={editCaseModal.form.allocation_key || ''}
          onChange={(e) => setEditCaseModal({
            ...editCaseModal,
            form: { ...editCaseModal.form, allocation_key: e.target.value }
          })}
          className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface"
        >
          <option value="">Výchozí podle druhu nákladu</option>
          <option value="repair_fund">Z fondu oprav (nerozúčtovává se)</option>
          <option value="area_sqm">Služba – dle plochy bytu</option>
          <option value="share">Služba – dle spoluvlastnického podílu</option>
          <option value="persons">Služba – dle počtu osob</option>
          <option value="equal">Služba – rovným dílem</option>
        </select>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="block font-semibold text-fg-2 mb-1">Směr pohybu</label>
          <select
            value={editCaseModal.form.is_income ? 'income' : 'expense'}
            onChange={(e) => setEditCaseModal({
              ...editCaseModal,
              form: { ...editCaseModal.form, is_income: e.target.value === 'income' }
            })}
            className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface font-semibold"
          >
            <option value="expense">Výdaj / Náklad (MD náklad / D účet)</option>
            <option value="income">Vratka / Příjem (MD účet / D náklad)</option>
          </select>
        </div>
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
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="block font-semibold text-fg-2 mb-1">Datum</label>
          <input
            type="date"
            required
            value={editCaseModal.form.date}
            onChange={(e) => setEditCaseModal({
              ...editCaseModal,
              form: { ...editCaseModal.form, date: e.target.value, payment_date: e.target.value }
            })}
            className="w-full px-3 py-2 border border-line-strong rounded-md"
          />
        </div>
        <div>
          <label className="block font-semibold text-fg-2 mb-1">Způsob úhrady (účet 221 vs. 325)</label>
          <select
            value={editCaseModal.form.payer}
            onChange={(e) => setEditCaseModal({
              ...editCaseModal,
              form: { ...editCaseModal.form, payer: e.target.value }
            })}
            className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface"
          >
            <option value="svj_bank">Z bankovního účtu SVJ (účet 221)</option>
            <option value="chairman">Hrazeno předsedou ze svého (účet 325)</option>
          </select>
        </div>
      </div>

      {editCaseModal.form.payer === 'chairman' && (
        <div className="bg-warn-soft/70 border border-warn/30 rounded-md p-3 space-y-2">
          <label className="flex items-center gap-2 font-semibold text-warn cursor-pointer">
            <input
              type="checkbox"
              checked={Boolean(editCaseModal.form.chairman_reimbursed)}
              onChange={(e) => setEditCaseModal({
                ...editCaseModal,
                form: { ...editCaseModal.form, chairman_reimbursed: e.target.checked ? 1 : 0 }
              })}
              className="rounded border-warn text-accent"
            />
            Již proplaceno předsedovi z bankovního účtu SVJ (vytvoří i zápis MD 325 / D 221)
          </label>
        </div>
      )}

      <div>
        <label className="block font-semibold text-fg-2 mb-1">Popis účetního případu</label>
        <input
          type="text"
          required
          value={editCaseModal.form.description}
          onChange={(e) => setEditCaseModal({
            ...editCaseModal,
            form: { ...editCaseModal.form, description: e.target.value, note: e.target.value }
          })}
          className="w-full px-3 py-2 border border-line-strong rounded-md"
        />
      </div>

      <div>
        <label className="block font-semibold text-fg-2 mb-1">Dodavatel / Protistrana</label>
        <input
          type="text"
          value={editCaseModal.form.supplier}
          onChange={(e) => setEditCaseModal({
            ...editCaseModal,
            form: { ...editCaseModal.form, supplier: e.target.value }
          })}
          className="w-full px-3 py-2 border border-line-strong rounded-md"
        />
      </div>
    </>
  );
}
