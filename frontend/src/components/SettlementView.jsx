import { chairRole, chairRoleBy } from '../lib/statutory';
import React, { useState } from 'react';
import Overlay from '../design/Overlay';
import { Printer, Info, Mail, FileDown, QrCode, CalendarCheck, Trash2 } from 'lucide-react';
import { getSettlement, getQrSettlement, saveSettlementDelivery, deleteSettlementDelivery } from '../api';
import { useApi, invalidate } from '../lib/useApi';
import { canSavePdf, savePagePdf, openMailto } from '../lib/desktop';
import Modal from './Modal';
import { QrImage, QrPaymentModal } from './QrPayment';
import { toast } from '../ui/toast';
import { confirm } from '../ui/ConfirmDialog';
import PageHeader from '../design/PageHeader';
import StatRow from '../design/StatRow';
import UnitPlate from '../design/UnitPlate';
import { fmtNum as fmt } from '../lib/format';
import YearSwitch from '../design/YearSwitch';

const fmtDate = (iso) => {
  if (!iso) return '';
  const [y, m, d] = iso.split('-');
  return `${Number(d)}. ${Number(m)}. ${y}`;
};

// Výsledek vyúčtování bytu (result_status z backendu; starší odpověď bez něj → dle znaménka)
function statusOf(s) {
  if (s.result_status) return s.result_status;
  if (Math.abs(s.balance) < 0.005) return 'settled';
  return s.balance > 0 ? 'carry_over' : 'deficit';
}

// Stavy výsledku – barevný text bez podbarvení (přeplatek, převod, nedoplatek, vyrovnáno)
const STATUS_STYLE = {
  refund: { cls: 'text-ok' },
  carry_over: { cls: 'text-accent' },
  deficit: { cls: 'text-bad' },
  settled: { cls: 'text-fg-2' },
};

function statusShort(status, year) {
  switch (status) {
    case 'refund': return 'k vrácení';
    case 'carry_over': return `převod do ${year + 1}`;
    case 'deficit': return 'nedoplatek';
    default: return 'vyrovnáno';
  }
}

// Způsoby doručení vyúčtování (backend: settlement_deliveries.method)
const DELIVERY_METHODS = [
  { id: 'osobne', label: 'Osobně (převzetí s podpisem)', short: 'osobně' },
  { id: 'email', label: 'E-mailem', short: 'e-mailem' },
  { id: 'posta', label: 'Poštou (doporučeně)', short: 'poštou' },
  { id: 'datova_schranka', label: 'Datovou schránkou', short: 'datovou schránkou' },
];
const methodShort = (id) => DELIVERY_METHODS.find((m) => m.id === id)?.short || id;
const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};

/** Text e-mailu se shrnutím vyúčtování bytu (předmět + tělo pro mailto:). */
function buildSettlementEmail(s, { year, svj, periodFrom }) {
  const st = statusOf(s);
  const due = s.refund_due_date ? fmtDate(s.refund_due_date) : '';
  const lines = [
    'Dobrý den,',
    '',
    `zasílám vyúčtování nákladů na služby spojené s užíváním bytu č. ${s.unit_number} za období ${periodFrom} – 31. 12. ${year}.`,
    '',
    `Skutečné náklady na služby: ${fmt(s.actual_services_cost)} Kč`,
    `Zaplacené zálohy na služby: ${fmt(s.advances.paid_services)} Kč`,
  ];
  if (Math.abs(s.carried_over_from_previous || 0) > 0.004) {
    lines.push(`Převod výsledku z roku ${year - 1}: ${fmt(s.carried_over_from_previous)} Kč`);
  }
  if (st === 'refund') {
    lines.push(`Výsledek: PŘEPLATEK ${fmt(s.balance)} Kč`, '');
    lines.push(s.refund_account
      ? `Přeplatek Vám vrátíme do ${due} na účet ${s.refund_account}.`
      : `Přeplatek Vám vrátíme do ${due}. Prosím o sdělení čísla účtu, na který jej máme poslat.`);
  } else if (st === 'deficit') {
    lines.push(`Výsledek: NEDOPLATEK ${fmt(-s.balance)} Kč`, '');
    lines.push(`Nedoplatek prosím uhraďte do ${due} na účet SVJ ${svj?.bank_account || '(doplňte)'}, variabilní symbol ${s.variable_symbol || '(doplňte)'}.`);
    lines.push('Na vyúčtování v příloze je QR kód pro platbu.');
  } else if (st === 'carry_over') {
    lines.push(`Výsledek: PŘEPLATEK ${fmt(s.balance)} Kč – převádí se do roku ${year + 1}.`);
  } else {
    lines.push('Výsledek: vyrovnáno (bez přeplatku i nedoplatku).');
  }
  lines.push(
    '',
    'Lhůta pro vrácení přeplatku / úhradu nedoplatku jsou 4 měsíce od doručení vyúčtování (zákon č. 67/2013 Sb.).',
    'Případné námitky můžete uplatnit písemně do 30 dnů od doručení.',
    '',
    'Vyúčtování v PDF je v příloze.',
    '',
    'S pozdravem',
    svj?.chairman_name || 'předseda SVJ',
    svj?.name || '',
  );
  return {
    subject: `Vyúčtování služeb za rok ${year} – byt č. ${s.unit_number}`,
    body: lines.join('\n'),
  };
}

