import React, { useState } from 'react';
import { Plus, Pencil, Trash2, X } from 'lucide-react';
import Modal from './Modal';
import { getBankRules, createBankRule, updateBankRule, deleteBankRule, getApartments } from '../api';
import { useApi, invalidate } from '../lib/useApi';
import { toast } from '../ui/toast';
import { confirm } from '../ui/ConfirmDialog';

/**
 * Pravidla párování bankovních plateb (/api/bank/rules).
 * Pravidla se při importu výpisu vyhodnocují podle pořadí (nižší číslo dříve)
 * a mají přednost před automatickým párováním podle účtu, VS a dodavatelů.
 */

const ACTIONS = [
  { id: 'owner_payment', label: 'Platba vlastníka (byty)' },
  { id: 'expense', label: 'Náklad / provozní příjem' },
  { id: 'initial_deposit', label: 'Počáteční vklad' },
  { id: 'chairman_loan', label: 'Vklad předsedy (k vrácení)' },
  { id: 'chairman_reimbursement', label: 'Proplacení výdaje předsedovi (odchozí)' },
  { id: 'chairman_return', label: 'Vratka přeplatku od předsedy (příchozí)' },
  { id: 'ignore', label: 'Ignorovat (nezaúčtovat)' },
];

const hasCategory = (action) => action === 'expense' || action === 'chairman_reimbursement';

const DIRECTIONS = [
  { id: '', label: 'Příchozí i odchozí' },
  { id: 'credit', label: 'Jen příchozí' },
  { id: 'debit', label: 'Jen odchozí' },
];

const CATEGORIES = [
  { id: 'electricity', label: 'Elektřina společné prostory' },
  { id: 'water', label: 'Vodné a stočné' },
  { id: 'bank_fee', label: 'Bankovní poplatky' },
  { id: 'insurance', label: 'Pojištění bytového domu' },
  { id: 'inspection', label: 'Revize a zákonné kontroly' },
  { id: 'services', label: 'Ostatní služby (posudky, úklid, správa)' },
  { id: 'material', label: 'Spotřeba materiálu a drobného vybavení' },
  { id: 'repair_maintenance', label: 'Opravy a udržování společných částí' },
  { id: 'repairs', label: 'Opravy (fond oprav)' },
  { id: 'other', label: 'Ostatní provozní náklady' },
];

const ALLOCATION_KEYS = [
  { id: '', label: 'Výchozí podle kategorie' },
  { id: 'area_sqm', label: 'Podle podlahové plochy' },
  { id: 'share', label: 'Podle spoluvlastnického podílu' },
  { id: 'persons', label: 'Podle počtu osob' },
  { id: 'equal', label: 'Rovným dílem' },
  { id: 'repair_fund', label: 'Z fondu oprav (nerozúčtovává se)' },
];

const EMPTY_RULE = {
  name: '',
  active: true,
  priority: 100,
  match_direction: 'credit',
  match_account: '',
  match_text: '',
  match_amount: '',
  match_vs: '',
  action: 'owner_payment',
  split_json: [],
  expense_category: 'other',
  expense_allocation_key: '',
  note: '',
};

/** Seznam bytů – /api/apartments vrací { apartments: [...] } (starší verze přímo pole). */
// eslint-disable-next-line react/only-export-components
export async function fetchApartmentList() {
  const data = await getApartments();
  return Array.isArray(data) ? data : data?.apartments || [];
}

const labelOf = (list, id) => list.find((x) => x.id === id)?.label || id;

const fieldCls = 'w-full px-2.5 py-1.5 border rounded-md text-ui';

function aptLabel(apartments, id) {
  const a = apartments.find((x) => x.id === Number(id));
  return a ? `Byt ${a.unit_number}` : `byt #${id}`;
}

function splitSummary(rule, apartments) {
  const parts = rule.split_json || [];
  if (!parts.length) return '';
  const byPresc = parts.every((p) => !p.amount && !p.share);
  const txt = parts
    .map((p) => {
      const base = aptLabel(apartments, p.apartment_id);
      if (p.amount) return `${base} ${Number(p.amount).toLocaleString('cs-CZ')} Kč`;
      if (p.share) return `${base} (váha ${p.share})`;
      return base;
    })
    .join(', ');
  return parts.length > 1 && byPresc ? `${txt} – podle předpisu` : txt;
}

