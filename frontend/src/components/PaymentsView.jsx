import React, { useState } from 'react';
import Overlay from '../design/Overlay';
import {
  CheckCircle2,
  Clock,
  Plus,
  Trash2,
  Edit3,
  Users,
  Ban,
  RotateCcw,
  QrCode
} from 'lucide-react';
import {
  getPayments,
  createPayment,
  updatePayment,
  deletePayment,
  quickPay,
  setIgnoreMonth,
  getPrescriptions,
  savePrescription,
  deletePrescription,
  getBankRules,
  getQrPrescription,
  getQrPayment
} from '../api';
import BankImportModal from './BankImportModal';
import { QrPaymentModal } from './QrPayment';
import { toast } from '../ui/toast';
import { confirm } from '../ui/ConfirmDialog';
import { useApi, invalidateFinance } from '../lib/useApi';
import { fmtNum as fmtCzk } from '../lib/format';
import { useIntent } from '../lib/intent';
import PageHeader from '../design/PageHeader';
import UnitPlate from '../design/UnitPlate';
import StatRow from '../design/StatRow';
import YearSwitch from '../design/YearSwitch';
import Notice from '../design/Notice';

const MONTH_NAMES = ["", "Leden", "Únor", "Březen", "Duben", "Květen", "Červen", "Červenec", "Srpen", "Září", "Říjen", "Listopad", "Prosinec"];
// 2. pád pro „od ledna“, „od července“ …
const MONTH_GEN = ["", "ledna", "února", "března", "dubna", "května", "června", "července", "srpna", "září", "října", "listopadu", "prosince"];
const MONTH_SHORT = ["", "Led", "Úno", "Bře", "Dub", "Kvě", "Čer", "Čvc", "Srp", "Zář", "Říj", "Lis", "Pro"];

// Složky předpisu (fond oprav / příspěvek na správu + zálohy na služby)
const PRESCRIPTION_FIELDS = [
  { key: 'repair_fund', label: 'Příspěvek na správu domu / fond oprav' },
  { key: 'advance_electricity', label: 'Záloha – elektřina společných prostor' },
  { key: 'advance_water', label: 'Záloha – vodné a stočné' },
  { key: 'advance_maintenance', label: 'Záloha – úklid, údržba' },
  { key: 'advance_other', label: 'Záloha – ostatní služby' },
];
const SERVICE_KEYS = PRESCRIPTION_FIELDS.slice(1).map((f) => f.key);
const fmtDateCz = (iso) => (iso ? iso.split('-').reverse().map(Number).join('. ') : '');
const normAccount = (a) => a.replace(/\s+/g, '').toLowerCase();

/**
 * Skupiny bytů hrazených jednou platbou – odvozeno z dat (nic napevno):
 * - aktivní pravidla párování „Platba vlastníka“ (owner_payment) rozdělená na více bytů,
 * - byty se stejným účtem vlastníka (owner_bank_account; více účtů oddělených čárkou).
 * Vrací pole skupin [{ ids: Set<apartment_id>, account }].
 */
function sharedPaymentGroups(matrix, rules) {
  const groups = [];
  const add = (ids, account) => {
    if (ids.length < 2) return;
    const key = [...ids].sort((a, b) => a - b).join(',');
    if (!groups.some((g) => g.key === key)) groups.push({ key, ids: new Set(ids), account });
  };
  for (const r of rules || []) {
    if (r.action !== 'owner_payment' || r.active === false) continue;
    const ids = [...new Set((r.split_json || []).map((p) => Number(p.apartment_id)).filter(Boolean))];
    add(ids, r.match_account || '');
  }
  const byAccount = new Map();
  for (const row of matrix || []) {
    for (const acc of String(row.owner_bank_account || '').split(',').map(normAccount).filter(Boolean)) {
      if (!byAccount.has(acc)) byAccount.set(acc, []);
      byAccount.get(acc).push(row.apartment_id);
    }
  }
  for (const [acc, ids] of byAccount) add([...new Set(ids)], acc);
  return groups;
}