/** QR k úhradě nedoplatku na tiskové sestavě (načítá se z backendu). */
function SettlementQr({ year, aptId, deliveryDate }) {
  const { data: qr, error } = useApi(
    `settlement/qr/${year}/${aptId}/${deliveryDate || 'default'}`,
    () => getQrSettlement(year, aptId, deliveryDate),
    [year, aptId, deliveryDate],
  );
  if (error) {
    return <p className="no-print text-2xs text-warn">QR platbu nelze vytvořit: {error.message}</p>;
  }
  if (!qr) return null;
  return (
    <div className="flex items-center gap-4 p-3 rounded-md border border-line-strong">
      <QrImage svg={qr.svg} size={112} />
      <div className="text-2xs text-fg-2 space-y-0.5">
        <div className="font-semibold text-fg text-xs">QR Platba – úhrada nedoplatku</div>
        <div>Naskenujte kód v mobilním bankovnictví, platba se předvyplní.</div>
        <div>Účet SVJ: <span className="font-mono">{qr.account}</span> · VS: <span className="font-mono">{qr.vs || '—'}</span></div>
        <div>Částka: <span className="font-semibold text-fg">{fmt(qr.amount)} Kč</span>{qr.due_date ? <> · splatnost {fmtDate(qr.due_date)}</> : null}</div>
      </div>
    </div>
  );
}

/** Zaznamenání doručení vyúčtování bytu (datum + způsob). */
function DeliveryModal({ year, settlement, onClose }) {
  const existing = settlement.delivery;
  const [form, setForm] = useState({
    delivered_date: existing?.delivered_date || todayIso(),
    method: existing?.method || 'osobne',
    note: existing?.note || '',
  });
  const [saving, setSaving] = useState(false);

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      await saveSettlementDelivery({ apartment_id: settlement.apartment_id, year, ...form });
      invalidate('settlement');
      toast.success(`Doručení vyúčtování bytu č. ${settlement.unit_number} uloženo`);
      onClose();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    const ok = await confirm({
      title: 'Smazat záznam o doručení',
      message: `Záznam o doručení vyúčtování bytu č. ${settlement.unit_number} za rok ${year} bude smazán. Lhůta se pak počítá z výchozího data.`,
      confirmLabel: 'Smazat záznam',
      danger: true,
    });
    if (!ok) return;
    try {
      await deleteSettlementDelivery(existing.id);
      invalidate('settlement');
      toast.success('Záznam o doručení smazán');
      onClose();
    } catch (err) {
      toast.error(err.message);
    }
  };

  const inputCls = 'w-full px-2.5 py-1.5 border border-line-strong rounded-md text-sm bg-surface text-fg';
  return (
    <Modal
      title={`Doručení vyúčtování – byt č. ${settlement.unit_number}`}
      subtitle={`${settlement.owner_name} · rok ${year}`}
      onClose={onClose}
    >
      <form onSubmit={save} className="space-y-3">
        <label className="block">
          <span className="label">Datum doručení</span>
          <input type="date" required value={form.delivered_date}
            onChange={(e) => setForm({ ...form, delivered_date: e.target.value })} className={inputCls} />
        </label>
        <label className="block">
          <span className="label">Způsob doručení</span>
          <select value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value })} className={inputCls}>
            {DELIVERY_METHODS.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
          </select>
        </label>
        <label className="block">
          <span className="label">Poznámka (nepovinné)</span>
          <input type="text" value={form.note} placeholder="např. převzal osobně, podací číslo zásilky…"
            onChange={(e) => setForm({ ...form, note: e.target.value })} className={inputCls} />
        </label>
        <p className="text-2xs text-fg-3">
          Od data doručení běží lhůta 4 měsíce pro vrácení přeplatku / úhradu nedoplatku (zákon č. 67/2013 Sb.).
          U e-mailu zadejte den, kdy vlastník e-mail převzal (např. potvrdil přijetí).
        </p>
        <div className="flex justify-between gap-2 pt-3 border-t border-line">
          <div>
            {existing && (
              <button type="button" onClick={remove} className="btn btn-danger">
                <Trash2 /> Smazat záznam
              </button>
            )}
          </div>
          <div className="flex gap-2">
            <button type="button" onClick={onClose} className="btn">Zrušit</button>
            <button type="submit" disabled={saving} className="btn btn-primary">Uložit doručení</button>
          </div>
        </div>
      </form>
    </Modal>
  );
}