function conditionsSummary(rule) {
  const out = [];
  if (rule.match_direction === 'credit') out.push('příchozí');
  if (rule.match_direction === 'debit') out.push('odchozí');
  if (rule.match_account) out.push(`účet ${rule.match_account}`);
  if (rule.match_text) out.push(`text „${rule.match_text.split('|').join('“ nebo „')}“`);
  if (rule.match_amount !== null && rule.match_amount !== undefined && rule.match_amount !== '') {
    out.push(`částka ${Number(rule.match_amount).toLocaleString('cs-CZ')} Kč`);
  }
  if (rule.match_vs) out.push(`VS ${rule.match_vs}`);
  return out.join(' · ');
}

/** Převede pravidlo z API na stav formuláře (split části s režimem presc / share / amount). */
function toFormState(rule) {
  const r = { ...EMPTY_RULE, ...rule };
  r.match_amount = rule?.match_amount ?? '';
  r.match_direction = rule?.match_direction ?? '';
  r.expense_category = rule?.expense_category || 'other';
  r.split_json = (rule?.split_json || []).map((p) => ({
    apartment_id: p.apartment_id,
    mode: p.amount ? 'amount' : p.share ? 'share' : 'presc',
    value: p.amount || p.share || '',
  }));
  return r;
}

function toPayload(form) {
  const payload = {
    name: form.name,
    active: !!form.active,
    priority: Number(form.priority) || 0,
    match_direction: form.match_direction || '',
    match_account: form.match_account || '',
    match_text: form.match_text || '',
    match_amount: form.match_amount === '' || form.match_amount === null ? null : Number(form.match_amount),
    match_vs: form.match_vs || '',
    action: form.action,
    note: form.note || '',
  };
  if (form.action === 'owner_payment') {
    payload.split_json = form.split_json
      .filter((p) => p.apartment_id)
      .map((p) => {
        const part = { apartment_id: Number(p.apartment_id) };
        if (p.mode === 'amount' && Number(p.value) > 0) part.amount = Number(p.value);
        if (p.mode === 'share' && Number(p.value) > 0) part.share = Number(p.value);
        return part;
      });
  }
  if (hasCategory(form.action)) {
    payload.expense_category = form.expense_category || 'other';
    payload.expense_allocation_key = form.expense_allocation_key || '';
  }
  return payload;
}

/**
 * Formulář pravidla v modálním okně. `initial` = pravidlo z API nebo návrh z transakce
 * (bez id → vytvoří nové pravidlo, s id → upraví existující).
 */