export default function PaymentsView({ currentYear }) {
  const [year, setYear] = useState(currentYear);
  const [newPaymentModal, setNewPaymentModal] = useState(null);
  const [editPaymentModal, setEditPaymentModal] = useState(null);
  const [monthDetailModal, setMonthDetailModal] = useState(null);
  const [bankModalOpen, setBankModalOpen] = useState(false);
  const [editContributionModal, setEditContributionModal] = useState(null);
  const [qrModal, setQrModal] = useState(null); // { apt, month, remaining }
  const [msg, setMsg] = useState('');

  const { data: loaded } = useApi(
    `payments/${year}`,
    async () => {
      const [payments, prescriptions] = await Promise.all([getPayments(year), getPrescriptions(year)]);
      return { payments, prescriptions };
    },
    [year],
    { onError: (err) => toast.error(`Chyba: ${err.message}`) }
  );
  const paymentsData = loaded?.payments ?? null;
  const prescriptionsData = loaded?.prescriptions ?? [];
  // Pravidla párování jsou jen doplňková informace – chyba načtení se nehlásí
  const { data: bankRules } = useApi('bank/rules', getBankRules);
  const sharedGroups = sharedPaymentGroups(paymentsData?.matrix, bankRules);
  const rowById = new Map((paymentsData?.matrix || []).map((r) => [r.apartment_id, r]));
  const unitsOf = (ids) => [...ids].map((id) => rowById.get(id)?.unit_number).filter(Boolean).sort((a, b) => a - b);
  const openNewPayment = () => setNewPaymentModal({
      apartment_id: prescriptionsData[0]?.apartment_id || 1,
      year,
      month: new Date().getMonth() + 1,
      amount: prescriptionsData[0]?.total_monthly || 2500,
      payment_date: new Date().toISOString().split('T')[0],
      payment_type: 'bank',
      variable_symbol: '',
      note: 'Bankovní platba'
      });
  useIntent('new-payment', openNewPayment, Boolean(paymentsData?.matrix?.length));
  useIntent('bank-import', () => setBankModalOpen(true), Boolean(paymentsData));
  const groupTotal = (ids) => [...ids].reduce((acc, id) => acc + (rowById.get(id)?.monthly_prescribed || 0), 0);

  // Po zápisu přenačíst platby i navázaná data (nástěnka, účetnictví, vyúčtování …)
  const loadAll = () => invalidateFinance();

  const handleQuickPay = async (aptId, month) => {
    try {
      await quickPay({
        apartment_id: aptId,
        year,
        month,
        payment_date: new Date().toISOString().split('T')[0]
      });
      setMonthDetailModal(null);
      setMsg(`Platba za měsíc ${MONTH_NAMES[month]} byla zapsána.`);
      setTimeout(() => setMsg(''), 4000);
      loadAll();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const handleToggleIgnoreMonth = async (aptId, unitNumber, month, shouldIgnore) => {
    try {
      await setIgnoreMonth({
        apartment_id: aptId,
        year,
        month,
        ignored: shouldIgnore,
        note: shouldIgnore ? 'Ignorovaný měsíc (bez předpisu a platby)' : '',
        delete_existing_payments: shouldIgnore
      });
      setMonthDetailModal(null);
      setMsg(
        shouldIgnore
          ? `Měsíc ${MONTH_NAMES[month]} ${year} u Bytu č. ${unitNumber} byl nastaven jako ignorovaný (neřeší se předpis ani úhrada).`
          : `Ignorování měsíce ${MONTH_NAMES[month]} ${year} u Bytu č. ${unitNumber} bylo zrušeno.`
      );
      setTimeout(() => setMsg(''), 4000);
      loadAll();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const handleEditPaymentSubmit = async (e) => {
    e.preventDefault();
    try {
      await updatePayment(editPaymentModal.id, {
        apartment_id: editPaymentModal.apartment_id,
        year: editPaymentModal.year || year,
        month: editPaymentModal.month,
        amount: parseFloat(editPaymentModal.amount) || 0,
        payment_date: editPaymentModal.payment_date,
        payment_type: editPaymentModal.payment_type || 'bank',
        variable_symbol: editPaymentModal.variable_symbol || '',
        note: editPaymentModal.note || ''
      });
      setEditPaymentModal(null);
      setMonthDetailModal(null);
      setMsg('Platba byla úspěšně upravena.');
      setTimeout(() => setMsg(''), 4000);
      loadAll();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  // Historie předpisů bytu v roce (z GET /prescriptions/{year}) – vždy aktuální po přenačtení
  const historyFor = (aptId) => prescriptionsData.find((p) => p.apartment_id === aptId)?.history ?? [];

  const valuesFrom = (rec) => Object.fromEntries(PRESCRIPTION_FIELDS.map((f) => [f.key, rec ? Number(rec[f.key]) || 0 : 0]));

  const openContributionModal = (row) => {
    const item = prescriptionsData.find((p) => p.apartment_id === row.apartment_id);
    setEditContributionModal({
      apartment_id: row.apartment_id,
      unit_number: row.unit_number,
      owner_name: row.owner_name,
      valid_from_month: item?.valid_from_month || 1,
      ...valuesFrom(item),
      showServices: SERVICE_KEYS.some((k) => (item?.[k] || 0) > 0),
    });
  };

  // Přepnutí „platí od měsíce“: existující změna → načíst její hodnoty, jinak ponechat zadané
  const changeValidFrom = (month) => {
    const existing = historyFor(editContributionModal.apartment_id).find((h) => h.valid_from_month === month);
    setEditContributionModal({
      ...editContributionModal,
      valid_from_month: month,
      ...(existing ? valuesFrom(existing) : {}),
    });
  };

  const handleSaveContribution = async (e) => {
    e.preventDefault();
    const m = editContributionModal;
    try {
      const res = await savePrescription({
        apartment_id: m.apartment_id,
        year,
        valid_from_month: m.valid_from_month,
        ...Object.fromEntries(PRESCRIPTION_FIELDS.map((f) => [f.key, parseFloat(m[f.key]) || 0])),
      });
      toast.success(`Předpis pro Byt č. ${m.unit_number} platný od ${MONTH_GEN[res?.valid_from_month || m.valid_from_month]} ${year} byl uložen.`);
      setEditContributionModal(null);
      loadAll();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const handleDeletePrescription = async (rec) => {
    const ok = await confirm({
      title: 'Smazat změnu předpisu',
      message: `Smazat předpis platný od ${MONTH_GEN[rec.valid_from_month]} ${year} (${fmtCzk(rec.total_monthly)} Kč/měs.)? Od tohoto měsíce bude platit předchozí předpis.`,
      confirmLabel: 'Smazat',
      danger: true,
    });
    if (!ok) return;
    try {
      await deletePrescription(rec.id);
      toast.success('Změna předpisu byla smazána.');
      if (editContributionModal?.valid_from_month === rec.valid_from_month) {
        setEditContributionModal({ ...editContributionModal, valid_from_month: 1 });
      }
      loadAll();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const handleCreatePaymentSubmit = async (e) => {
    e.preventDefault();
    try {
      await createPayment(newPaymentModal);
      setNewPaymentModal(null);
      setMsg('Platba byla úspěšně zaznamenána.');
      setTimeout(() => setMsg(''), 4000);
      loadAll();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const handleDeletePayment = async (paymentId) => {
    if (await confirm({
      title: 'Smazat platbu',
      message: 'Opravdu chcete smazat tento platební záznam?',
      confirmLabel: 'Smazat',
      danger: true,
    })) {
      try {
        await deletePayment(paymentId);
        setMonthDetailModal(null);
        setMsg('Platba byla smazána.');
        setTimeout(() => setMsg(''), 4000);
        loadAll();
      } catch (err) {
        toast.error(`Chyba: ${err.message}`);
      }
    }
  };

  return (
    <div className="space-y-6">
      {msg && <Notice kind="ok" onClose={() => setMsg('')}>{msg}</Notice>}

      {/* Hlavička + souhrn roku */}
      <div>
        <PageHeader
          title="Předpisy a platby"
          meta={`Kdo má za který měsíc zaplaceno`}
          actions={
            <>
              <YearSwitch year={year} onChange={setYear} />
              <button onClick={() => setBankModalOpen(true)} className="btn">
                Import z banky
              </button>
              <button
                onClick={openNewPayment}
                className="btn btn-primary"
              >
                <Plus className="w-4 h-4" /> Zapsat platbu
              </button>
            </>
          }
        />
        {paymentsData?.matrix?.length > 0 && (() => {
          const rows = paymentsData.matrix;
          const sum = (fn) => rows.reduce((acc, r) => acc + (fn(r) || 0), 0);
          const monthly = sum((r) => r.monthly_prescribed);
          const paid = sum((r) => r.total_paid_year);
          const debt = sum((r) => (r.year_balance < 0 ? -r.year_balance : 0));
          const over = sum((r) => (r.year_balance > 0 ? r.year_balance : 0));
          const debtors = rows.filter((r) => r.year_balance < 0).length;
          const fmtK = (v) => `${Math.round(v).toLocaleString('cs-CZ')} Kč`;
          return (
            <StatRow
              items={[
                { label: 'Předpis měsíčně', value: fmtK(monthly), note: `${rows.length} bytů` },
                { label: `Zaplaceno ${year}`, value: fmtK(paid), note: `${paymentsData.active_months_count ?? 12} aktivních měsíců` },
                {
                  // Roční bilance zahrnuje i dosud nesplatné měsíce – skutečné dluhy po splatnosti jsou v Dlužnících
                  label: `Zbývá uhradit za ${year}`,
                  value: fmtK(debt),
                  note: debt > 0 ? `${debtors} ${debtors === 1 ? 'byt' : 'byty'} · včetně nesplatných měsíců` : 'vše uhrazeno',
                  title: 'Součet neuhrazených předpisů celého roku včetně měsíců, které ještě nejsou splatné. Dluhy po splatnosti ukazuje záložka Dlužníci.',
                },
                { label: 'Přeplatky', value: fmtK(over), note: 'zaplaceno nad předpis' },
              ]}
            />
          );
        })()}
      </div>

      {/* OBSAH: MATICE PLATEB */}
      <div className="space-y-3">
        
        {/* Informační lišta k počátku plateb a pravidlům */}
        <div className="text-xs text-fg-2 flex flex-col md:flex-row items-start md:items-center justify-between gap-3">
          <div className="flex items-start md:items-center gap-2">
            <Clock className="w-4 h-4 text-fg-3 shrink-0 mt-0.5 md:mt-0" />
            <div>
              {paymentsData?.is_before_operations ? (
                <>Rok {year} je před zahájením hospodaření SVJ ({paymentsData.operations_start_year}) – předpisy netvoří dluh.</>
              ) : paymentsData && paymentsData.operations_start_year === year && paymentsData.operations_start_month > 1 ? (
                <>
                  Počátek plateb domu: <strong>{MONTH_NAMES[paymentsData.operations_start_month]} {year}</strong> (zahájení {fmtDateCz(paymentsData.operations_start_date)}).
                  {' '}Měsíce před zahájením netvoří dluh. V roce {year} je aktivních <strong>{paymentsData.active_months_count} měsíců</strong>.
                </>
              ) : (
                <>V roce {year} je aktivních <strong>{paymentsData?.active_months_count ?? 12} měsíců</strong>. Předpis každého měsíce se řídí změnou platnou od daného měsíce.</>
              )}
            </div>
          </div>
          {sharedGroups.map((g) => (
            <div key={g.key} className="flex items-center gap-2 text-fg-2 text-2xs shrink-0">
              <Users className="w-3.5 h-3.5 text-fg-3" />
              <span>Byty {unitsOf(g.ids).join(' a ')} se hradí jednou platbou ({fmtCzk(groupTotal(g.ids))} Kč/měs.)</span>
            </div>
          ))}
        </div>

        <div className="panel overflow-hidden">
        <div className="flex flex-col xl:flex-row justify-between xl:items-center gap-x-6 gap-y-3 px-5 py-4 border-b border-line">
          <div>
            <h2 className="text-base font-semibold text-fg">Platby po měsících</h2>
            <p className="text-xs text-fg-3">Klikněte na měsíc: zapíšete úhradu, opravíte platbu nebo měsíc vynecháte.</p>
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-fg-2">
            {[['mcell-ok', '✓', 'zaplaceno'], ['mcell-part', '1 250', 'část'], ['mcell-bad', '2 500', 'dluh'], ['mcell-ign', '—', 'ignorováno'], ['mcell-pre', '·', 'před zahájením']].map(([cls, sample, label]) => (
              <span key={cls} className="flex items-center gap-1.5 whitespace-nowrap">
                <span className={`mcell ${cls} h-6! w-auto! min-w-6 px-1.5!`} aria-hidden="true">{sample}</span> {label}
              </span>
            ))}
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-line-strong text-fg-3 text-2xs">
                <th className="py-2 px-3 font-medium min-w-[170px] sticky left-0 z-10 bg-surface">Byt / vlastník</th>
                <th className="py-2 px-2 font-medium text-right min-w-[110px]">Předpis / měs.</th>
                {MONTH_SHORT.slice(1).map((m, i) => (
                  <th key={i} className="py-2 px-1 font-medium text-center min-w-[52px]">{m}</th>
                ))}
                <th className="py-2 px-3 font-medium text-right border-l border-line">Zaplaceno</th>
                <th className="py-2 px-3 font-medium text-right">Bilance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {paymentsData?.matrix.map((row) => (
                <tr key={row.apartment_id} className="hover:bg-surface-2/60">
                  <td className="py-2 px-3 sticky left-0 z-10 bg-surface">
                    <div className="flex items-center gap-3">
                    <UnitPlate n={row.unit_number} />
                    <div className="min-w-0">
                    <div className="font-semibold text-fg text-ui truncate max-w-[180px]" title={row.owner_name}>{row.owner_name}</div>
                    {row.owner_bank_account && (
                      <div className="text-3xs font-mono text-fg-3 truncate max-w-[160px]" title={row.owner_bank_account}>
                        {row.owner_bank_account}
                      </div>
                    )}
                    {sharedGroups.filter((g) => g.ids.has(row.apartment_id)).map((g) => (
                      <div key={g.key} className="mt-1">
                        <span className="inline-flex items-center gap-1 text-3xs text-fg-3">
                          <Users className="w-3 h-3 text-fg-3" />
                          Společná platba s {unitsOf([...g.ids].filter((id) => id !== row.apartment_id)).map((u) => `Bytem ${u}`).join(', ')} ({fmtCzk(groupTotal(g.ids))} Kč)
                        </span>
                      </div>
                    ))}
                    </div>
                    </div>
                  </td>
                  <td className="py-2 px-2 text-right font-medium text-fg-2 whitespace-nowrap">
                    <div className="flex items-center justify-end gap-1.5 group">
                      <span className="font-semibold text-fg">{fmtCzk(row.monthly_prescribed)} Kč</span>
                      <button
                        onClick={() => openContributionModal(row)}
                        className="p-1 text-fg-3 hover:text-accent hover:bg-surface-3 rounded opacity-60 group-hover:opacity-100 transition-opacity"
                        title="Upravit předpis / změnu od měsíce"
                      >
                        <Edit3 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                    {row.prescription_carried_from_year && (
                      <div className="text-3xs text-fg-3 font-normal" title={`Pro rok ${year} zatím není zadaný vlastní předpis – platí poslední z roku ${row.prescription_carried_from_year}.`}>
                        pokračuje z {row.prescription_carried_from_year}
                      </div>
                    )}
                    {(row.prescription_history?.length ?? 0) > 1 && (
                      <div className="mt-0.5 space-y-0.5 text-3xs text-fg-3 font-normal">
                        {row.prescription_history.map((h) => (
                          <div key={h.id ?? 'carried'}>od {MONTH_SHORT[h.valid_from_month].toLowerCase()}: {fmtCzk(h.total_monthly)} Kč</div>
                        ))}
                      </div>
                    )}
                  </td>
                  {/* 12 měsíců */}
                  {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => {
                    const mData = row.months[m];
                    const isBeforeStart = mData.status === 'before_start';
                    const isIgnored = mData.status === 'ignored';
                    const isPaid = mData.status === 'paid';
                    const isPartial = mData.status === 'partial';
                    const isZero = mData.status === 'zero';
                    // Od tohoto měsíce platí nový předpis (změna v průběhu roku)
                    const changeStarts = m > 1 && mData.prescription_valid_from_month === m;

                    return (
                      <td
                        key={m}
                        className={`py-1.5 px-0.5 text-center ${changeStarts ? 'border-l-2 border-accent' : ''}`}
                        title={changeStarts ? `Od ${MONTH_GEN[m]} platí nový předpis: ${fmtCzk(mData.prescribed)} Kč` : undefined}
                      >
                        {isBeforeStart ? (
                          mData.paid > 0 ? (
                            <button
                              onClick={() => setMonthDetailModal({ apt: row, month: m, data: mData })}
                              className="mcell mcell-ok"
                              title={`Před vznikem účtu, platba: ${mData.paid} Kč (klikněte pro úpravu)`}
                            >
                              {Math.round(mData.paid).toLocaleString('cs-CZ')}
                            </button>
                          ) : (
                            <span 
                              className="mcell mcell-pre cursor-default"
                              title="Před zahájením hospodaření SVJ"
                            >
                              ·
                            </span>
                          )
                        ) : isIgnored ? (
                          <button
                            onClick={() => setMonthDetailModal({ apt: row, month: m, data: mData })}
                            className="mcell mcell-ign"
                            title={`Měsíc ignorován (bez předpisu a závazku). Kliknutím zobrazíte možnosti.`}
                          >
                            —
                          </button>
                        ) : isPaid ? (
                          <button
                            onClick={() => setMonthDetailModal({ apt: row, month: m, data: mData })}
                            className="mcell mcell-ok"
                            title={`Uhrazeno: ${mData.paid} Kč. Klikněte pro úpravu nebo ignorování měsíce.`}
                          >
                            ✓
                          </button>
                        ) : isPartial ? (
                          <button
                            onClick={() => setMonthDetailModal({ apt: row, month: m, data: mData })}
                            className="mcell mcell-part"
                            title={`Částečně: ${mData.paid} / ${mData.prescribed} Kč. Klikněte pro úpravu.`}
                          >
                            {Math.round(mData.paid).toLocaleString('cs-CZ')}
                          </button>
                        ) : isZero ? (
                          <button
                            onClick={() => setMonthDetailModal({ apt: row, month: m, data: mData })}
                            className="mcell"
                          >
                            ·
                          </button>
                        ) : (
                          <button
                            onClick={() => setMonthDetailModal({ apt: row, month: m, data: mData })}
                            className="mcell mcell-bad"
                            title={`Nezaplaceno (${mData.prescribed} Kč). Klikněte pro zapsání úhrady nebo ignorování měsíce.`}
                          >
                            {Math.round(Math.max(mData.prescribed - (mData.paid || 0), 0)).toLocaleString('cs-CZ')}
                          </button>
                        )}
                      </td>
                    );
                  })}
                  {/* Celkem zaplaceno */}
                  <td className="py-2 px-3 text-right font-medium text-fg tabular-nums border-l border-line whitespace-nowrap">
                    {fmtCzk(row.total_paid_year)} Kč
                  </td>
                  {/* Roční bilance */}
                  <td className="py-2 px-3 text-right font-medium tabular-nums whitespace-nowrap">
                    {row.year_balance >= 0 ? (
                      <span className={row.year_balance > 0 ? 'text-ok' : 'text-fg-2'}>{row.year_balance > 0 ? '+' : ''}{fmtCzk(row.year_balance)} Kč</span>
                    ) : (
                      <span className="text-bad">−{fmtCzk(Math.abs(row.year_balance))} Kč</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        </div>
      </div>

      {/* Úhrady nedoplatků z vyúčtování – nejsou platbou měsíčního předpisu */}
      {(paymentsData?.settlement_payments?.length ?? 0) > 0 && (
        <div className="space-y-2">
          <h2 className="text-sm font-semibold text-fg">Úhrady nedoplatků z vyúčtování přijaté v roce {year}</h2>
          <div className="overflow-x-auto border border-line rounded-md bg-surface">
            <table className="table">
              <thead>
                <tr><th>Datum</th><th>Byt</th><th>Vyúčtování za rok</th><th className="text-right">Částka</th><th>Poznámka</th><th className="w-10" /></tr>
              </thead>
              <tbody>
                {paymentsData.settlement_payments.map((p) => (
                  <tr key={p.id}>
                    <td className="whitespace-nowrap">{fmtDateCz(p.payment_date)}</td>
                    <td>č. {unitsOf([p.apartment_id]).join('')}</td>
                    <td>{p.settlement_year}</td>
                    <td className="amount-cell tabular-nums">{fmtCzk(p.amount)} Kč</td>
                    <td className="text-fg-3">{p.note}</td>
                    <td>
                      <button type="button" className="btn btn-ghost btn-icon" onClick={() => handleDeletePayment(p.id)} aria-label="Smazat úhradu nedoplatku">
                        <Trash2 />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Modal: Předpis bytu – platnost od měsíce, historie změn */}
      {editContributionModal && (() => {
        const m = editContributionModal;
        const history = historyFor(m.apartment_id);
        const isExisting = history.some((h) => h.id && h.valid_from_month === m.valid_from_month);
        const total = PRESCRIPTION_FIELDS.reduce((acc, f) => acc + (parseFloat(m[f.key]) || 0), 0);
        const setField = (key, value) => setEditContributionModal({ ...m, [key]: value });
        return (
          <Overlay onClose={() => setEditContributionModal(null)} label="Měsíční předpis" className="flex items-center justify-center p-4">
            <div className="bg-surface rounded-md max-w-md w-full p-6 border border-line max-h-[90vh] overflow-y-auto">
              <h3 className="text-lg font-semibold text-fg mb-1">
                Měsíční předpis — Byt č. {m.unit_number} ({year})
              </h3>
              <p className="text-xs text-fg-3 mb-4">
                Vlastník: <strong className="text-fg-2">{m.owner_name}</strong>. Předpis platí od zvoleného měsíce až do další změny.
              </p>

              {/* Historie změn předpisu v roce */}
              <div className="mb-4">
                <div className="label mb-1">Změny předpisu v roce {year}</div>
                {history.length === 0 ? (
                  <p className="text-xs text-fg-3">Zatím žádný předpis – uložením vznikne předpis platný od zvoleného měsíce.</p>
                ) : (
                  <div className="border border-line rounded-md divide-y divide-line">
                    {history.map((h) => (
                      <div
                        key={h.id ?? 'carried'}
                        className={`flex items-center justify-between px-3 py-1.5 text-xs ${h.valid_from_month === m.valid_from_month ? 'bg-accent-soft' : ''}`}
                      >
                        <button
                          type="button"
                          onClick={() => changeValidFrom(h.valid_from_month)}
                          className="text-left text-fg-2 hover:text-fg"
                          title="Upravit tuto změnu"
                        >
                          od <strong className="text-fg">{MONTH_GEN[h.valid_from_month]}</strong>: {fmtCzk(h.total_monthly)} Kč/měs.
                          {h.services_monthly > 0 && <span className="text-fg-3"> (z toho služby {fmtCzk(h.services_monthly)} Kč)</span>}
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeletePrescription(h)}
                          disabled={!h.id}
                          className="btn btn-danger btn-icon"
                          title={h.id ? 'Smazat tuto změnu předpisu' : `Převzato z roku ${h.carried_from_year}; uložením vznikne předpis pro rok ${year}`}
                          aria-label={`Smazat předpis od ${MONTH_NAMES[h.valid_from_month]}`}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <form onSubmit={handleSaveContribution} className="space-y-4 text-xs">
                <div>
                  <label className="block font-semibold text-fg-2 mb-1" htmlFor="presc-valid-from">Platí od měsíce</label>
                  <select
                    id="presc-valid-from"
                    value={m.valid_from_month}
                    onChange={(e) => changeValidFrom(parseInt(e.target.value))}
                    className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface text-fg"
                  >
                    {MONTH_NAMES.slice(1).map((name, i) => (
                      <option key={i + 1} value={i + 1}>
                        {name}{history.some((h) => h.id && h.valid_from_month === i + 1) ? ' (upravit existující)' : ''}
                      </option>
                    ))}
                  </select>
                  <p className="text-2xs text-fg-3 mt-1">
                    {isExisting
                      ? 'Upravujete existující předpis s touto platností.'
                      : `Vznikne nová změna předpisu platná od ${MONTH_GEN[m.valid_from_month]} ${year}.`}
                  </p>
                </div>

                <div>
                  <label className="block font-semibold text-fg-2 mb-1" htmlFor="presc-repair-fund">
                    {m.showServices ? PRESCRIPTION_FIELDS[0].label : 'Jednotný měsíční příspěvek'} (Kč)
                  </label>
                  <input
                    id="presc-repair-fund"
                    type="number"
                    step="0.01"
                    min="0"
                    value={m.repair_fund}
                    onChange={(e) => setField('repair_fund', e.target.value)}
                    className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface text-fg font-semibold text-sm"
                    required
                    autoFocus
                  />
                  {!m.showServices && (
                    <p className="text-2xs text-fg-3 mt-1">
                      Bez záloh na služby hradí náklady služeb za tyto měsíce příspěvek (ve vyúčtování „hrazeno z příspěvku“).
                    </p>
                  )}
                </div>

                {m.showServices ? (
                  <div className="space-y-2 border border-line rounded-md p-3">
                    <div className="label">Zálohy na služby (vyúčtovávají se dle zák. č. 67/2013 Sb.)</div>
                    {PRESCRIPTION_FIELDS.slice(1).map((f) => (
                      <div key={f.key} className="flex items-center justify-between gap-2">
                        <label htmlFor={`presc-${f.key}`} className="text-fg-2">{f.label}</label>
                        <input
                          id={`presc-${f.key}`}
                          type="number"
                          step="0.01"
                          min="0"
                          value={m[f.key]}
                          onChange={(e) => setField(f.key, e.target.value)}
                          className="w-28 px-2 py-1 border border-line-strong rounded-md bg-surface text-fg text-right"
                        />
                      </div>
                    ))}
                  </div>
                ) : (
                  <button type="button" onClick={() => setField('showServices', true)} className="btn btn-ghost btn-sm">
                    <Plus className="w-3.5 h-3.5" /> Rozdělit na fond oprav a zálohy na služby
                  </button>
                )}

                <div className="flex justify-between items-center text-fg-2">
                  <span>Celkem měsíčně:</span>
                  <strong className="text-fg text-sm">{fmtCzk(total)} Kč</strong>
                </div>

                <div className="flex justify-end gap-2 pt-2 border-t border-line">
                  <button type="button" onClick={() => setEditContributionModal(null)} className="btn">
                    Zrušit
                  </button>
                  <button type="submit" className="btn btn-primary">
                    Uložit předpis
                  </button>
                </div>
              </form>
            </div>
          </Overlay>
        );
      })()}

      {/* Modal: Detail úhrad pro konkrétní měsíc */}
      {monthDetailModal && (
        <Overlay onClose={() => setMonthDetailModal(null)} label="Detail měsíce" className="flex items-center justify-center p-4">
          <div className="bg-surface rounded-md max-w-md w-full p-6 border border-line">
            <div className="flex justify-between items-center mb-3 pb-2 border-b border-line">
              <h3 className="text-lg font-semibold text-fg">
                Byt č. {monthDetailModal.apt.unit_number} — {MONTH_NAMES[monthDetailModal.month]} {year}
              </h3>
              <button onClick={() => setMonthDetailModal(null)} className="icon-btn" aria-label="Zavřít">✕</button>
            </div>

            <div className="bg-surface-2 p-3 rounded-md border border-line/70 text-xs space-y-1.5 mb-4">
              <div className="flex justify-between">
                <span className="text-fg-3">Vlastník:</span>
                <span className="font-semibold text-fg">{monthDetailModal.apt.owner_name}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-fg-3">Stav měsíce:</span>
                <span className="font-semibold">
                  {monthDetailModal.data.ignored ? (
                    <span className="text-fg-2 text-2xs">
                      Ignorováno (neřeší se předpis ani úhrada)
                    </span>
                  ) : monthDetailModal.data.status === 'paid' ? (
                    <span className="text-ok">Uhrazeno</span>
                  ) : monthDetailModal.data.status === 'partial' ? (
                    <span className="text-warn">Částečně uhrazeno</span>
                  ) : (
                    <span className="text-bad">Neuhrazeno</span>
                  )}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-fg-3">Měsíční předpis (závazek):</span>
                <span className="font-semibold text-fg">
                  {monthDetailModal.data.ignored
                    ? '0 Kč (ignorováno)'
                    : `${fmtCzk(monthDetailModal.data.prescribed)} Kč`}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-fg-3">Zaevidováno na platbách:</span>
                <span className="font-semibold text-ok">{fmtCzk(monthDetailModal.data.paid)} Kč</span>
              </div>
            </div>

            {/* Rychlé akce pro měsíc */}
            <div className="space-y-2 mb-4">
              {!monthDetailModal.data.ignored && monthDetailModal.data.status !== 'paid' && (
                <button
                  onClick={() => handleQuickPay(monthDetailModal.apt.apartment_id, monthDetailModal.month)}
                  className="w-full py-2 px-3 bg-ok hover:bg-ok text-surface rounded-md text-xs font-semibold flex items-center justify-center gap-2 transition-colors"
                >
                  <CheckCircle2 className="w-4 h-4" />
                  Zapsat úhradu dle předpisu ({fmtCzk(monthDetailModal.data.prescribed)} Kč)
                </button>
              )}

              <button
                onClick={() => {
                  const apt = monthDetailModal.apt;
                  const m = monthDetailModal.month;
                  setMonthDetailModal(null);
                  setNewPaymentModal({
                    apartment_id: apt.apartment_id,
                    year,
                    month: m,
                    amount: monthDetailModal.data.prescribed || apt.monthly_prescribed || 0,
                    payment_date: new Date().toISOString().split('T')[0],
                    payment_type: 'bank',
                    variable_symbol: '',
                    note: `Úhrada za ${MONTH_NAMES[m]} ${year}`
                  });
                }}
                className="btn w-full justify-center"
              >
                <Plus className="w-4 h-4" />
                Zapsat vlastní platbu / jinou částku
              </button>

              {!monthDetailModal.data.ignored && monthDetailModal.data.prescribed > 0 && (
                <button
                  onClick={() => {
                    const { apt, month, data } = monthDetailModal;
                    setMonthDetailModal(null);
                    setQrModal({ apt, month, remaining: Math.round((data.prescribed - data.paid) * 100) / 100 });
                  }}
                  className="btn w-full justify-center"
                >
                  <QrCode className="w-4 h-4" />
                  QR k platbě (pro vlastníka)
                </button>
              )}

              {monthDetailModal.data.ignored ? (
                <button
                  onClick={() => handleToggleIgnoreMonth(
                    monthDetailModal.apt.apartment_id,
                    monthDetailModal.apt.unit_number,
                    monthDetailModal.month,
                    false
                  )}
                  className="btn w-full justify-center"
                >
                  <RotateCcw className="w-4 h-4 text-fg-2" />
                  Zrušit ignorování měsíce (obnovit předpis)
                </button>
              ) : (
                <button
                  onClick={async () => {
                    if (monthDetailModal.data.payment_records.length > 0) {
                      const ok = await confirm({
                        title: 'Ignorovat měsíc',
                        message: `V měsíci ${MONTH_NAMES[monthDetailModal.month]} je již zapsána platba (${monthDetailModal.data.paid} Kč). Ignorováním měsíce bude tato platba smazána a předpis zálohy zrušen. Pokračovat?`,
                        confirmLabel: 'Ignorovat a smazat platbu',
                        danger: true,
                      });
                      if (!ok) return;
                    }
                    handleToggleIgnoreMonth(
                      monthDetailModal.apt.apartment_id,
                      monthDetailModal.apt.unit_number,
                      monthDetailModal.month,
                      true
                    );
                  }}
                  className="w-full py-2 px-3 bg-surface-3 hover:bg-bad-soft hover:text-bad hover:border-bad/30 text-fg-2 border border-line rounded-md text-xs font-semibold flex items-center justify-center gap-2 transition-colors"
                >
                  <Ban className="w-4 h-4" />
                  Ignorovat měsíc (neřešit závazek ani příjem zálohy)
                </button>
              )}
            </div>

            <div className="space-y-2 mb-4">
              <h4 className="text-xs font-semibold text-fg-2">
                Zaznamenané platby (kliknutím na platbu ji upravíte):
              </h4>
              {monthDetailModal.data.payment_records.length === 0 ? (
                <p className="text-xs text-fg-3 italic">V tomto měsíci není zapsána žádná platba.</p>
              ) : (
                monthDetailModal.data.payment_records.map((p) => (
                  <div
                    key={p.id}
                    onClick={() => setEditPaymentModal({ ...p })}
                    className="flex items-center justify-between p-2.5 bg-surface hover:bg-accent-soft/50 border border-line hover:border-accent rounded-md text-xs cursor-pointer transition-all group"
                    title="Kliknutím upravíte částku, datum nebo poznámku této platby"
                  >
                    <div>
                      <div className="font-semibold text-fg flex items-center gap-1.5">
                        {fmtCzk(p.amount)} Kč
                        <span className="text-3xs font-medium text-accent opacity-80 group-hover:underline flex items-center gap-0.5">
                          <Edit3 className="w-3 h-3" /> Upravit
                        </span>
                      </div>
                      <div className="text-2xs text-fg-3">Dne: {p.payment_date} • {p.payment_type === 'bank' ? 'Banka' : 'Hotovost'}</div>
                      {p.note && <div className="text-2xs text-fg-3">{p.note}</div>}
                    </div>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handleDeletePayment(p.id);
                      }}
                      className="p-1.5 text-bad hover:text-bad hover:bg-bad-soft rounded-md transition-colors"
                      title="Smazat tuto platbu"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                ))
              )}
            </div>

            <div className="flex justify-end pt-3 border-t border-line">
              <button
                onClick={() => setMonthDetailModal(null)}
                className="btn"
              >
                Zavřít
              </button>
            </div>
          </div>
        </Overlay>
      )}

      {/* Modal: QR Platba pro předpis bytu a měsíc */}
      {qrModal && (() => {
        const { apt, month, remaining } = qrModal;
        const mm = String(month).padStart(2, '0');
        const variants = [
          { id: 'full', label: 'Celý předpis', load: () => getQrPrescription(apt.apartment_id, year, month) },
        ];
        if (remaining > 0.004 && remaining < (apt.months?.[month]?.prescribed ?? Infinity) - 0.004) {
          variants.unshift({
            id: 'rest',
            label: `Zbývá doplatit ${fmtCzk(remaining)} Kč`,
            load: () => getQrPayment(apt.apartment_id, remaining, `Doplatek byt ${apt.unit_number} ${mm}/${year}`),
          });
        }
        return (
          <QrPaymentModal
            title={`QR k platbě – byt č. ${apt.unit_number}, ${MONTH_NAMES[month].toLowerCase()} ${year}`}
            subtitle={apt.owner_name}
            variants={variants}
            fileName={`qr-byt-${apt.unit_number}-${year}-${mm}`}
            onClose={() => setQrModal(null)}
          />
        );
      })()}

      {/* Modal: Upravit existující platbu */}
      {editPaymentModal && (
        <Overlay onClose={() => setEditPaymentModal(null)} label="Úprava platby" className="flex items-center justify-center p-4">
          <div className="bg-surface rounded-md max-w-md w-full p-6 border border-line">
            <div className="flex justify-between items-center mb-2">
              <h3 className="text-lg font-semibold text-fg">Upravit platbu vlastníka</h3>
              <button onClick={() => setEditPaymentModal(null)} className="icon-btn" aria-label="Zavřít">✕</button>
            </div>
            <p className="text-xs text-fg-3 mb-4">Úprava částky, data přijetí, měsíce nebo poznámky.</p>

            <form onSubmit={handleEditPaymentSubmit} className="space-y-3 text-xs">
              <div>
                <label className="block font-semibold text-fg-2 mb-1">Bytová jednotka</label>
                <select
                  value={editPaymentModal.apartment_id}
                  onChange={(e) => setEditPaymentModal({ ...editPaymentModal, apartment_id: parseInt(e.target.value) })}
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  required
                >
                  {prescriptionsData.map((p) => (
                    <option key={p.apartment_id} value={p.apartment_id}>
                      Byt č. {p.unit_number} - {p.owner_name}
                    </option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Měsíc</label>
                  <select
                    value={editPaymentModal.month}
                    onChange={(e) => setEditPaymentModal({ ...editPaymentModal, month: parseInt(e.target.value) })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  >
                    {MONTH_NAMES.slice(1).map((m, i) => (
                      <option key={i + 1} value={i + 1}>{m}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Částka (Kč)</label>
                  <input
                    type="number"
                    step="0.01"
                    value={editPaymentModal.amount}
                    onChange={(e) => setEditPaymentModal({ ...editPaymentModal, amount: e.target.value })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-semibold"
                    required
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Datum přijetí platby</label>
                  <input
                    type="date"
                    value={editPaymentModal.payment_date}
                    onChange={(e) => setEditPaymentModal({ ...editPaymentModal, payment_date: e.target.value })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                    required
                  />
                </div>
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Způsob úhrady</label>
                  <select
                    value={editPaymentModal.payment_type || 'bank'}
                    onChange={(e) => setEditPaymentModal({ ...editPaymentModal, payment_type: e.target.value })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  >
                    <option value="bank">Bankovní převod</option>
                    <option value="cash">V hotovosti</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block font-semibold text-fg-2 mb-1">Poznámka</label>
                <input
                  type="text"
                  value={editPaymentModal.note || ''}
                  onChange={(e) => setEditPaymentModal({ ...editPaymentModal, note: e.target.value })}
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                />
              </div>

              <div className="flex justify-between items-center pt-3 border-t border-line">
                <button
                  type="button"
                  onClick={() => {
                    const id = editPaymentModal.id;
                    setEditPaymentModal(null);
                    handleDeletePayment(id);
                  }}
                  className="btn btn-danger"
                >
                  <Trash2 className="w-3.5 h-3.5" /> Smazat
                </button>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setEditPaymentModal(null)}
                    className="btn"
                  >
                    Zrušit
                  </button>
                  <button
                    type="submit"
                    className="btn btn-primary"
                  >
                    Uložit změny
                  </button>
                </div>
              </div>
            </form>
          </div>
        </Overlay>
      )}

      {/* Modal: Zapsat novou platbu */}
      {newPaymentModal && (
        <Overlay onClose={() => setNewPaymentModal(null)} label="Zapsat platbu" className="flex items-center justify-center p-4">
          <div className="bg-surface rounded-md max-w-md w-full p-6 border border-line">
            <h3 className="text-lg font-semibold text-fg mb-1">Zapsat platbu vlastníka</h3>
            <p className="text-xs text-fg-3 mb-4">Záznam přijaté platby na bankovní účet SVJ nebo v hotovosti.</p>

            <form onSubmit={handleCreatePaymentSubmit} className="space-y-3 text-xs">
              <div>
                <label className="block font-semibold text-fg-2 mb-1">Bytová jednotka</label>
                <select
                  value={newPaymentModal.apartment_id}
                  onChange={(e) => {
                    const aptId = parseInt(e.target.value);
                    const pr = prescriptionsData.find(p => p.apartment_id === aptId);
                    setNewPaymentModal({
                      ...newPaymentModal,
                      apartment_id: aptId,
                      amount: pr ? pr.total_monthly : newPaymentModal.amount
                    });
                  }}
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  required
                >
                  {prescriptionsData.map((p) => (
                    <option key={p.apartment_id} value={p.apartment_id}>
                      Byt č. {p.unit_number} - {p.owner_name}
                    </option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Měsíc</label>
                  <select
                    value={newPaymentModal.month}
                    onChange={(e) => setNewPaymentModal({ ...newPaymentModal, month: parseInt(e.target.value) })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  >
                    {MONTH_NAMES.slice(1).map((m, i) => (
                      <option key={i + 1} value={i + 1}>{m}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Částka (Kč)</label>
                  <input
                    type="number"
                    step="0.01"
                    value={newPaymentModal.amount}
                    onChange={(e) => setNewPaymentModal({ ...newPaymentModal, amount: parseFloat(e.target.value) || 0 })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-semibold"
                    required
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Datum přijetí platby</label>
                  <input
                    type="date"
                    value={newPaymentModal.payment_date}
                    onChange={(e) => setNewPaymentModal({ ...newPaymentModal, payment_date: e.target.value })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                    required
                  />
                </div>
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Způsob úhrady</label>
                  <select
                    value={newPaymentModal.payment_type}
                    onChange={(e) => setNewPaymentModal({ ...newPaymentModal, payment_type: e.target.value })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  >
                    <option value="bank">Bankovní převod</option>
                    <option value="cash">V hotovosti</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block font-semibold text-fg-2 mb-1">Poznámka</label>
                <input
                  type="text"
                  value={newPaymentModal.note}
                  onChange={(e) => setNewPaymentModal({ ...newPaymentModal, note: e.target.value })}
                  placeholder="např. Bankovní výpis č. 3"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                />
              </div>

              <div className="flex justify-end gap-2 pt-3 border-t border-line">
                <button
                  type="button"
                  onClick={() => setNewPaymentModal(null)}
                  className="btn"
                >
                  Zrušit
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                >
                  Uložit platbu
                </button>
              </div>
            </form>
          </div>
        </Overlay>
      )}

      {/* Modal: Import bankovního výpisu */}
      <BankImportModal
        isOpen={bankModalOpen}
        onClose={() => setBankModalOpen(false)}
        onSuccess={() => {
          loadAll();
        }}
        apartments={paymentsData?.matrix || []}
      />
    </div>
  );
}