/** Příprava e-mailu vlastníkovi (mailto:) + návod na přiložení PDF. */
function EmailModal({ settlement, year, svj, periodFrom, onClose, onOpenSheet }) {
  const mail = buildSettlementEmail(settlement, { year, svj, periodFrom });
  const to = settlement.owner_email || '';
  const crlf = (t) => t.replace(/\n/g, '\r\n');
  const href = `mailto:${encodeURIComponent(to).replace(/%40/g, '@')}?subject=${encodeURIComponent(mail.subject)}&body=${encodeURIComponent(crlf(mail.body))}`;
  const pdfName = `vyuctovani-${year}-byt-${settlement.unit_number}.pdf`;

  const open = async () => {
    try {
      await openMailto(href);
    } catch (err) {
      toast.error(`E-mail se nepodařilo otevřít: ${err.message}`);
    }
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(`${mail.subject}\n\n${mail.body}`);
      toast.success('Text e-mailu zkopírován do schránky');
    } catch {
      toast.error('Kopírování se nepodařilo');
    }
  };

  return (
    <Modal
      title={`E-mail s vyúčtováním – byt č. ${settlement.unit_number}`}
      subtitle={to ? `Pro: ${settlement.owner_name} <${to}>` : `${settlement.owner_name} – e-mail vlastníka není vyplněný (doplňte ho v Bytech)`}
      onClose={onClose}
      maxWidth="max-w-2xl"
    >
      <div className="space-y-3 text-xs">
        <div>
          <span className="label">Předmět</span>
          <div className="mt-0.5 font-medium text-fg">{mail.subject}</div>
        </div>
        <div>
          <span className="label">Text</span>
          <pre className="mt-0.5 p-3 rounded-md border border-line bg-surface-2 text-fg-2 whitespace-pre-wrap font-sans text-xs max-h-64 overflow-y-auto">{mail.body}</pre>
        </div>
        <div className="p-3 rounded-md border border-line text-fg-2 space-y-1">
          <div className="font-semibold text-fg">Jak přiložit PDF</div>
          {canSavePdf() ? (
            <p>Klikněte na <strong>Otevřít sestavu</strong> a v ní na <strong>Uložit PDF</strong> (navrhne název {pdfName}). Uložený soubor přiložte k e-mailu.</p>
          ) : (
            <p>Klikněte na <strong>Otevřít sestavu</strong> → <strong>Vytisknout</strong>, jako tiskárnu zvolte <strong>Microsoft Print to PDF</strong> a uložte např. jako {pdfName}. Soubor pak přiložte k e-mailu.</p>
          )}
          <p className="text-fg-3">Odkaz mailto: neumí přílohu vložit sám – PDF je potřeba přiložit ručně. Po odeslání zaznamenejte doručení, od něj se počítá lhůta 4 měsíců.</p>
        </div>
      </div>
      <div className="flex flex-wrap justify-end gap-2 pt-4 mt-4 border-t border-line">
        <button onClick={copy} className="btn">Kopírovat text</button>
        <button onClick={onOpenSheet} className="btn"><Printer /> Otevřít sestavu</button>
        <button onClick={open} className="btn btn-primary" title={to ? undefined : 'Adresu příjemce doplníte v poštovním programu'}>
          <Mail /> Otevřít v poště
        </button>
      </div>
    </Modal>
  );
}

const KEY_LABEL = {
  area_sqm: 'Dle podlahové plochy (m²)',
  share: 'Dle spoluvlastnického podílu',
  persons: 'Dle osoboměsíců',
  equal: 'Rovným dílem',
  repair_fund: 'Z fondu oprav (nerozúčtovává se)',
};