export function BankRuleFormModal({ initial, apartments = [], onClose, onSaved }) {
  const [form, setForm] = useState(() => toFormState(initial || EMPTY_RULE));
  const [saving, setSaving] = useState(false);
  const isEdit = !!initial?.id;

  const set = (field, value) => setForm((f) => ({ ...f, [field]: value }));

  const setPart = (idx, patch) =>
    setForm((f) => ({ ...f, split_json: f.split_json.map((p, i) => (i === idx ? { ...p, ...patch } : p)) }));

  const addPart = () => {
    const used = new Set(form.split_json.map((p) => Number(p.apartment_id)));
    const next = apartments.find((a) => !used.has(a.id));
    setForm((f) => ({ ...f, split_json: [...f.split_json, { apartment_id: next?.id || '', mode: 'presc', value: '' }] }));
  };

  const removePart = (idx) => setForm((f) => ({ ...f, split_json: f.split_json.filter((_, i) => i !== idx) }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    try {
      setSaving(true);
      const payload = toPayload(form);
      const saved = isEdit ? await updateBankRule(initial.id, payload) : await createBankRule(payload);
      invalidate('bank/rules');
      toast.success(isEdit ? 'Pravidlo bylo uloženo.' : 'Pravidlo bylo vytvořeno.');
      onSaved?.(saved);
    } catch (err) {
      toast.error(err);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      title={isEdit ? 'Upravit pravidlo párování' : 'Nové pravidlo párování'}
      subtitle="Musí platit všechny vyplněné podmínky. Pravidla s nižším pořadím se vyhodnotí dříve."
      onClose={onClose}
      maxWidth="max-w-2xl"
    >
      <form onSubmit={handleSubmit} className="space-y-4 text-ui">
        <div className="grid grid-cols-1 sm:grid-cols-[1fr_6rem_auto] gap-3 items-end">
          <label className="space-y-1 block">
            <span className="label">Název</span>
            <input required value={form.name} onChange={(e) => set('name', e.target.value)} className={fieldCls} />
          </label>
          <label className="space-y-1 block">
            <span className="label">Pořadí</span>
            <input type="number" value={form.priority} onChange={(e) => set('priority', e.target.value)} className={fieldCls} />
          </label>
          <label className="flex items-center gap-2 pb-1.5">
            <input type="checkbox" checked={!!form.active} onChange={(e) => set('active', e.target.checked)} />
            <span>Aktivní</span>
          </label>
        </div>

        <fieldset className="border border-line rounded-md p-3 space-y-3">
          <legend className="px-1 text-xs font-semibold text-fg-2">Podmínky</legend>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label className="space-y-1 block">
              <span className="label">Směr platby</span>
              <select value={form.match_direction} onChange={(e) => set('match_direction', e.target.value)} className={fieldCls}>
                {DIRECTIONS.map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}
              </select>
            </label>
            <label className="space-y-1 block">
              <span className="label">Účet protistrany</span>
              <input value={form.match_account} onChange={(e) => set('match_account', e.target.value)} placeholder="např. 123456789/0100" className={`${fieldCls} font-mono`} />
            </label>
            <label className="space-y-1 block sm:col-span-2">
              <span className="label">Text ve zprávě nebo jménu (bez ohledu na diakritiku, více variant oddělte znakem |)</span>
              <input value={form.match_text} onChange={(e) => set('match_text', e.target.value)} placeholder="např. 1. vklad|zalozeni uctu" className={fieldCls} />
            </label>
            <label className="space-y-1 block">
              <span className="label">Přesná částka (Kč)</span>
              <input type="number" step="0.01" value={form.match_amount} onChange={(e) => set('match_amount', e.target.value)} className={fieldCls} />
            </label>
            <label className="space-y-1 block">
              <span className="label">Variabilní symbol</span>
              <input value={form.match_vs} onChange={(e) => set('match_vs', e.target.value)} className={`${fieldCls} font-mono`} />
            </label>
          </div>
        </fieldset>

        <fieldset className="border border-line rounded-md p-3 space-y-3">
          <legend className="px-1 text-xs font-semibold text-fg-2">Akce</legend>
          <select value={form.action} onChange={(e) => set('action', e.target.value)} className={fieldCls}>
            {ACTIONS.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
          </select>

          {form.action === 'owner_payment' && (
            <div className="space-y-2">
              <p className="text-xs text-fg-3">
                Rozdělení na byty. Bez zadané částky či váhy se platba dělí podle měsíčního předpisu bytů, takže pravidlo funguje i po změně výše záloh.
              </p>
              {form.split_json.length === 0 && <p className="text-xs text-warn">Přidejte alespoň jeden byt.</p>}
              {form.split_json.map((p, idx) => (
                <div key={idx} className="flex flex-wrap items-center gap-2">
                  <select value={String(p.apartment_id || '')} onChange={(e) => setPart(idx, { apartment_id: e.target.value })} className="px-2 py-1 border rounded-md text-ui flex-1 min-w-[10rem]">
                    <option value="">Vyberte byt</option>
                    {apartments.map((a) => (
                      <option key={a.id} value={String(a.id)}>Byt {a.unit_number} – {a.owner_name}</option>
                    ))}
                  </select>
                  <select value={p.mode} onChange={(e) => setPart(idx, { mode: e.target.value })} className="px-2 py-1 border rounded-md text-ui">
                    <option value="presc">Podle předpisu</option>
                    <option value="share">Váha (poměr)</option>
                    <option value="amount">Pevná částka</option>
                  </select>
                  {p.mode !== 'presc' && (
                    <input type="number" step="0.01" min="0" value={p.value} onChange={(e) => setPart(idx, { value: e.target.value })} className="w-24 px-2 py-1 border rounded-md text-ui text-right" aria-label={p.mode === 'amount' ? 'Částka v Kč' : 'Váha'} />
                  )}
                  <button type="button" onClick={() => removePart(idx)} className="btn btn-ghost btn-icon" aria-label="Odebrat byt">
                    <X />
                  </button>
                </div>
              ))}
              <button type="button" onClick={addPart} className="btn btn-sm" disabled={form.split_json.length >= apartments.length}>
                <Plus /> Přidat byt
              </button>
            </div>
          )}

          {hasCategory(form.action) && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="space-y-1 block">
                <span className="label">Kategorie</span>
                <select value={form.expense_category} onChange={(e) => set('expense_category', e.target.value)} className={fieldCls}>
                  {CATEGORIES.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
                </select>
              </label>
              <label className="space-y-1 block">
                <span className="label">Rozúčtovací klíč</span>
                <select value={form.expense_allocation_key} onChange={(e) => set('expense_allocation_key', e.target.value)} className={fieldCls}>
                  {ALLOCATION_KEYS.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
                </select>
              </label>
            </div>
          )}
        </fieldset>

        <label className="space-y-1 block">
          <span className="label">Poznámka</span>
          <textarea rows="2" value={form.note} onChange={(e) => set('note', e.target.value)} className={fieldCls} />
        </label>

        <div className="flex justify-end gap-2 pt-1">
          <button type="button" onClick={onClose} className="btn">Zrušit</button>
          <button type="submit" disabled={saving} className="btn btn-primary">
            {saving ? 'Ukládám…' : isEdit ? 'Uložit pravidlo' : 'Vytvořit pravidlo'}
          </button>
        </div>
      </form>
    </Modal>
  );
}

export default function BankRulesView() {
  const [editing, setEditing] = useState(null); // null | {} (nové) | pravidlo
  const { data: rules, loading } = useApi('bank/rules', getBankRules, [], {
    onError: (err) => toast.error(`Pravidla párování se nepodařilo načíst: ${err.message}`),
  });
  const { data: apartments } = useApi('bank/apartments', fetchApartmentList);
  const apts = apartments || [];
  const list = rules || [];

  const handleToggle = async (rule) => {
    try {
      await updateBankRule(rule.id, { ...rule, active: !rule.active });
      invalidate('bank/rules');
    } catch (err) {
      toast.error(err);
    }
  };

  const handleDelete = async (rule) => {
    const ok = await confirm({
      title: 'Smazat pravidlo?',
      message: `Pravidlo „${rule.name}“ bude trvale odstraněno. Již zaúčtované platby se nezmění.`,
      confirmLabel: 'Smazat',
      danger: true,
    });
    if (!ok) return;
    try {
      await deleteBankRule(rule.id);
      invalidate('bank/rules');
      toast.success('Pravidlo bylo smazáno.');
    } catch (err) {
      toast.error(err);
    }
  };

  return (
    <section className="panel p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3 pb-3 border-b border-line">
        <div className="flex items-start gap-3">
          <div>
            <h2 className="text-base font-semibold text-fg">Pravidla párování bankovních plateb</h2>
            <p className="text-xs text-fg-3 max-w-2xl">
              Při importu výpisu se nejdříve použijí tato pravidla (podle pořadí), potom automatické párování podle účtu a VS
              vlastníka, dodavatelů a bankovních poplatků. Pravidlo lze vytvořit i přímo z transakce v importu.
            </p>
          </div>
        </div>
        <button type="button" onClick={() => setEditing({})} className="btn btn-primary">
          <Plus /> Nové pravidlo
        </button>
      </div>

      {loading && !rules ? (
        <p className="text-xs text-fg-3">Načítám pravidla…</p>
      ) : list.length === 0 ? (
        <p className="text-xs text-fg-3">Zatím nejsou definována žádná pravidla.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="table">
            <thead>
              <tr>
                <th className="w-16">Pořadí</th>
                <th className="w-16">Aktivní</th>
                <th>Název</th>
                <th>Podmínky</th>
                <th>Akce</th>
                <th className="w-20 text-right"><span className="sr-only">Úpravy</span></th>
              </tr>
            </thead>
            <tbody>
              {list.map((r) => (
                <tr key={r.id} className={r.active ? '' : 'text-fg-3'}>
                  <td className="tabular-nums">{r.priority}</td>
                  <td>
                    <input type="checkbox" checked={!!r.active} onChange={() => handleToggle(r)} aria-label={`Aktivní: ${r.name}`} />
                  </td>
                  <td>
                    <div className="font-medium">{r.name}</div>
                    {r.note && <div className="text-xs text-fg-3">{r.note}</div>}
                  </td>
                  <td className="text-xs">{conditionsSummary(r)}</td>
                  <td className="text-xs">
                    <div>{labelOf(ACTIONS, r.action)}</div>
                    {r.action === 'owner_payment' && <div className="text-fg-3">{splitSummary(r, apts)}</div>}
                    {r.action === 'expense' && (
                      <div className="text-fg-3">
                        {labelOf(CATEGORIES, r.expense_category)}
                        {r.expense_allocation_key ? ` · ${labelOf(ALLOCATION_KEYS, r.expense_allocation_key)}` : ''}
                      </div>
                    )}
                  </td>
                  <td className="text-right whitespace-nowrap">
                    <button type="button" onClick={() => setEditing(r)} className="btn btn-ghost btn-icon" aria-label={`Upravit ${r.name}`}>
                      <Pencil />
                    </button>
                    <button type="button" onClick={() => handleDelete(r)} className="btn btn-danger btn-icon" aria-label={`Smazat ${r.name}`}>
                      <Trash2 />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {editing && (
        <BankRuleFormModal
          initial={editing}
          apartments={apts}
          onClose={() => setEditing(null)}
          onSaved={() => setEditing(null)}
        />
      )}
    </section>
  );
}
