import { chairRole } from '../lib/statutory';
import React, { useMemo, useState } from 'react';
import Overlay from '../design/Overlay';
import { ChevronDown, ChevronRight, Mail, Printer, Trash2, Download } from 'lucide-react';
import { getDebts, getDebtReminders, createDebtReminder, deleteDebtReminder, createPayment } from '../api';
import { useApi, invalidate, invalidateFinance } from '../lib/useApi';
import { saveTextFile } from '../lib/desktop';
import { toast } from '../ui/toast';
import { confirm } from '../ui/ConfirmDialog';
import Modal from './Modal';
import PageHeader from '../design/PageHeader';
import StatRow from '../design/StatRow';
import UnitPlate from '../design/UnitPlate';

const MONTHS = ['', 'leden', 'únor', 'březen', 'duben', 'květen', 'červen', 'červenec', 'srpen', 'září', 'říjen', 'listopad', 'prosinec'];
const METHOD_LABEL = { print: 'Tisk / osobně', email: 'E-mail', other: 'Jinak' };

const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};
const addDaysIso = (iso, days) => {
  const [y, m, d] = iso.split('-').map(Number);
  const dt = new Date(y, m - 1, d + days);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
};
const fmtCzk = (v) => Number(v ?? 0).toLocaleString('cs-CZ', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmtDate = (iso) => {
  if (!iso) return '–';
  const [y, m, d] = iso.split('-').map(Number);
  return `${d}. ${m}. ${y}`;
};
const itemLabel = (it) =>
  it.kind === 'settlement' ? `Nedoplatek z vyúčtování služeb za rok ${it.year}` : `${it.fund_only ? 'Příspěvek do fondu oprav' : 'Předpis záloh'} – ${MONTHS[it.month]} ${it.year}`;
const itemShort = (it) => (it.kind === 'settlement' ? `vyúčtování ${it.year}` : `${MONTHS[it.month]} ${it.year}${it.fund_only ? ' (fond oprav)' : ''}`);

/** Text upomínky (pro e-mail; tisková verze má stejný obsah). */
function reminderText(apt, svj, deadline) {
  const lines = [
    `Vážená paní, vážený pane,`,
    ``,
    `dovolujeme si Vás upozornit, že k ${fmtDate(apt.asOf)} evidujeme u jednotky č. ${apt.unit_number} (${apt.designation}) tyto neuhrazené platby:`,
    ``,
    ...apt.items.map((it) => `- ${itemLabel(it)}: ${fmtCzk(it.outstanding)} Kč (splatnost ${fmtDate(it.due_date)})`),
    ``,
    `Dlužná částka celkem: ${fmtCzk(apt.debt_total)} Kč`,
    ``,
    `Prosíme o úhradu nejpozději do ${fmtDate(deadline)} na účet SVJ ${svj?.bank_account || '(neuveden)'}` +
      `${apt.variable_symbol ? `, variabilní symbol ${apt.variable_symbol}` : ''}.`,
    `Pokud jste platbu mezitím uhradil(a), považujte prosím tuto upomínku za bezpředmětnou.`,
    ``,
    `S pozdravem`,
    `${svj?.chairman_name || ''}`,
    `${chairRole(svj)}, ${svj?.name || 'SVJ'}`,
  ];
  if (svj?.chairman_phone) lines.push(`tel. ${svj.chairman_phone}`);
  return lines.join('\n');
}

/** Zápis úhrady nedoplatku z vyúčtování (nezapočte se jako platba měsíčního předpisu). */
function SettlementPaymentModal({ apt, item, onClose, onSaved }) {
  const [amount, setAmount] = useState(String(item.outstanding));
  const [date, setDate] = useState(todayIso);
  const [type, setType] = useState('bank');
  const [saving, setSaving] = useState(false);
  const inputCls = 'w-full px-3 py-2 border border-line-strong rounded-md bg-surface text-fg';

  const submit = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      await createPayment({
        apartment_id: apt.apartment_id,
        year: Number(date.slice(0, 4)),
        month: Number(date.slice(5, 7)),
        amount: parseFloat(amount),
        payment_date: date,
        payment_type: type,
        variable_symbol: apt.variable_symbol || '',
        note: `Nedoplatek z vyúčtování ${item.year}`,
        settlement_year: item.year,
      });
      onSaved();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
      setSaving(false);
    }
  };

  return (
    <Modal title={`Úhrada nedoplatku ${item.year} – byt č. ${apt.unit_number}`} subtitle={`Zbývá uhradit ${fmtCzk(item.outstanding)} Kč`} onClose={onClose} maxWidth="max-w-sm">
      <form onSubmit={submit} className="space-y-3 text-ui">
        <label className="block">
          <span className="label">Částka (Kč)</span>
          <input type="number" step="0.01" min="0.01" required value={amount} onChange={(e) => setAmount(e.target.value)} className={inputCls} />
        </label>
        <label className="block">
          <span className="label">Datum přijetí</span>
          <input type="date" required min={`${item.year + 1}-01-01`} value={date} onChange={(e) => setDate(e.target.value)} className={inputCls} />
        </label>
        <label className="block">
          <span className="label">Způsob</span>
          <select value={type} onChange={(e) => setType(e.target.value)} className={inputCls}>
            <option value="bank">Převodem na účet</option>
            <option value="cash">Hotově</option>
          </select>
        </label>
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" onClick={onClose} className="btn">Zrušit</button>
          <button type="submit" disabled={saving} className="btn btn-primary">Zapsat úhradu</button>
        </div>
      </form>
    </Modal>
  );
}

