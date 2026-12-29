import React, { useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronRight, FileUp, Plus } from 'lucide-react';
import { getDashboard, quickPay, reimburseExpense } from '../api';
import BankImportModal from './BankImportModal';
import Modal from './Modal';
import { toast } from '../ui/toast';
import PageHeader from '../design/PageHeader';
import UnitPlate from '../design/UnitPlate';
import Notice from '../design/Notice';
import { useApi, invalidateFinance } from '../lib/useApi';
import { fmtCzk, fmtDate, fmtNum, plural } from '../lib/format';
import { ALL_SCREENS, resolveScreen } from '../navigation';

export default function Dashboard({ onNavigate, alerts = [] }) {
  const [reimburseModal, setReimburseModal] = useState(null);
  const [bankModalOpen, setBankModalOpen] = useState(false);
  const [reimburseDate, setReimburseDate] = useState(new Date().toISOString().split('T')[0]);
  const [reimburseNote, setReimburseNote] = useState('Převedeno z účtu SVJ');
  const [actionSuccess, setActionSuccess] = useState('');
  const [rfOpen, setRfOpen] = useState(false);
  const [todoOpen, setTodoOpen] = useState(false);

  const { data: loadedData, loading, error: loadError, reload } = useApi('dashboard', getDashboard);
  const data = loadedData ?? null;
  const error = loadError ? loadError.message : null;
  const loadData = () => reload().catch(() => {});

  // Po zápisu přenačíst nástěnku i navázaná finanční data
  const refreshAfterWrite = () => invalidateFinance();

  const handleQuickPay = async (aptId, unitNumber) => {
    if (!data) return;
    try {
      await quickPay({
        apartment_id: aptId,
        year: data.current_year,
        month: data.current_month,
        payment_date: new Date().toISOString().split('T')[0]
      });
      setActionSuccess(`Platba za byt č. ${unitNumber} je zapsaná.`);
      setTimeout(() => setActionSuccess(''), 4000);
      refreshAfterWrite();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const handleReimburseSubmit = async (e) => {
    e.preventDefault();
    if (!reimburseModal) return;
    try {
      await reimburseExpense(reimburseModal.id, {
        reimbursement_date: reimburseDate,
        reimbursement_note: reimburseNote
      });
      setReimburseModal(null);
      setActionSuccess(`Výdaj „${reimburseModal.description}“ byl označen jako proplacený předsedovi.`);
      setTimeout(() => setActionSuccess(''), 4000);
      refreshAfterWrite();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  if (loading && !data) {
    return <div className="py-16 text-center text-sm text-fg-3">Načítám přehled…</div>;
  }

  if (error) {
    return (
      <div className="panel p-6">
        <p className="font-semibold text-bad">Přehled se nepodařilo načíst</p>
        <p className="text-sm text-fg-2 mt-1">{error}</p>
        <button onClick={loadData} className="btn mt-3">Zkusit znovu</button>
      </div>
    );
  }

  const { svj, current_month_apartments, unreimbursed_expenses, unreimbursed_total, total_income_ytd, total_expenses_ytd, bank_balance, estimated_repair_fund, repair_fund_balance, repair_fund_breakdown, operations_start, current_month, current_year, inspections } = data;
  const monthNames = ["", "leden", "únor", "březen", "duben", "květen", "červen", "červenec", "srpen", "září", "říjen", "listopad", "prosinec"];

  const aptCount = current_month_apartments.length;
  const beforeStartCount = current_month_apartments.filter(a => a.status === 'before_start').length;
  const paidAptsCount = current_month_apartments.filter(a => a.status === 'paid' || a.status === 'ignored').length;
  const waitingCount = aptCount - paidAptsCount - beforeStartCount;
  const opsStartLabel = operations_start?.month && operations_start?.year
    ? `${monthNames[operations_start.month]} ${operations_start.year}`
    : null;

  const rfBalance = repair_fund_balance ?? estimated_repair_fund;
  const rf = repair_fund_breakdown;

  const STATUS = {
    paid: { cls: 'status-ok', label: 'Uhrazeno' },
    ignored: { cls: 'status-muted', label: 'Ignorováno' },
    before_start: { cls: 'status-muted', label: 'Před zahájením' },
    partial: { cls: 'status-warn', label: 'Částečně' },
    unpaid: { cls: 'status-bad', label: 'Nezaplaceno' },
  };

  const beforeStart = beforeStartCount === aptCount && aptCount > 0;
  const payable = aptCount - beforeStartCount;
  const flowMax = Math.max(total_income_ytd, total_expenses_ytd, 1);
  const missingInspections = inspections?.counts?.missing || 0;
  const todo = [
    ...alerts,
    ...(missingInspections > 0 ? [{
      id: 'inspections-missing',
      category: 'inspections',
      severity: 'warn',
      title: `${missingInspections} ${plural(missingInspections, 'revize nemá', 'revize nemají', 'revizí nemá')} zadané poslední provedení`,
      detail: 'Bez data aplikace nepozná, kdy vyprší',
      target: 'inspections',
    }] : []),
  ].sort((a, b) => (a.severity === 'bad' ? 0 : 1) - (b.severity === 'bad' ? 0 : 1));
  const visibleTodo = todoOpen ? todo : todo.slice(0, 5);

  return (
    <div className="space-y-6">
      {actionSuccess && <Notice kind="ok" onClose={() => setActionSuccess('')}>{actionSuccess}</Notice>}

      <PageHeader
        title={svj?.name || 'Společenství vlastníků jednotek'}
        meta={[svj?.address, svj?.ico && `IČO ${svj.ico}`].filter(Boolean).join(' · ')}
        actions={
          <>
            <button onClick={() => setBankModalOpen(true)} className="btn"><FileUp /> Import z banky</button>
            <button onClick={() => onNavigate('expenses', 'new-expense')} className="btn"><Plus /> Zadat výdaj</button>
            <button onClick={() => onNavigate('payments', 'new-payment')} className="btn btn-primary"><Plus /> Zapsat platbu</button>
          </>
        }
      />

      {aptCount === 0 && (
        <section className="panel p-5">
          <h2 className="text-base font-semibold mb-3">Začněte třemi kroky</h2>
          <ol className="list-decimal list-inside space-y-2 text-ui">
            <li><button type="button" className="link" onClick={() => onNavigate('settings')}>Vyplňte údaje SVJ</button> – název a adresu načte IČO z ARES, doplňte číslo účtu a statutární orgán.</li>
            <li><button type="button" className="link" onClick={() => onNavigate('apartments')}>Přidejte jednotky a vlastníky</button> – s plochou, podílem a variabilním symbolem.</li>
            <li><button type="button" className="link" onClick={() => onNavigate('payments')}>Nastavte měsíční předpisy</button> – pak můžete nahrát výpis z banky.</li>
          </ol>
        </section>
      )}

      {/* Peníze a platby měsíce */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-[1.25fr_1fr_1.1fr] gap-4">
        <button
          type="button"
          onClick={() => onNavigate('accounting')}
          title="Přejít na účetní závěrku (účet 221)"
          className="hero-panel text-left md:col-span-2 xl:col-span-1"
        >
          <span className="hero-label">Zůstatek na účtu</span>
          <span className="hero-value">{fmtCzk(bank_balance)} Kč</span>
          <span className="hero-label tabular-nums">{svj?.bank_account || 'Číslo účtu není zadané'}</span>
          <span className="hero-flow">
            {[['Příjmy', total_income_ytd], ['Náklady', total_expenses_ytd]].map(([label, value]) => (
              <React.Fragment key={label}>
                <span>{label} {current_year}</span>
                <span className="hero-bar"><span style={{ width: `${Math.max((value / flowMax) * 100, value > 0 ? 2 : 0)}%` }} /></span>
                <span className="text-right font-semibold tabular-nums">{fmtNum(Math.round(value))} Kč</span>
              </React.Fragment>
            ))}
          </span>
        </button>

        <section className="panel p-5 flex flex-col">
          <h2 className="label">Fond oprav</h2>
          <div className="text-[26px] leading-9 font-bold tracking-tight tabular-nums mt-0.5">{fmtCzk(rfBalance)} Kč</div>
          <div className="mt-auto pt-4 flex items-end justify-between gap-3">
            <div className="text-xs text-fg-3">
              {unreimbursed_total > 0
                ? <>Předsedovi zbývá proplatit <strong className="text-warn whitespace-nowrap">{fmtNum(unreimbursed_total)} Kč</strong></>
                : 'Výdaje předsedy jsou proplacené'}
            </div>
            {rf && (
              <button type="button" onClick={() => setRfOpen((o) => !o)} aria-expanded={rfOpen} className="btn btn-sm">
                {rfOpen ? 'Skrýt rozpad' : 'Rozpad'}
              </button>
            )}
          </div>
        </section>

        <section className="panel p-5 flex flex-col">
          <h2 className="label">Platby za {monthNames[current_month]}</h2>
          <div className="text-[26px] leading-9 font-bold tracking-tight tabular-nums mt-0.5">
            {beforeStart || aptCount === 0 ? '—' : `${paidAptsCount} z ${payable} bytů`}
          </div>
          <div className="mt-auto pt-4 flex flex-wrap items-center gap-2">
            {current_month_apartments.map((apt) => (
              <UnitPlate
                key={apt.apartment_id}
                n={apt.unit_number}
                tone={{ unpaid: 'bad', partial: 'warn', paid: undefined }[apt.status] ?? (apt.status === 'paid' ? undefined : 'muted')}
                title={`Byt č. ${apt.unit_number}: ${(STATUS[apt.status] || STATUS.unpaid).label.toLowerCase()}`}
              />
            ))}
            <span className={`text-xs ml-1 ${beforeStart || waitingCount === 0 ? 'text-fg-3' : 'text-bad font-semibold'}`}>
              {aptCount === 0 ? 'zatím nejsou zadané žádné jednotky'
                : beforeStart ? `před zahájením${opsStartLabel ? ` (${opsStartLabel})` : ''}`
                : waitingCount === 0 ? 'všichni mají zaplaceno'
                : `${waitingCount} ${plural(waitingCount, 'nezaplatil', 'nezaplatily', 'nezaplatilo')} celou částku`}
            </span>
          </div>
        </section>
      </div>

      {/* Rozpad fondu oprav */}
      {rf && rfOpen && (
        <section className="panel p-5 text-ui" aria-label="Rozpad fondu oprav">
            <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,320px)_1fr] gap-x-10 gap-y-4">
              <dl className="grid grid-cols-[1fr_auto] gap-x-6 gap-y-1 tabular-nums">
                <dt className="text-fg-2">Počáteční stav ({rf.operations_start_year})</dt>
                <dd className="text-right">{fmtCzk(rf.initial_repair_fund)}</dd>
                <dt className="text-fg-2">+ Příspěvky do fondu</dt>
                <dd className="text-right">{fmtCzk(rf.contributions)}</dd>
                <dt className="text-fg-2">− Výdaje hrazené z fondu</dt>
                <dd className="text-right">{fmtCzk(rf.repair_fund_expenses)}</dd>
                <dt className="font-semibold border-t border-line pt-1">Stav fondu k {rf.as_of_year}</dt>
                <dd className="text-right font-semibold border-t border-line pt-1">{fmtCzk(rf.balance)}</dd>
                {rf.services_covered_by_contributions > 0 && (
                  <>
                    <dt className="text-fg-3 text-xs pt-1">Služby kryté z příspěvků (informativně)</dt>
                    <dd className="text-right text-fg-3 text-xs pt-1">{fmtCzk(rf.services_covered_by_contributions)}</dd>
                  </>
                )}
              </dl>
              {rf.years?.length > 1 && (
                <div className="overflow-x-auto">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Rok</th>
                        <th className="text-right!">Začátek</th>
                        <th className="text-right!">Příspěvky</th>
                        <th className="text-right!">Výdaje</th>
                        <th className="text-right!">Konec</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rf.years.map((y) => (
                        <tr key={y.year}>
                          <td>{y.year}</td>
                          <td className="text-right tabular-nums text-fg-2">{fmtCzk(y.opening)}</td>
                          <td className="text-right tabular-nums">{fmtCzk(y.contributions)}</td>
                          <td className="text-right tabular-nums">{fmtCzk(y.repair_fund_expenses)}</td>
                          <td className="text-right tabular-nums font-medium">{fmtCzk(y.closing)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
        </section>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
        {/* Co vyřídit */}
        <section className="panel overflow-hidden">
          <div className="flex items-center justify-between gap-3 px-5 pt-4 pb-3">
            <h2 className="text-base font-semibold">Co je potřeba vyřídit</h2>
            {todo.length > 0 && <span className="text-xs text-fg-3">{todo.length} {plural(todo.length, 'věc', 'věci', 'věcí')}</span>}
          </div>
          {todo.length === 0 ? (
            <div className="flex items-center gap-3 px-5 pb-5 text-ui text-fg-2">
              <CheckCircle2 className="w-5 h-5 text-ok shrink-0" /> Nic nehoří. Platby, revize i termíny jsou v pořádku.
            </div>
          ) : (
            <ul className="border-t border-line divide-y divide-line">
              {visibleTodo.map((a) => {
                const target = ALL_SCREENS.find((x) => x.id === resolveScreen(a.target));
                const Icon = target?.icon || AlertTriangle;
                return (
                  <li key={a.id}>
                    <button type="button" onClick={() => onNavigate(a.target)} className="todo-item">
                      <span className={`todo-icon ${a.severity === 'bad' ? 'is-bad' : ''}`}><Icon aria-hidden="true" /></span>
                      <span className="flex-1 min-w-0">
                        <span className="block font-semibold leading-snug">{a.title}</span>
                        <span className="block text-xs text-fg-3 mt-0.5">{a.detail}</span>
                      </span>
                      <ChevronRight className="w-4 h-4 text-fg-3 shrink-0" aria-hidden="true" />
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
          {todo.length > 5 && (
            <div className="px-5 py-3 border-t border-line">
              <button type="button" className="link" aria-expanded={todoOpen} onClick={() => setTodoOpen((o) => !o)}>
                {todoOpen ? 'Zobrazit jen nejdůležitější' : `Zobrazit všech ${todo.length}`}
              </button>
            </div>
          )}
        </section>

        <div className="space-y-4">
          {/* Platby za aktuální měsíc */}
          <section className="panel overflow-hidden">
            <div className="flex items-center justify-between gap-3 px-5 pt-4 pb-3">
              <h2 className="text-base font-semibold">Platby za {monthNames[current_month]} {current_year}</h2>
              <button onClick={() => onNavigate('payments')} className="link">Celý rok</button>
            </div>
            <ul className="border-t border-line divide-y divide-line">
              {current_month_apartments.map((apt) => {
                const st = STATUS[apt.status] || STATUS.unpaid;
                const isIgnored = apt.status === 'ignored' || apt.status === 'before_start';
                const canPay = apt.status !== 'paid' && !isIgnored && apt.prescribed > 0;
                return (
                  <li key={apt.apartment_id} className="flex items-center gap-3 px-5 py-2.5 text-ui">
                    <UnitPlate n={apt.unit_number} />
                    <span className="flex-1 min-w-0">
                      <span className="block font-semibold truncate">{apt.owner_name}</span>
                      <span className={`status ${st.cls}`}>{st.label}</span>
                    </span>
                    <span className="text-right tabular-nums whitespace-nowrap">
                      <span className="block font-semibold">{fmtNum(apt.paid)} Kč</span>
                      {!isIgnored && apt.paid !== apt.prescribed && <span className="block text-xs text-fg-3">z {fmtNum(apt.prescribed)} Kč</span>}
                    </span>
                    {canPay && (
                      <button
                        onClick={() => handleQuickPay(apt.apartment_id, apt.unit_number)}
                        className="btn btn-sm"
                        title={`Zapsat úhradu zbývajících ${fmtNum(apt.prescribed - apt.paid)} Kč s dnešním datem`}
                      >
                        Zaplaceno
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          </section>

          {/* Výdaje hrazené předsedou – jen když je co proplatit */}
          {unreimbursed_expenses.length > 0 && (
            <section className="panel overflow-hidden">
              <div className="flex items-center justify-between gap-3 px-5 pt-4 pb-3">
                <h2 className="text-base font-semibold">K proplacení předsedovi</h2>
                <button onClick={() => onNavigate('expenses')} className="link">Všechny výdaje</button>
              </div>
              <ul className="border-t border-line divide-y divide-line">
                {unreimbursed_expenses.map((exp) => (
                  <li key={exp.id} className="flex items-center gap-3 px-5 py-2.5 text-ui">
                    <span className="flex-1 min-w-0">
                      <span className="block font-semibold truncate">{exp.description}</span>
                      <span className="block text-xs text-fg-3">{fmtDate(exp.date)}{exp.supplier ? ` · ${exp.supplier}` : ''}</span>
                    </span>
                    <span className="font-semibold tabular-nums whitespace-nowrap">{fmtNum(exp.amount)} Kč</span>
                    <button onClick={() => setReimburseModal(exp)} className="btn btn-sm">Proplatit</button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>

      {/* Proplacení výdaje předsedovi */}
      {reimburseModal && (
        <Modal
          title="Proplacení výdaje předsedovi"
          subtitle="Zaznamenání převodu z účtu SVJ na účet předsedy za nákup pro dům."
          onClose={() => setReimburseModal(null)}
          maxWidth="max-w-md"
        >
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-ui py-3 mb-4 border-y border-line">
            <dt className="text-fg-3">Položka</dt>
            <dd className="text-right font-medium">{reimburseModal.description}</dd>
            <dt className="text-fg-3">Částka</dt>
            <dd className="text-right font-semibold tabular-nums">{fmtNum(reimburseModal.amount)} Kč</dd>
            <dt className="text-fg-3">Datum nákupu</dt>
            <dd className="text-right tabular-nums">{fmtDate(reimburseModal.date)}</dd>
          </dl>

          <form onSubmit={handleReimburseSubmit} className="space-y-3">
            <label className="block">
              <span className="label block mb-1">Datum proplacení (převodu z účtu SVJ)</span>
              <input
                type="date"
                value={reimburseDate}
                onChange={(e) => setReimburseDate(e.target.value)}
                className="w-full px-2.5 py-1.5 border rounded-md text-ui"
                required
              />
            </label>
            <label className="block">
              <span className="label block mb-1">Poznámka / číslo transakce</span>
              <input
                type="text"
                value={reimburseNote}
                onChange={(e) => setReimburseNote(e.target.value)}
                placeholder="např. bankovní převod z 15. 3."
                className="w-full px-2.5 py-1.5 border rounded-md text-ui"
              />
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setReimburseModal(null)} className="btn">Zrušit</button>
              <button type="submit" className="btn btn-primary">Potvrdit proplacení</button>
            </div>
          </form>
        </Modal>
      )}

      {/* Import plateb z banky */}
      <BankImportModal
        isOpen={bankModalOpen}
        onClose={() => setBankModalOpen(false)}
        onSuccess={() => {
          refreshAfterWrite();
        }}
        apartments={current_month_apartments || []}
      />
    </div>
  );
}