export default function SettlementView({ currentYear }) {
  const [year, setYear] = useState(currentYear);
  const [deliveryDate, setDeliveryDate] = useState('');
  const [printModalApt, setPrintModalApt] = useState(null); // 'all' nebo objekt bytu
  const [deliveryModal, setDeliveryModal] = useState(null); // vyúčtování bytu
  const [emailModal, setEmailModal] = useState(null); // vyúčtování bytu
  const [qrModal, setQrModal] = useState(null); // vyúčtování bytu s nedoplatkem
  const [savingPdf, setSavingPdf] = useState(false);

  const { data: loaded, loading, error: loadError } = useApi(
    `settlement/${year}/${deliveryDate || 'default'}`,
    () => getSettlement(year, deliveryDate),
    [year, deliveryDate],
    { keepPreviousData: true }
  );
  const data = loaded ?? null;
  const error = loadError ? loadError.message : null;

  const handlePrint = () => {
    window.print();
  };

  const handleSavePdf = async () => {
    const name = printModalApt === 'all'
      ? `vyuctovani-${year}-vsechny-byty.pdf`
      : `vyuctovani-${year}-byt-${printModalApt.unit_number}.pdf`;
    setSavingPdf(true);
    try {
      const path = await savePagePdf(name);
      if (path) toast.success(`PDF uloženo: ${path}`);
    } catch (err) {
      toast.error(`PDF se nepodařilo uložit: ${err.message}`);
    } finally {
      setSavingPdf(false);
    }
  };

  if (loading && !data) {
    return <div className="p-8 text-center text-fg-3">Počítám roční vyúčtování...</div>;
  }

  if (error) {
    return (
      <div className="p-6 bg-bad-soft border border-bad/30 rounded-md text-bad">
        <p className="font-semibold">Chyba při výpočtu vyúčtování:</p>
        <p className="text-sm">{error}</p>
      </div>
    );
  }

  const { svj, summary, categories, settlements } = data;
  const mode = data.surplus_handling || 'refund';
  const resolutionRef = data.surplus_resolution_ref || '';

  const sumBy = (status) => settlements
    .filter((s) => statusOf(s) === status)
    .reduce((acc, s) => acc + Math.abs(s.balance), 0);
  const totalRefund = summary.total_refund ?? sumBy('refund');
  const totalCarry = summary.total_carry_over ?? sumBy('carry_over');
  const totalDeficit = summary.total_deficit ?? sumBy('deficit');
  const totalServicesPaid = summary.total_services_paid ?? settlements.reduce((acc, s) => acc + s.advances.paid_services, 0);
  const coveredByContrib = summary.total_services_covered_by_contributions || 0;

  // Zúčtovací období: v roce zahájení od data zahájení, jinak celý rok
  const isStartYear = data.operations_start_year ? data.operations_start_year === year : data.operations_start_month > 1;
  const periodFrom = isStartYear && data.operations_start_date ? fmtDate(data.operations_start_date) : `1. 1. ${year}`;

  return (
    <div className="space-y-6">
      {/* Obvyklé zobrazení na obrazovce (prohlížeč) */}
      <div className="no-print space-y-6">
        {/* Hlavička + souhrn roku */}
        <div>
          <PageHeader
            title="Roční vyúčtování"
            meta={`Náklady na služby rozdělené mezi byty`}
            actions={
              <>
                <YearSwitch year={year} onChange={setYear} />
                <label
                  className="inline-flex items-center gap-2"
                  title="Datum doručení pro byty bez záznamu o doručení. Lhůta pro vrácení přeplatku / úhradu nedoplatku = 4 měsíce od doručení vyúčtování."
                >
                  <span className="label">Výchozí doručení</span>
                  <input
                    type="date"
                    value={deliveryDate}
                    onChange={(e) => setDeliveryDate(e.target.value)}
                    className="px-2.5 h-9 border border-line-strong rounded-md text-ui bg-surface text-fg"
                  />
                </label>
                <button onClick={() => setPrintModalApt('all')} className="btn btn-primary">
                  <Printer className="w-4 h-4" /> Tisk pro všechny byty (PDF)
                </button>
              </>
            }
          />
          <StatRow
            items={[
              { label: 'Rozúčtované služby', value: `${fmt(summary.total_services_expenses)} Kč`, note: 'elektřina, voda, údržba, provoz' },
              {
                label: 'Zálohy na služby',
                value: `${fmt(totalServicesPaid)} Kč`,
                note: coveredByContrib > 0 ? `z toho ${fmt(coveredByContrib)} Kč z jednotného příspěvku` : 'od všech jednotek',
                title: coveredByContrib > 0 ? `z toho ${fmt(coveredByContrib)} Kč hrazeno z jednotného příspěvku` : undefined,
              },
              mode === 'carry_over'
                ? { label: `Převod do roku ${year + 1}`, value: `${fmt(totalCarry)} Kč`, tone: totalCarry > 0 ? 'accent' : undefined, note: 'přeplatky převedené' }
                : { label: 'Přeplatky k vrácení', value: `${fmt(totalRefund)} Kč`, tone: totalRefund > 0 ? 'ok' : undefined, note: 'vrátit vlastníkům' },
              { label: 'Nedoplatky k úhradě', value: `${fmt(totalDeficit)} Kč`, tone: totalDeficit > 0 ? 'bad' : undefined, note: 'uhradí vlastníci' },
              {
                label: 'Fond oprav (konec roku)',
                value: `${fmt(summary.current_repair_fund_balance)} Kč`,
                note: `počátek ${fmt(summary.initial_repair_fund)} · +${fmt(summary.total_repair_fund_income)} · −${fmt(summary.total_repair_fund_expenses)}`,
                title: `Počátek ${fmt(summary.initial_repair_fund)} Kč · příspěvky +${fmt(summary.total_repair_fund_income)} Kč · výdaje −${fmt(summary.total_repair_fund_expenses)} Kč`,
              },
            ]}
          />
          <div className="mt-3">
            {/* Režim přeplatků */}
            <div className="py-2 text-xs text-fg-2 flex items-start gap-2">
              <Info className="w-4 h-4 text-fg-3 shrink-0 mt-0.5" />
              {mode === 'carry_over' ? (
                <span>
                  Přeplatky ze služeb se <strong className="text-fg">převádějí do roku {year + 1}</strong>
                  {resolutionRef ? <> dle {resolutionRef}.</> : <> – <span className="text-warn font-semibold">chybí odkaz na usnesení / dohodu (Nastavení SVJ).</span></>}
                </span>
              ) : (
                <span>
                  Přeplatky ze služeb se <strong className="text-fg">vracejí vlastníkům</strong> do 4 měsíců od doručení vyúčtování
                  {data.refund_due_date ? <> (nejpozději {fmtDate(data.refund_due_date)})</> : null}; nedoplatky jsou splatné ve stejné lhůtě.
                  Režim lze změnit v Nastavení SVJ.
                </span>
              )}
            </div>

            {/* Stav doručení vyúčtování za rok */}
            {(() => {
              const delivered = settlements.filter((s) => s.delivery);
              const missing = settlements.filter((s) => !s.delivery);
              const allDone = settlements.length > 0 && missing.length === 0;
              return (
                <div className="pb-2 text-xs text-fg-2 flex flex-wrap items-center gap-x-4 gap-y-1">
                  <span className="flex items-center gap-2">
                    <CalendarCheck className="w-4 h-4 text-fg-3" />
                    Doručení vyúčtování za rok {year}:
                    <strong className={allDone ? 'text-ok' : 'text-fg'}>{delivered.length} z {settlements.length} bytů</strong>
                  </span>
                  {missing.length > 0 && (
                    <span className="text-fg-3">
                      Nedoručeno: {missing.map((s) => `byt č. ${s.unit_number}`).join(', ')}
                      {' '}– lhůta se u nich počítá {deliveryDate ? `od ${fmtDate(deliveryDate)}` : `od výchozího 30. 4. ${year + 1}`}.
                    </span>
                  )}
                </div>
              );
            })()}

          </div>
        </div>

        {/* Tabulka vyúčtování bytů */}
        <div className="panel overflow-hidden">
          <div className="px-5 py-4 border-b border-line">
            <h2 className="text-base font-semibold text-fg">Výsledek po bytech</h2>
            <p className="text-xs text-fg-3">Skutečné náklady bytu proti zaplaceným zálohám na služby</p>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-line bg-surface-2 text-fg-2 font-semibold">
                  <th className="py-3 px-3">Byt a vlastník</th>
                  <th className="py-3 px-2 text-center">Plocha / podíl</th>
                  <th className="py-3 px-2 text-center">Osoboměsíce</th>
                  <th className="py-3 px-3 text-right">Zálohy na služby</th>
                  <th className="py-3 px-3 text-right">Skutečné náklady</th>
                  <th className="py-3 px-3 text-right">Výsledek</th>
                  <th className="py-3 px-3">Doručení</th>
                  <th className="py-3 px-3"><span className="sr-only">List, e-mail a QR</span></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {settlements.map((s) => {
                  const st = statusOf(s);
                  const style = STATUS_STYLE[st];
                  const covered = s.advances.services_covered_by_contributions || 0;
                  return (
                    <tr key={s.apartment_id} className="hover:bg-surface-2 transition-colors">
                      <td className="py-3 px-3">
                        <div className="flex items-center gap-3">
                          <UnitPlate n={s.unit_number} />
                          <span className="font-semibold text-fg text-ui">{s.owner_name}</span>
                        </div>
                      </td>
                      <td className="py-3 px-2 text-center text-fg-2">
                        <div>{s.area_sqm} m²</div>
                        <div className="text-2xs text-fg-3">{s.share_percent} %</div>
                      </td>
                      <td className="py-3 px-2 text-center text-fg-2">
                        <div title={s.person_months_source === 'persons_count' ? `${s.persons_count} os. × měsíce` : 'dle evidence osob'}>{s.person_months ?? '–'}</div>

                      </td>
                      <td className="py-3 px-3 text-right text-fg-2">
                        <div className="font-medium">{fmt(s.advances.paid_services)} Kč</div>
                        {covered > 0 && <div className="text-2xs text-fg-3">z příspěvku {fmt(covered)} Kč</div>}
                      </td>
                      <td className="py-3 px-3 text-right font-medium text-fg-2">{fmt(s.actual_services_cost)} Kč</td>
                      <td className="py-3 px-3 text-right whitespace-nowrap">
                        <span className={`whitespace-nowrap font-medium tabular-nums ${style.cls}`} title={s.result_label}>
                          {s.balance > 0 ? '+' : ''}{fmt(s.balance)} Kč ({statusShort(st, year)})
                        </span>
                        {st === 'refund' && s.refund_due_date && (
                          <div className="text-2xs text-fg-3 mt-0.5">do {fmtDate(s.refund_due_date)}{s.refund_account ? ` na ${s.refund_account}` : ' – chybí účet vlastníka'}</div>
                        )}
                        {st === 'deficit' && s.refund_due_date && (
                          <div className="text-2xs text-fg-3 mt-0.5">splatný do {fmtDate(s.refund_due_date)}</div>
                        )}
                        {st === 'deficit' && (s.deficit_paid || 0) > 0.004 && (
                          <div className="text-2xs text-fg-3 mt-0.5">
                            uhrazeno {fmt(s.deficit_paid)} Kč{s.deficit_outstanding > 0.004 ? `, zbývá ${fmt(s.deficit_outstanding)} Kč` : ''}
                          </div>
                        )}
                        {Math.abs(s.carried_over_from_previous || 0) > 0.004 && (
                          <div className="text-2xs text-fg-3 mt-0.5">vč. převodu z {year - 1}: {fmt(s.carried_over_from_previous)} Kč</div>
                        )}
                      </td>
                      <td className="py-3 px-3">
                        {s.delivery ? (
                          <button onClick={() => setDeliveryModal(s)} className="text-left hover:underline" title={s.delivery.note || 'Upravit záznam o doručení'}>
                            <div className="font-medium text-ok whitespace-nowrap">{fmtDate(s.delivery.delivered_date)}</div>
                            <div className="text-2xs text-fg-3">{methodShort(s.delivery.method)}</div>
                          </button>
                        ) : (
                          <button onClick={() => setDeliveryModal(s)} className="btn btn-sm">
                            <CalendarCheck className="w-3.5 h-3.5" /> Zaznamenat
                          </button>
                        )}
                      </td>
                      <td className="py-3 px-3">
                        <div className="flex justify-end gap-1">
                          <button onClick={() => setPrintModalApt(s)} className="btn btn-sm" title="Zobrazit a vytisknout list vyúčtování">
                            <Printer className="w-3.5 h-3.5" /> List
                          </button>
                          <button onClick={() => setEmailModal(s)} className="btn btn-sm btn-icon" title="Připravit e-mail vlastníkovi se shrnutím vyúčtování" aria-label="E-mail">
                            <Mail className="w-3.5 h-3.5" />
                          </button>
                          {st === 'deficit' && s.deficit_outstanding > 0.004 && (
                            <button onClick={() => setQrModal(s)} className="btn btn-sm btn-icon" title="QR k úhradě nedoplatku" aria-label="QR platba">
                              <QrCode className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>

        {/* Rozpis nákladů domu za rok */}
        <div className="panel p-6">
          <h2 className="text-base font-semibold text-fg mb-1">Z čeho se vyúčtování skládá</h2>
          <p className="text-xs text-fg-3 mb-4">Všechny výdaje roku a způsob, jakým se dělí mezi byty</p>

          <div className="space-y-4">
            {categories.map((cat) => (
              <div key={cat.category} className="border border-line rounded-md p-4">
                <div className="flex justify-between items-center mb-2 pb-2 border-b border-line">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-fg text-sm">{cat.category_name}</span>
                    <span className="text-2xs text-fg-2 bg-surface-2 px-2 py-0.5 rounded-md">
                      Klíč: {KEY_LABEL[cat.allocation_key] || KEY_LABEL.area_sqm}
                    </span>
                  </div>
                  <div className="font-semibold text-fg text-sm">{fmt(cat.total_amount)} Kč</div>
                </div>

                <div className="space-y-1">
                  {cat.items.map((item) => (
                    <div key={item.id} className="flex justify-between text-xs text-fg-2">
                      <span>{fmtDate(item.date)} · {item.description} {item.supplier ? `(${item.supplier})` : ''}</span>
                      <span className="font-medium text-fg">{fmt(item.amount)} Kč</span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* TISKOVÝ NÁHLED / MODAL (TISKOVÉ SESTAVY PRO BYTY) – vždy bílý papír A4 */}
      {printModalApt && (
        <Overlay onClose={() => setPrintModalApt(null)} label="Tisk vyúčtování" className="p-4 sm:p-6 print:p-0 print:bg-surface print:static">
          <div className="paper max-w-4xl mx-auto bg-surface rounded-md print:shadow-none print:border-none p-6 sm:p-8 space-y-6">
            <div className="no-print flex justify-between items-center pb-4 border-b border-line">
              <div className="flex items-center gap-2">
                <Printer className="w-5 h-5 text-fg-2" />
                <span className="font-semibold text-fg">
                  {printModalApt === 'all' ? 'Tisk vyúčtování pro všechny byty' : `Vyúčtování: Byt č. ${printModalApt.unit_number}`}
                </span>
              </div>
              <div className="flex gap-2">
                {canSavePdf() && (
                  <button onClick={handleSavePdf} disabled={savingPdf} className="btn">
                    <FileDown className="w-4 h-4" /> {savingPdf ? 'Ukládám PDF…' : 'Uložit PDF'}
                  </button>
                )}
                <button onClick={handlePrint} className="btn btn-primary">
                  <Printer className="w-4 h-4" /> {canSavePdf() ? 'Vytisknout' : 'Vytisknout / Uložit do PDF'}
                </button>
                <button onClick={() => setPrintModalApt(null)} className="btn">Zavřít</button>
              </div>
            </div>

            {(printModalApt === 'all' ? settlements : [printModalApt]).map((aptSettlement) => {
              const st = statusOf(aptSettlement);
              const covered = aptSettlement.advances.services_covered_by_contributions || 0;
              const advancesOnly = aptSettlement.advances.paid_services_advances ?? aptSettlement.advances.paid_services;
              const carried = aptSettlement.carried_over_from_previous || 0;
              let resultTitle;
              let resultText;
              if (st === 'refund') {
                resultTitle = 'PŘEPLATEK K VRÁCENÍ';
                resultText = `Přeplatek bude vrácen do ${fmtDate(aptSettlement.refund_due_date)} (do 4 měsíců od doručení vyúčtování dle zákona č. 67/2013 Sb.) na účet ${aptSettlement.refund_account || 'vlastníka – prosíme o sdělení čísla účtu předsedovi SVJ'}.`;
              } else if (st === 'carry_over') {
                resultTitle = `PŘEPLATEK – PŘEVOD DO ROKU ${year + 1}`;
                resultText = `Přeplatek se ${resolutionRef ? `dle ${resolutionRef} ` : ''}převádí do roku ${year + 1} a bude zohledněn ve vyúčtování za rok ${year + 1}.`;
              } else if (st === 'deficit') {
                resultTitle = 'VÝSLEDNÝ NEDOPLATEK (K ÚHRADĚ)';
                resultText = `Nedoplatek uhraďte na bankovní účet SVJ ${svj?.bank_account || ''}${aptSettlement.refund_due_date ? ` do ${fmtDate(aptSettlement.refund_due_date)}` : ''} (do 4 měsíců od doručení vyúčtování).`;
              } else {
                resultTitle = 'VYROVNÁNO';
                resultText = 'Uhrazené zálohy přesně pokryly skutečné náklady – nevzniká přeplatek ani nedoplatek.';
              }
              return (
                <div
                  key={aptSettlement.apartment_id}
                  className="print-page-break print-compact border border-line-strong rounded-md p-8 bg-surface text-fg space-y-6 text-xs print:border-none print:p-0"
                >
                  {/* 1. Hlavička SVJ */}
                  <div className="flex justify-between items-start border-b-2 border-fg pb-4">
                    <div>
                      <h2 className="text-base font-semibold text-fg">{svj?.name || 'Společenství vlastníků jednotek'}</h2>
                      <p className="text-fg-2 mt-1">{svj?.address}</p>
                      <p className="text-fg-2">IČO: <span className="font-mono font-medium">{svj?.ico || '-'}</span> • Účet SVJ: <span className="font-mono font-semibold text-fg">{svj?.bank_account || '-'}</span></p>
                      <p className="text-fg-3">Zastoupené {chairRoleBy(svj)}: {svj?.chairman_name || '-'}</p>
                    </div>
                    <div className="text-right">
                      <div className="inline-block border border-line-strong px-3 py-1.5 rounded-md text-fg font-semibold text-sm">
                        ROK {year}
                      </div>
                      <p className="text-fg-3 mt-1 text-2xs">Vyhotoveno: {new Date().toLocaleDateString('cs-CZ')}</p>
                    </div>
                  </div>

                  {/* 2. Titul vyúčtování */}
                  <div className="text-center py-2 border border-line-strong rounded-md">
                    <h1 className="text-base font-semibold text-fg">
                      VYÚČTOVÁNÍ NÁKLADŮ NA SLUŽBY SPOJENÉ S UŽÍVÁNÍM BYTU
                    </h1>
                    <p className="text-fg-3 text-2xs">
                      za zúčtovací období od {periodFrom} do 31. 12. {year}
                      {isStartYear && data?.active_months_count ? ` (${data.active_months_count} aktivních měsíců)` : ''}
                    </p>
                  </div>

                  {/* 3. Identifikace jednotky a vlastníka */}
                  <div className="grid grid-cols-2 gap-4 p-4 rounded-md border border-line-strong">
                    <div>
                      <span className="text-3xs font-semibold text-fg-3">Příjemce vyúčtování / Vlastník:</span>
                      <div className="font-semibold text-fg text-sm mt-0.5">{aptSettlement.owner_name}</div>
                      {aptSettlement.owner_phone && <div className="text-fg-2">Telefon: {aptSettlement.owner_phone}</div>}
                      {aptSettlement.owner_email && <div className="text-fg-2">E-mail: {aptSettlement.owner_email}</div>}
                      <div className="text-fg-2 mt-1 font-medium">
                        Evidovaný bankovní účet vlastníka: <span className="font-mono">{aptSettlement.owner_bank_account || 'Neuveden'}</span>
                      </div>
                    </div>
                    <div className="text-right">
                      <span className="text-3xs font-semibold text-fg-3">Identifikace jednotky:</span>
                      <div className="font-semibold text-fg text-sm mt-0.5">Bytová jednotka č. {aptSettlement.unit_number}</div>
                      <div className="text-fg-2">{aptSettlement.designation}</div>
                      <div className="text-fg-2 mt-1">
                        Podlahová plocha: <span className="font-semibold">{aptSettlement.area_sqm} m²</span> (podíl <span className="font-semibold">{aptSettlement.share_percent} %</span>)
                      </div>
                      <div className="text-fg-2">
                        Osoboměsíce za období: <span className="font-semibold">{aptSettlement.person_months ?? '-'}</span>
                        {aptSettlement.person_months_source === 'persons_count' && <> ({aptSettlement.persons_count} os. × aktivní měsíce)</>}
                      </div>
                    </div>
                  </div>

                  {/* 4. Rozpis skutečných nákladů jednotky */}
                  <div>
                    <h3 className="font-semibold text-fg text-xs mb-2">1. Rozúčtování skutečných nákladů na služby:</h3>
                    <table className="w-full text-left border border-line-strong border-collapse text-2xs">
                      <thead>
                        <tr className="border-b border-line-strong font-semibold text-fg-2">
                          <th className="p-2 border-r border-line-strong">Položka služby / Náklad</th>
                          <th className="p-2 border-r border-line-strong text-right">Celkem za dům</th>
                          <th className="p-2 border-r border-line-strong text-center">Způsob rozúčtování</th>
                          <th className="p-2 text-right">Podíl jednotky (Kč)</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-line">
                        {aptSettlement.allocated_items.map((item, itIdx) => (
                          <tr key={itIdx}>
                            <td className="p-2 border-r border-line-strong font-medium text-fg">{item.description}</td>
                            <td className="p-2 border-r border-line-strong text-right text-fg-2">{fmt(item.total_expense)} Kč</td>
                            <td className="p-2 border-r border-line-strong text-center text-fg-3">{item.formula}</td>
                            <td className="p-2 text-right font-semibold text-fg">{fmt(item.apt_share_amount)} Kč</td>
                          </tr>
                        ))}
                        <tr className="font-semibold border-t-2 border-line-strong">
                          <td colSpan="3" className="p-2 text-right border-r border-line-strong">
                            Celkem skutečné náklady na služby jednotky:
                          </td>
                          <td className="p-2 text-right text-fg">{fmt(aptSettlement.actual_services_cost)} Kč</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>

                  {/* 5. Rekapitulace plateb a výsledku */}
                  <div>
                    <h3 className="font-semibold text-fg text-xs mb-2">2. Finanční vyrovnání (zálohy vs. skutečnost):</h3>
                    <div className="border border-line-strong rounded-md p-4 space-y-2">
                      <div className="flex justify-between items-center py-1 border-b border-line">
                        <span className="text-fg-2">Zaplacené zálohy na služby v roce {year}:</span>
                        <span className="font-semibold text-fg">{fmt(advancesOnly)} Kč</span>
                      </div>
                      {covered > 0 && (
                        <div className="flex justify-between items-center py-1 border-b border-line">
                          <span className="text-fg-2">Hrazeno z jednotného měsíčního příspěvku (měsíce bez záloh na služby):</span>
                          <span className="font-semibold text-fg">{fmt(covered)} Kč</span>
                        </div>
                      )}
                      <div className="flex justify-between items-center py-1 border-b border-line">
                        <span className="text-fg-2">Skutečné náklady na služby za rok {year}:</span>
                        <span className="font-semibold text-fg">{fmt(aptSettlement.actual_services_cost)} Kč</span>
                      </div>
                      {Math.abs(carried) > 0.004 && (
                        <div className="flex justify-between items-center py-1 border-b border-line">
                          <span className="text-fg-2">Převod výsledku z roku {year - 1}:</span>
                          <span className="font-semibold text-fg">{carried > 0 ? '+' : ''}{fmt(carried)} Kč</span>
                        </div>
                      )}

                      <div className={`p-4 rounded-md border-2 flex justify-between items-center mt-3 ${
                        st === 'deficit' ? 'border-bad' : st === 'settled' ? 'border-line-strong' : 'border-ok'
                      }`}>
                        <div>
                          <div className="font-semibold text-sm">{resultTitle}</div>
                          <div className="text-2xs text-fg-2 mt-0.5">{resultText}</div>
                        </div>
                        <div className="text-xl font-semibold whitespace-nowrap pl-4">
                          {aptSettlement.balance > 0 ? '+' : ''}{fmt(aptSettlement.balance)} Kč
                        </div>
                      </div>
                      {st === 'deficit' && (
                        <SettlementQr year={year} aptId={aptSettlement.apartment_id} deliveryDate={deliveryDate} />
                      )}
                    </div>
                  </div>

                  {/* 6. Fond oprav (informativně) */}
                  <div className="p-3 rounded-md border border-line-strong text-2xs">
                    <span className="font-semibold text-fg">Informativní přehled – Fond oprav (dlouhodobá záloha na správu domu):</span>
                    <div className="flex justify-between text-fg-2 mt-1">
                      <span>Příspěvky jednotky do fondu oprav v roce {year}:</span>
                      <span className="font-semibold text-fg">{fmt(aptSettlement.advances.paid_repair_fund)} Kč</span>
                    </div>
                    <p className="text-fg-3 text-3xs mt-0.5">
                      * Příspěvky do fondu oprav se nerozúčtovávají a nevracejí; zůstávají jako zdroj domu pro budoucí opravy. Výsledek vyúčtování služeb do fondu oprav nevstupuje.
                    </p>
                  </div>

                  {/* 7. Poučení a podpisy */}
                  <div className="print-keep pt-4 border-t border-line-strong text-3xs text-fg-3 space-y-1">
                    <p>
                      <strong>Poučení:</strong> Vlastník jednotky má právo nahlédnout do podkladů pro vyúčtování a uplatnit případné námitky písemně u předsedy SVJ do 30 dnů ode dne doručení tohoto vyúčtování.
                    </p>

                    <div className="grid grid-cols-2 gap-8 pt-8 mt-4">
                      <div className="text-center">
                        <div className="border-b border-line-strong pb-12"></div>
                        <div className="pt-1.5 font-semibold text-fg">Za SVJ: {svj?.chairman_name || chairRole(svj)}</div>
                        <div className="text-3xs text-fg-3">Podpis předsedy SVJ</div>
                      </div>
                      <div className="text-center">
                        <div className="border-b border-line-strong pb-12"></div>
                        <div className="pt-1.5 font-semibold text-fg">Převzal(a): {aptSettlement.owner_name}</div>
                        <div className="text-3xs text-fg-3">Datum a podpis vlastníka jednotky</div>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </Overlay>
      )}

      {deliveryModal && (
        <DeliveryModal year={year} settlement={deliveryModal} onClose={() => setDeliveryModal(null)} />
      )}
      {emailModal && (
        <EmailModal
          settlement={emailModal}
          year={year}
          svj={svj}
          periodFrom={periodFrom}
          onClose={() => setEmailModal(null)}
          onOpenSheet={() => {
            setPrintModalApt(emailModal);
            setEmailModal(null);
          }}
        />
      )}
      {qrModal && (
        <QrPaymentModal
          title={`QR k úhradě nedoplatku – byt č. ${qrModal.unit_number}`}
          subtitle={`${qrModal.owner_name} · vyúčtování ${year}`}
          variants={[{ id: 'deficit', label: 'Nedoplatek', load: () => getQrSettlement(year, qrModal.apartment_id, deliveryDate) }]}
          fileName={`qr-nedoplatek-${year}-byt-${qrModal.unit_number}`}
          onClose={() => setQrModal(null)}
        />
      )}
    </div>
  );
}