export default function DebtsView() {
  const [asOf, setAsOf] = useState(todayIso);
  const [expanded, setExpanded] = useState({});
  const [printApt, setPrintApt] = useState(null);
  const [payItem, setPayItem] = useState(null); // { apt, item } – zápis úhrady nedoplatku z vyúčtování
  const [deadlineDays, setDeadlineDays] = useState(15);

  const { data, loading, error, reload } = useApi(`debts/${asOf}`, () => getDebts(asOf), [asOf], { keepPreviousData: true });
  const { data: reminders } = useApi('debts/reminders', () => getDebtReminders());

  const svj = data?.svj;
  const debtors = useMemo(
    () => (data?.apartments || []).filter((a) => a.debt_total > 0.004).map((a) => ({ ...a, asOf: data.as_of })),
    [data],
  );
  const deadline = addDaysIso(todayIso(), Number(deadlineDays) || 0);

  const recordReminder = async (apt, method) => {
    try {
      await createDebtReminder({
        apartment_id: apt.apartment_id,
        date: todayIso(),
        amount: apt.debt_total,
        method,
        note: `Lhůta k úhradě ${fmtDate(deadline)}`,
      });
      toast.success(`Upomínka pro byt č. ${apt.unit_number} byla zaevidována.`);
      invalidate('debts');
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const handleEmail = async (apt) => {
    if (!apt.owner_email) return;
    const ok = await confirm({
      title: 'Zaevidovat upomínku?',
      message: `E-mail pro ${apt.owner_name} byl připraven v poštovním programu.\n\nZaevidovat odeslání upomínky na ${fmtCzk(apt.debt_total)} Kč?`,
      confirmLabel: 'Zaevidovat',
      cancelLabel: 'Neevidovat',
    });
    if (ok) recordReminder(apt, 'email');
  };

  const handleDeleteReminder = async (r) => {
    if (!(await confirm({
      title: 'Smazat záznam upomínky',
      message: `Smazat záznam upomínky ze dne ${fmtDate(r.date)} (byt č. ${r.unit_number})?`,
      confirmLabel: 'Smazat',
      danger: true,
    }))) return;
    try {
      await deleteDebtReminder(r.id);
      invalidate('debts');
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const exportCsv = async () => {
    const rows = [['Byt', 'Vlastník', 'Období', 'Splatnost', 'Předepsáno', 'Zaplaceno', 'Dluh', 'Dní po splatnosti']];
    for (const a of debtors) {
      for (const it of a.items) {
        rows.push([a.unit_number, a.owner_name, itemShort(it), it.due_date, it.prescribed, it.paid, it.outstanding, it.days_overdue]);
      }
    }
    const csv = rows
      .map((r) => r.map((c) => {
        const s = typeof c === 'number' ? String(c).replace('.', ',') : String(c ?? '');
        return /[";\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
      }).join(';'))
      .join('\r\n');
    try {
      const saved = await saveTextFile(`dluznici-${data.as_of}.csv`, '﻿' + csv, 'text/csv;charset=utf-8');
      if (saved) toast.success('Přehled dlužníků byl uložen.');
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  if (loading && !data) {
    return <div className="py-16 text-center text-sm text-fg-3">Počítám dluhy…</div>;
  }
  if (error && !data) {
    return (
      <div className="panel p-6">
        <p className="font-semibold text-bad">Přehled dlužníků se nepodařilo načíst</p>
        <p className="text-sm text-fg-2 mt-1">{error.message}</p>
        <button onClick={() => reload().catch(() => {})} className="btn mt-3">Zkusit znovu</button>
      </div>
    );
  }

  const kpis = [
    { label: 'Dluh SVJ celkem', value: `${fmtCzk(data.total_debt)} Kč`, tone: data.total_debt > 0 ? 'bad' : undefined,
      note: data.total_settlement_debt > 0 ? `z toho vyúčtování ${fmtCzk(data.total_settlement_debt)} Kč` : 'nedoplatky předpisů' },
    { label: 'Po splatnosti', value: `${fmtCzk(data.total_overdue)} Kč`, note: `${data.overdue_debtors_count} ${data.overdue_debtors_count === 1 ? 'byt' : 'byty'}` },
    { label: 'Dlužníci', value: `${data.debtors_count} / ${data.apartments.length}`, note: 'bytů s dluhem' },
    { label: 'Splatnost předpisu', value: `${data.payment_due_day}. den`, note: 'v měsíci (Nastavení)' },
  ];

  return (
    <div className="space-y-6">
      {payItem && (
        <SettlementPaymentModal
          {...payItem}
          onClose={() => setPayItem(null)}
          onSaved={() => {
            setPayItem(null);
            toast.success('Úhrada nedoplatku byla zapsána. Najdete ji v Platbách pod maticí.');
            invalidate('debts');
            invalidateFinance();
          }}
        />
      )}
      <div className="no-print space-y-6">
        {/* Záhlaví + klíčová čísla */}
        <div>
          <PageHeader
            title="Dlužníci"
            meta={`Kdo dluží a za co, od zahájení hospodaření${
              data.operations_start?.year ? ` (${MONTHS[data.operations_start.month]} ${data.operations_start.year})` : ''
            } a nedoplatky z vyúčtování`}
            actions={
              <>
                <label className="inline-flex items-center gap-2">
                  <span className="label">Stav k</span>
                  <input
                    type="date"
                    value={asOf}
                    onChange={(e) => e.target.value && setAsOf(e.target.value)}
                    className="px-2.5 h-9 border border-line-strong rounded-md text-ui bg-surface text-fg"
                  />
                </label>
                <button onClick={exportCsv} className="btn" disabled={!debtors.length}>
                  <Download /> Export CSV
                </button>
              </>
            }
          />
          <StatRow items={kpis} />
        </div>

        {/* Tabulka dlužníků */}
        {debtors.length === 0 ? (
          <div className="panel p-6 text-center">
            <p className="text-sm font-medium text-ok">Žádné dluhy</p>
            <p className="text-xs text-fg-3 mt-1">K {fmtDate(data.as_of)} mají všechny byty splatné předpisy uhrazené.</p>
          </div>
        ) : (
          <div className="panel overflow-x-auto">
            <table className="table">
              <thead>
                <tr>
                  <th className="w-8" />
                  <th>Byt</th>
                  <th>Vlastník</th>
                  <th>Dluží od</th>
                  <th className="text-right!">Po splatnosti</th>
                  <th className="text-right!">Dluh celkem</th>
                  <th>Poslední upomínka</th>
                  <th><span className="sr-only">Akce</span></th>
                </tr>
              </thead>
              <tbody>
                {debtors.map((a) => {
                  const open = !!expanded[a.apartment_id];
                  const body = encodeURIComponent(reminderText(a, svj, deadline));
                  const subject = encodeURIComponent(`Upomínka – neuhrazené platby, jednotka č. ${a.unit_number}`);
                  return (
                    <React.Fragment key={a.apartment_id}>
                      <tr>
                        <td>
                          <button
                            className="btn btn-ghost btn-icon"
                            onClick={() => setExpanded((e) => ({ ...e, [a.apartment_id]: !open }))}
                            aria-expanded={open}
                            aria-label={open ? 'Skrýt rozpis' : 'Zobrazit rozpis'}
                          >
                            {open ? <ChevronDown /> : <ChevronRight />}
                          </button>
                        </td>
                        <td><UnitPlate n={a.unit_number} /></td>
                        <td>
                          <div className="font-semibold">{a.owner_name}</div>
                          {a.variable_symbol && <div className="text-2xs text-fg-3">VS <span className="font-mono">{a.variable_symbol}</span></div>}
                        </td>
                        <td>
                          <div className="whitespace-nowrap">{a.oldest_due ? itemShort(a.oldest_due) : '–'}</div>
                          <div className="text-2xs text-fg-3 whitespace-nowrap">
                          {a.unpaid_months_count > 0 && `${a.unpaid_months_count} ${a.unpaid_months_count === 1 ? 'měsíc' : a.unpaid_months_count < 5 ? 'měsíce' : 'měsíců'}`}
                          {a.settlement_debt > 0 && <>{a.unpaid_months_count > 0 && ' + '}vyúčtování</>}
                          </div>
                        </td>
                        <td className="amount-cell tabular-nums">
                          <span className={a.days_overdue > 30 ? 'text-bad font-medium' : a.days_overdue > 0 ? 'text-warn' : 'text-fg-3'}>
                            {a.days_overdue} dní
                          </span>
                        </td>
                        <td className="amount-cell font-semibold tabular-nums">{fmtCzk(a.debt_total)} Kč</td>
                        <td className="text-fg-2 whitespace-nowrap">
                          {a.last_reminder
                            ? <>{fmtDate(a.last_reminder.date)} <span className="text-fg-3">({METHOD_LABEL[a.last_reminder.method] || a.last_reminder.method}{a.last_reminder.count > 1 ? `, ${a.last_reminder.count}×` : ''})</span></>
                            : <span className="text-fg-3">žádná</span>}
                        </td>
                        <td className="text-right whitespace-nowrap">
                          <div className="inline-flex gap-1">
                            <button className="btn btn-sm" onClick={() => setPrintApt(a)}>
                              <Printer /> Upomínka
                            </button>
                            {a.owner_email ? (
                              <a
                                className="btn btn-sm btn-icon" aria-label="E-mail"
                                href={`mailto:${encodeURIComponent(a.owner_email)}?subject=${subject}&body=${body}`}
                                onClick={() => setTimeout(() => handleEmail(a), 300)}
                                title={`Otevřít e-mail pro ${a.owner_email}`}
                              >
                                <Mail />
                              </a>
                            ) : (
                              <button className="btn btn-sm btn-icon" aria-label="E-mail" disabled title="Vlastník nemá vyplněný e-mail (Byty a vlastníci)">
                                <Mail />
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                      {open && (
                        <tr>
                          <td />
                          <td colSpan={7} className="bg-surface-2">
                            <table className="w-full text-xs">
                              <thead>
                                <tr className="text-fg-3 text-left">
                                  <th className="py-1 font-normal">Období</th>
                                  <th className="py-1 font-normal">Splatnost</th>
                                  <th className="py-1 font-normal text-right">Předepsáno</th>
                                  <th className="py-1 font-normal text-right">Zaplaceno</th>
                                  <th className="py-1 font-normal text-right">Dluží</th>
                                  <th className="py-1 font-normal text-right">Dní po splatnosti</th>
                                  <th className="py-1" />
                                </tr>
                              </thead>
                              <tbody>
                                {a.items.map((it) => (
                                  <tr key={`${it.kind}-${it.year}-${it.month}`} className="border-t border-line">
                                    <td className="py-1">{it.kind === 'settlement' ? `Vyúčtování služeb ${it.year}` : itemShort(it)}</td>
                                    <td className="py-1">{fmtDate(it.due_date)}</td>
                                    <td className="py-1 amount-cell tabular-nums">{fmtCzk(it.prescribed)}</td>
                                    <td className="py-1 amount-cell tabular-nums">{fmtCzk(it.paid)}</td>
                                    <td className="py-1 amount-cell tabular-nums font-medium">{fmtCzk(it.outstanding)}</td>
                                    <td className="py-1 amount-cell tabular-nums">{it.overdue ? it.days_overdue : <span className="text-fg-3">není splatné</span>}</td>
                                    <td className="py-1 text-right">
                                      {it.kind === 'settlement' && (
                                        <button type="button" className="btn btn-sm" onClick={() => setPayItem({ apt: a, item: it })}>Zapsat úhradu</button>
                                      )}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                            <p className="text-2xs text-fg-3 mt-2">
                              Předepsáno celkem {fmtCzk(a.prescribed_total)} Kč, zaplaceno {fmtCzk(a.paid_total)} Kč.
                              Přeplatky z jiných měsíců jsou započteny na nejstarší dluh.
                            </p>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
              <tfoot>
                <tr>
                  <td colSpan={5} className="text-right font-medium py-2 px-2.5">Celkem dluh SVJ</td>
                  <td className="amount-cell font-semibold tabular-nums py-2 px-2.5">{fmtCzk(data.total_debt)} Kč</td>
                  <td colSpan={2} />
                </tr>
              </tfoot>
            </table>
          </div>
        )}

        {/* Evidence upomínek */}
        <div className="space-y-2">
          <h3 className="text-sm font-semibold">Odeslané upomínky</h3>
          {!reminders?.length ? (
            <p className="text-xs text-fg-3">Zatím nebyla zaevidována žádná upomínka.</p>
          ) : (
            <div className="panel overflow-x-auto">
              <table className="table">
                <thead>
                  <tr>
                    <th>Datum</th>
                    <th>Byt</th>
                    <th>Vlastník</th>
                    <th>Způsob</th>
                    <th className="text-right">Částka</th>
                    <th>Poznámka</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {reminders.map((r) => (
                    <tr key={r.id}>
                      <td className="whitespace-nowrap">{fmtDate(r.date)}</td>
                      <td>č. {r.unit_number}</td>
                      <td>{r.owner_name}</td>
                      <td>{METHOD_LABEL[r.method] || r.method}</td>
                      <td className="amount-cell tabular-nums">{fmtCzk(r.amount)} Kč</td>
                      <td className="text-fg-2">{r.note}</td>
                      <td className="text-right">
                        <button className="btn btn-ghost btn-icon" onClick={() => handleDeleteReminder(r)} aria-label="Smazat záznam">
                          <Trash2 />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Tisková upomínka – vždy bílý papír A4 */}
      {printApt && (
        <Overlay onClose={() => setPrintApt(null)} label="Upomínka" className="p-4 sm:p-6 print:p-0 print:bg-surface print:static">
          <div className="paper max-w-3xl mx-auto bg-surface rounded-md print:border-none p-6 sm:p-8 space-y-6">
            <div className="no-print flex flex-wrap justify-between items-center gap-3 pb-4 border-b border-line">
              <span className="font-semibold">Upomínka: byt č. {printApt.unit_number}</span>
              <div className="flex flex-wrap items-center gap-2">
                <label className="flex items-center gap-1.5 text-xs text-fg-2">
                  Lhůta k úhradě
                  <input
                    type="number"
                    min="1"
                    max="90"
                    value={deadlineDays}
                    onChange={(e) => setDeadlineDays(e.target.value)}
                    className="px-2 py-1 border border-line-strong rounded-md text-xs bg-surface text-fg w-16"
                  />
                  dní
                </label>
                <button onClick={() => window.print()} className="btn btn-primary">
                  <Printer /> Vytisknout / Uložit do PDF
                </button>
                <button onClick={() => recordReminder(printApt, 'print')} className="btn">Zaevidovat odeslání</button>
                <button onClick={() => setPrintApt(null)} className="btn">Zavřít</button>
              </div>
            </div>

            <ReminderLetter apt={printApt} svj={svj} deadline={deadline} />
          </div>
        </Overlay>
      )}
    </div>
  );
}

function ReminderLetter({ apt, svj, deadline }) {
  return (
    <div className="border border-line-strong rounded-md p-8 text-fg text-ui leading-relaxed space-y-5 print:border-none print:p-0">
      {/* Odesílatel */}
      <div className="flex justify-between items-start border-b-2 border-fg pb-4 gap-6">
        <div>
          <div className="text-base font-semibold">{svj?.name || 'Společenství vlastníků jednotek'}</div>
          <div className="text-fg-2">{svj?.address}</div>
          <div className="text-fg-2">IČO: <span className="font-mono">{svj?.ico || '–'}</span></div>
        </div>
        <div className="text-right text-fg-2 text-xs">
          <div>Dne {fmtDate(todayIso())}</div>
        </div>
      </div>

      {/* Adresát */}
      <div className="flex justify-end">
        <div className="min-w-[45%] border border-line-strong rounded-md p-3">
          <div className="text-3xs text-fg-3">Vlastník jednotky</div>
          <div className="font-semibold">{apt.owner_name}</div>
          <div className="text-fg-2">Jednotka č. {apt.unit_number} – {apt.designation}</div>
          {svj?.address && <div className="text-fg-2">{svj.address}</div>}
        </div>
      </div>

      <h1 className="text-lg font-semibold tracking-tight">UPOMÍNKA – výzva k úhradě dlužných plateb</h1>

      <p>Vážená paní, vážený pane,</p>
      <p>
        dovolujeme si Vás upozornit, že ke dni {fmtDate(apt.asOf)} evidujeme u jednotky č. {apt.unit_number} tyto
        neuhrazené platby příspěvků na správu domu a pozemku a záloh na služby:
      </p>

      <table className="w-full border border-line-strong border-collapse text-xs">
        <thead>
          <tr className="border-b border-line-strong text-fg-2 text-left">
            <th className="p-2 border-r border-line-strong font-semibold">Položka</th>
            <th className="p-2 border-r border-line-strong font-semibold">Splatnost</th>
            <th className="p-2 border-r border-line-strong font-semibold text-right">Předepsáno</th>
            <th className="p-2 border-r border-line-strong font-semibold text-right">Uhrazeno</th>
            <th className="p-2 font-semibold text-right">Dluží (Kč)</th>
          </tr>
        </thead>
        <tbody>
          {apt.items.map((it) => (
            <tr key={`${it.kind}-${it.year}-${it.month}`} className="border-b border-line">
              <td className="p-2 border-r border-line-strong">{itemLabel(it)}</td>
              <td className="p-2 border-r border-line-strong">{fmtDate(it.due_date)}</td>
              <td className="p-2 border-r border-line-strong text-right tabular-nums">{fmtCzk(it.prescribed)}</td>
              <td className="p-2 border-r border-line-strong text-right tabular-nums">{fmtCzk(it.paid)}</td>
              <td className="p-2 text-right tabular-nums">{fmtCzk(it.outstanding)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="border-t-2 border-fg">
            <td colSpan={4} className="p-2 font-semibold text-right">Dlužná částka celkem</td>
            <td className="p-2 font-semibold text-right tabular-nums">{fmtCzk(apt.debt_total)}</td>
          </tr>
        </tfoot>
      </table>

      <div className="border border-line-strong rounded-md p-4 grid grid-cols-2 gap-y-1 gap-x-6">
        <span className="text-fg-2">Částka k úhradě</span>
        <span className="font-semibold tabular-nums">{fmtCzk(apt.debt_total)} Kč</span>
        <span className="text-fg-2">Účet SVJ</span>
        <span className="font-mono font-semibold">{svj?.bank_account || '–'}</span>
        <span className="text-fg-2">Variabilní symbol</span>
        <span className="font-mono font-semibold">{apt.variable_symbol || '–'}</span>
        <span className="text-fg-2">Uhraďte nejpozději do</span>
        <span className="font-semibold">{fmtDate(deadline)}</span>
      </div>

      <p>
        Žádáme Vás o úhradu dlužné částky v uvedené lhůtě. Pokud jste platbu mezitím uhradil(a),
        považujte prosím tuto upomínku za bezpředmětnou. V případě nejasností nás neváhejte kontaktovat.
      </p>

      <div className="pt-10 flex justify-end">
        <div className="text-center min-w-[220px]">
          <div className="border-t border-fg pt-1 font-semibold">{svj?.chairman_name || '……………………'}</div>
          <div className="text-fg-2 text-xs">{chairRole(svj)}</div>
          {(svj?.chairman_phone || svj?.chairman_email) && (
            <div className="text-fg-3 text-2xs">{[svj?.chairman_phone, svj?.chairman_email].filter(Boolean).join(' · ')}</div>
          )}
        </div>
      </div>
    </div>
  );
}
