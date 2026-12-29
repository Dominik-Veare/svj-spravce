import React, { useState } from 'react';
import Overlay from '../design/Overlay';
import { 
  Receipt, 
  Plus, 
  Trash2, 
  Edit3, 
  CheckCircle2, 
  Clock, 
  Zap, 
  Droplet, 
  Shield, 
  Wrench, 
  FileText,
} from 'lucide-react';
import { getExpenses, moveExpensesToRepairFund, createExpense, updateExpense, deleteExpense, reimburseExpense, markExpensesViaChairman, recordOverpayment } from '../api';
import { OverpaymentModal, ViaChairmanModal } from './ChairmanTransfers';
import { toast } from '../ui/toast';
import { confirm } from '../ui/ConfirmDialog';
import { useApi, invalidateFinance } from '../lib/useApi';
import { useIntent } from '../lib/intent';
import { fmtDate, fmtNum } from '../lib/format';
import PageHeader from '../design/PageHeader';
import StatRow from '../design/StatRow';
import YearSwitch from '../design/YearSwitch';
import Notice from '../design/Notice';

const CATEGORIES = [
  { id: 'electricity', name: 'Účet 314 – Poskytnuté zálohy: Elektřina společné prostory', shortName: 'Elektřina společné prostory', account: '314', defaultKey: 'area_sqm', icon: Zap },
  { id: 'water', name: 'Účet 314 – Poskytnuté zálohy: Vodné a stočné', shortName: 'Vodné a stočné', account: '314', defaultKey: 'persons', icon: Droplet },
  { id: 'material', name: 'Účet 501 – Spotřeba materiálu a drobného vybavení', shortName: 'Spotřeba materiálu a drobného vybavení', account: '501', defaultKey: 'repair_fund', icon: Wrench },
  { id: 'repair_maintenance', name: 'Účet 511 – Opravy a udržování společných částí', shortName: 'Opravy a udržování společných částí', account: '511', defaultKey: 'repair_fund', icon: Wrench },
  { id: 'inspection', name: 'Účet 518 – Revize a zákonné kontroly', shortName: 'Revize a zákonné kontroly', account: '518', defaultKey: 'repair_fund', icon: FileText },
  { id: 'services', name: 'Účet 518 – Ostatní služby (posudky, úklid, správa)', shortName: 'Ostatní služby (posudky, úklid, správa)', account: '518', defaultKey: 'repair_fund', icon: Receipt },
  { id: 'insurance', name: 'Účet 549 – Pojištění bytového domu', shortName: 'Pojištění bytového domu', account: '549', defaultKey: 'repair_fund', icon: Shield },
  { id: 'bank_fee', name: 'Účet 549 – Bankovní poplatky', shortName: 'Bankovní poplatky', account: '549', defaultKey: 'repair_fund', icon: Receipt }
];

const EMPTY_DATA = { expenses: [], summary: {} };

export default function ExpensesView({ currentYear = new Date().getFullYear() }) {
  const [year, setYear] = useState(currentYear);
  const [filterCategory, setFilterCategory] = useState('all');
  const [filterPayer, setFilterPayer] = useState('all'); // 'all' | 'svj_bank' | 'chairman' | 'chairman_unpaid'
  const [modalData, setModalData] = useState(null); // objekt pro editaci nebo nový
  const [isNew, setIsNew] = useState(false);
  const [reimburseModal, setReimburseModal] = useState(null);
  const [reimburseDate, setReimburseDate] = useState(new Date().toISOString().split('T')[0]);
  const [reimburseNote, setReimburseNote] = useState('Převedeno z účtu SVJ');
  const [msg, setMsg] = useState('');
  const [overpayExpense, setOverpayExpense] = useState(null);
  const [showViaChairman, setShowViaChairman] = useState(false);

  const { data: loaded } = useApi(
    `expenses/${year}`,
    () => getExpenses(year),
    [year],
    { onError: (err) => toast.error(`Chyba: ${err.message}`) }
  );
  const data = loaded ?? EMPTY_DATA;

  // Po zápisu přenačíst výdaje i navázaná data (nástěnka, účetnictví, vyúčtování …)
  const loadExpenses = () => invalidateFinance();

  const handleOpenNew = () => {
    setIsNew(true);
    setModalData({
      year,
      date: new Date().toISOString().split('T')[0],
      category: 'electricity',
      category_name: 'Elektřina společné prostory',
      supplier: '',
      invoice_number: '',
      description: '',
      amount: '',
      payer: 'svj_bank',
      chairman_reimbursed: 0,
      reimbursement_date: '',
      reimbursement_note: '',
      allocation_key: 'area_sqm'
    });
  };

  useIntent('new-expense', handleOpenNew);

  const handleOpenEdit = (exp) => {
    setIsNew(false);
    let catId = exp.category || 'repair_maintenance';
    if (catId === 'repairs') catId = 'repair_maintenance';
    if (catId === 'other' || catId === 'cleaning') catId = 'services';
    if (!CATEGORIES.some((c) => c.id === catId)) catId = 'repair_maintenance';
    const catObj = CATEGORIES.find((c) => c.id === catId);
    setModalData({
      ...exp,
      category: catId,
      category_name: catObj ? catObj.shortName : exp.category_name
    });
  };

  const handleCategoryChange = (catId) => {
    const cat = CATEGORIES.find(c => c.id === catId);
    setModalData({
      ...modalData,
      category: catId,
      category_name: cat ? cat.shortName : catId,
      allocation_key: cat ? cat.defaultKey : 'repair_fund'
    });
  };

  // Limit samostatného rozhodování předsedy – z /api/expenses, 0 = nehlídat
  const chairmanLimit = data.summary?.chairman_limit ?? 0;
  const isOverLimit = (exp) =>
    chairmanLimit > 0 && exp.category !== 'bank_fee' && Number(exp.amount || 0) > chairmanLimit + 0.004;

  const handleSaveExpense = async (e) => {
    e.preventDefault();
    if (isOverLimit(modalData)) {
      // U úpravy se ptát jen při změně částky / kategorie (už potvrzený výdaj neotravovat)
      const orig = isNew ? null : data.expenses.find((x) => x.id === modalData.id);
      const changed = !orig || !isOverLimit(orig) || Number(orig.amount) !== Number(modalData.amount);
      if (changed && !(await confirm({
        title: 'Výdaj nad limit předsedy',
        message: `Výdaj přesahuje limit předsedy ${fmtNum(chairmanLimit)} Kč. Je schválen shromážděním, krytý rozpočtem, nebo jde o havárii?`,
        confirmLabel: 'Uložit',
        cancelLabel: 'Zrušit',
      }))) {
        return;
      }
    }
    try {
      if (isNew) {
        await createExpense(modalData);
        setMsg('Výdaj byl úspěšně zaevidován.');
      } else {
        await updateExpense(modalData.id, modalData);
        setMsg('Výdaj byl aktualizován.');
      }
      setModalData(null);
      setTimeout(() => setMsg(''), 4000);
      loadExpenses();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const handleDeleteExpense = async (id, desc) => {
    if (await confirm({
      title: 'Smazat výdaj',
      message: `Opravdu chcete smazat výdaj „${desc}“?`,
      confirmLabel: 'Smazat',
      danger: true,
    })) {
      try {
        await deleteExpense(id);
        setMsg('Výdaj byl smazán.');
        setTimeout(() => setMsg(''), 4000);
        loadExpenses();
      } catch (err) {
        toast.error(`Chyba: ${err.message}`);
      }
    }
  };

  const handleOverpayment = async (payload) => {
    try {
      const res = await recordOverpayment(overpayExpense.id, payload);
      setOverpayExpense(null);
      setMsg(res.overpaid > 0
        ? `Náklad byl opraven, přeplatek ${fmtNum(res.overpaid)} Kč je evidovaný${payload.returned_date ? ' i s vratkou' : ' jako dluh předsedy'}.`
        : 'Náklad byl uložen bez přeplatku.');
      setTimeout(() => setMsg(''), 6000);
      loadExpenses();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const handleViaChairman = async (ids) => {
    try {
      const res = await markExpensesViaChairman(ids);
      setShowViaChairman(false);
      setMsg(`Označeno jako proplacené předsedovi: ${res.changed}.`);
      setTimeout(() => setMsg(''), 6000);
      loadExpenses();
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
      setMsg(`Výdaj předsedy byl označen jako proplacený.`);
      setTimeout(() => setMsg(''), 4000);
      loadExpenses();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  // Filtrování
  const filteredExpenses = data.expenses.filter((exp) => {
    if (filterCategory !== 'all' && exp.category !== filterCategory) return false;
    if (filterPayer === 'svj_bank' && exp.payer !== 'svj_bank') return false;
    if (filterPayer === 'chairman' && exp.payer !== 'chairman') return false;
    if (filterPayer === 'chairman_unpaid' && !(exp.payer === 'chairman' && !exp.chairman_reimbursed)) return false;
    return true;
  });

  const { summary } = data;

  // Opravy, pojištění apod. vedené jako služby dle plochy (dřívější výchozí klíč importu z banky)
  const misallocated = data.expenses.filter((exp) => exp.suggest_repair_fund);
  const misallocatedSum = misallocated.reduce((sum, exp) => sum + Number(exp.amount || 0), 0);

  const viaChairman = data.expenses.filter((exp) => exp.maybe_via_chairman);
  const namedChairman = viaChairman.filter((exp) => exp.names_chairman);
  const overpaid = Number(summary.chairman_overpaid || 0);

  const handleMoveToRepairFund = async () => {
    const list = misallocated.map((x) => `• ${x.description || x.category_name}: ${fmtNum(Number(x.amount))} Kč`).join('\n');
    if (!(await confirm({
      title: 'Hradit z fondu oprav?',
      message: `Klíč „dle plochy“ se u těchto výdajů změní na „z fondu oprav“ a zmizí z vyúčtování služeb za rok ${year}:\n\n${list}`,
      confirmLabel: 'Změnit klíč',
      cancelLabel: 'Zrušit',
    }))) return;
    try {
      const res = await moveExpensesToRepairFund(misallocated.map((x) => x.id));
      setMsg(`Klíč byl změněn u ${res.changed} výdajů.`);
      setTimeout(() => setMsg(''), 4000);
      loadExpenses();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  return (
    <div className="space-y-6">
      {msg && <Notice kind="ok" onClose={() => setMsg('')}>{msg}</Notice>}

      <PageHeader
        title="Výdaje a faktury"
        meta={`Vše, co dům v roce ${year} zaplatil`}
        actions={
          <>
            <YearSwitch year={year} onChange={setYear} />
            <button onClick={handleOpenNew} className="btn btn-primary">
              <Plus className="w-4 h-4" /> Zadat výdaj
            </button>
          </>
        }
      />

      {/* Souhrn nákladů */}
      <StatRow
        items={[
          { label: `Náklady ${year}`, value: `${fmtNum((summary.total_amount || 0))} Kč`, note: `${data.expenses.length} položek` },
          { label: 'Elektřina společné prostory', value: `${fmtNum((summary.electricity || 0))} Kč`, note: 'chodby, sklep, osvětlení' },
          { label: 'Vodné a stočné', value: `${fmtNum((summary.water || 0))} Kč`, note: 'zálohy a faktury' },
          {
            label: 'K proplacení předsedovi',
            value: `${fmtNum((summary.chairman_unpaid || 0))} Kč`,
            tone: summary.chairman_unpaid > 0 ? 'warn' : undefined,
            note: summary.chairman_unpaid > 0 ? 'čeká na převod z účtu SVJ' : 'vše proplaceno',
            noteTone: summary.chairman_unpaid > 0 ? 'warn' : undefined,
          },
        ]}
      />

      {misallocated.length > 0 && (
        <Notice kind="warn">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span>
              {misallocated.length} {misallocated.length === 1 ? 'výdaj' : misallocated.length < 5 ? 'výdaje' : 'výdajů'} na správu domu
              ({fmtNum(misallocatedSum)} Kč) se rozúčtovává bytům jako služba dle plochy. Opravy, pojištění a poplatky se obvykle hradí z fondu oprav.
            </span>
            <button type="button" onClick={handleMoveToRepairFund} className="btn btn-sm">Převést na fond oprav…</button>
          </div>
        </Notice>
      )}

      {Math.abs(overpaid) >= 0.01 && (
        <Notice kind="warn">
          {overpaid > 0
            ? `Předseda má vrátit na účet SVJ ${fmtNum(overpaid)} Kč, z účtu mu bylo proplaceno víc, než byl náklad. Vratka se zapíše při importu výpisu.`
            : `Vratka od předsedy ${fmtNum(-overpaid)} Kč nemá svůj výdaj. Otevřete výdaj, který byl proplacen ve vyšší částce, a zvolte „Proplaceno víc, než byl náklad“.`}
        </Notice>
      )}

      {namedChairman.length > 0 && (
        <Notice kind="info">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span>
              Výdaje převedené na účet předsedy, ale vedené jako placené přímo z účtu SVJ: {namedChairman.length}. Ve skutečnosti je předseda zaplatil ze svého a SVJ mu je proplatilo.
            </span>
            <button type="button" onClick={() => setShowViaChairman(true)} className="btn btn-sm">Vybrat a opravit…</button>
          </div>
        </Notice>
      )}

      {/* Filtrační lišta */}
      <div className="flex flex-wrap gap-3 items-center justify-between">
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setFilterCategory('all')}
            className={`chip ${filterCategory === 'all' ? 'is-active' : ''}`}
          >
            Všechny
          </button>
          <button
            onClick={() => setFilterCategory('electricity')}
            className={`chip ${filterCategory === 'electricity' ? 'is-active' : ''}`}
          >
            Elektřina
          </button>
          <button
            onClick={() => setFilterCategory('water')}
            className={`chip ${filterCategory === 'water' ? 'is-active' : ''}`}
          >
            Voda
          </button>
          <button
            onClick={() => setFilterCategory('repairs')}
            className={`chip ${filterCategory === 'repairs' ? 'is-active' : ''}`}
          >
            Údržba a nákupy
          </button>
          <button
            onClick={() => setFilterCategory('inspection')}
            className={`chip ${filterCategory === 'inspection' ? 'is-active' : ''}`}
          >
            Revize a kontroly
          </button>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-fg-3">Úhrada:</span>
          <select
            value={filterPayer}
            onChange={(e) => setFilterPayer(e.target.value)}
            className="px-2.5 py-1 border border-line-strong rounded-md text-xs font-medium bg-surface"
          >
            <option value="all">Všechny platby</option>
            <option value="svj_bank">Z účtu SVJ</option>
            <option value="chairman">Placeno předsedou</option>
            <option value="chairman_unpaid">Pouze neproplacené předsedovi</option>
          </select>
        </div>
      </div>

      {/* Tabulka nákladů */}
      <div className="panel overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-line bg-surface-2 text-fg-2 font-semibold">
                <th className="py-3 px-3">Datum</th>
                <th className="py-3 px-3">Kategorie</th>
                <th className="py-3 px-3">Dodavatel / Doklad</th>
                <th className="py-3 px-3">Popis výdaje</th>
                <th className="py-3 px-3">Kdo platil</th>
                <th className="py-3 px-3">Klíč rozpočtu</th>
                <th className="py-3 px-3 text-right">Částka</th>
                <th className="py-3 px-2 text-center">Akce</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {filteredExpenses.length === 0 ? (
                <tr>
                  <td colSpan="8" className="py-8 text-center text-fg-3 italic">
                    Pro zadané filtry nebyly nalezeny žádné výdaje.
                  </td>
                </tr>
              ) : (
                filteredExpenses.map((exp) => {
                  const isChairman = exp.payer === 'chairman';
                  const isReimbursed = exp.chairman_reimbursed === 1;

                  return (
                    <tr
                      key={exp.id}
                      onClick={() => handleOpenEdit(exp)}
                      className="hover:bg-surface-2 cursor-pointer transition-colors"
                      title="Kliknutím upravíte položku a její zaúčtování (MD/D)"
                    >
                      <td className="py-3 px-3 font-medium text-fg-2 whitespace-nowrap">{fmtDate(exp.date)}</td>
                      <td className="py-3 px-3">
                        <span className="inline-flex items-center text-2xs font-medium text-fg-2">
                          {exp.category_name}
                        </span>
                      </td>
                      <td className="py-3 px-3 text-fg-2">
                        <div className="font-semibold text-fg">{exp.supplier || '-'}</div>
                        <div className="text-2xs text-fg-3 font-mono">{exp.invoice_number || 'bez čísla dokladu'}</div>
                      </td>
                      <td className="py-3 px-3 text-fg font-medium max-w-xs">{exp.description}</td>
                      <td className="py-3 px-3 whitespace-nowrap">
                        {!isChairman ? (
                          <span className="inline-flex items-center gap-1 text-2xs text-fg-2">
                            Účet SVJ
                          </span>
                        ) : isReimbursed ? (
                          <span className="status text-2xs font-medium text-ok">
                            <CheckCircle2 className="w-3 h-3 text-ok" /> Proplaceno
                          </span>
                        ) : (
                          <div className="flex items-center gap-1.5">
                            <span className="status text-2xs font-medium text-warn">
                              <Clock className="w-3 h-3 text-warn" /> Dlužno předsedovi
                            </span>
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                setReimburseModal(exp);
                              }}
                              className="btn btn-sm"
                            >
                              Proplatit
                            </button>
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-3 text-2xs text-fg-2 whitespace-nowrap">
                        {exp.allocation_key === 'area_sqm' && 'Dle plochy (m²)'}
                        {exp.allocation_key === 'persons' && 'Dle počtu osob'}
                        {exp.allocation_key === 'equal' && 'Rovným dílem'}
                        {exp.allocation_key === 'share' && 'Dle podílu'}
                        {(exp.allocation_key === 'repair_fund' || exp.allocation_key === 'fund') && 'Z fondu oprav (955)'}
                      </td>
                      <td className="py-3 px-3 text-right font-semibold whitespace-nowrap">
                        {exp.amount < 0 ? (
                          <span className="text-ok bg-ok-soft border border-ok/30 px-2 py-0.5 rounded-md inline-block">
                            +{fmtNum(Math.abs(exp.amount))} Kč (Příjem)
                          </span>
                        ) : (
                          <span className="text-fg">{fmtNum(exp.amount)} Kč</span>
                        )}
                        {exp.overpaid > 0 && (
                          <div className={`text-3xs font-medium mt-0.5 ${exp.overpaid_returned >= exp.overpaid ? 'text-fg-3' : 'text-warn'}`}>
                            převedeno {fmtNum(exp.amount + exp.overpaid)} Kč, {exp.overpaid_returned >= exp.overpaid ? 'rozdíl vrácen' : `vrátit ${fmtNum(exp.overpaid - exp.overpaid_returned)} Kč`}
                          </div>
                        )}
                        {exp.over_chairman_limit && (
                          <div
                            className="text-3xs font-medium text-warn mt-0.5"
                            title={`Přesahuje limit předsedy ${fmtNum(chairmanLimit)} Kč – ověřte schválení shromážděním, krytí rozpočtem nebo havárii`}
                          >
                            nad limit
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-2 text-center whitespace-nowrap">
                        <div className="flex items-center justify-center gap-1">
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              handleOpenEdit(exp);
                            }}
                            className="icon-btn"
                            title="Upravit položku"
                          >
                            <Edit3 className="w-4 h-4" />
                          </button>
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              handleDeleteExpense(exp.id, exp.description);
                            }}
                            className="icon-btn is-danger"
                            title="Smazat položku"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Modal: Přidat / Upravit výdaj */}
      {modalData && (
        <Overlay onClose={() => setModalData(null)} label="Výdaj" className="flex items-center justify-center p-4">
          <div className="bg-surface rounded-md max-w-lg w-full p-6 border border-line my-8">
            <h3 className="text-lg font-semibold text-fg mb-1">
              {isNew ? 'Zaevidovat nový výdaj / fakturu' : 'Úprava nákladu'}
            </h3>
            <p className="text-xs text-fg-3 mb-4">
              Zadejte fakturu za služby domu nebo nákup hrazený předsedou.
            </p>

            <form onSubmit={handleSaveExpense} className="space-y-3.5 text-xs">
              {(() => {
                const catObj = CATEGORIES.find((c) => c.id === modalData.category) || CATEGORIES[3];
                const acc = catObj.account || '511';
                const payAcc = modalData.payer === 'chairman' ? '325' : '221';
                const isIncome = Number(modalData.amount || 0) < 0;
                const md = isIncome ? payAcc : acc;
                const d = isIncome ? acc : payAcc;
                return (
                  <div className="bg-accent-soft/90 border border-accent/30 rounded-md p-2.5 text-2xs flex items-center justify-between">
                    <span className="font-semibold text-accent">Automatické zaúčtování v účetní agendě:</span>
                    <span className="font-mono font-semibold text-xs text-accent bg-surface px-2.5 py-0.5 rounded border border-accent/30">
                      MD {md} / D {d} {acc !== '315' ? (isIncome ? '(+ 649 / 955)' : '(+ 955 / 649)') : ''}
                    </span>
                  </div>
                );
              })()}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Kategorie nákladu (syntetický účet)</label>
                  <select
                    value={modalData.category}
                    onChange={(e) => handleCategoryChange(e.target.value)}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-semibold"
                    required
                  >
                    {CATEGORIES.map(c => (
                      <option key={c.id} value={c.id}>{c.name}</option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Datum vystavení / úhrady</label>
                  <input
                    type="date"
                    value={modalData.date}
                    onChange={(e) => setModalData({ ...modalData, date: e.target.value })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                    required
                  />
                </div>
              </div>

              {modalData.category === 'inspection' && (
                <div className="p-2.5 bg-accent-soft border border-accent/30 rounded-md text-accent text-2xs flex items-center gap-2">
                  <span>Tento náklad za revizi lze v záložce <strong>Revize & Termíny</strong> přímo navázat k protokolu o revizi s hlídáním příštího termínu a přiložením PDF.</span>
                </div>
              )}

              <div>
                <label className="block font-semibold text-fg-2 mb-1">Popis nákladu / účel</label>
                <input
                  type="text"
                  value={modalData.description}
                  onChange={(e) => setModalData({ ...modalData, description: e.target.value })}
                  placeholder="např. Záloha za elektřinu společných prostor (chodba)"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-medium"
                  required
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Dodavatel / Obchod</label>
                  <input
                    type="text"
                    value={modalData.supplier}
                    onChange={(e) => setModalData({ ...modalData, supplier: e.target.value })}
                    placeholder="např. dodavatel elektřiny, železářství"
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Číslo faktury / dokladu</label>
                  <input
                    type="text"
                    value={modalData.invoice_number}
                    onChange={(e) => setModalData({ ...modalData, invoice_number: e.target.value })}
                    placeholder="např. 2026010045"
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Částka (Kč vč. DPH)</label>
                  <input
                    type="number"
                    step="0.01"
                    value={modalData.amount}
                    onChange={(e) => setModalData({ ...modalData, amount: e.target.value === '' ? '' : parseFloat(e.target.value) || 0 })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-semibold text-sm"
                    required
                  />
                </div>

                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Jak rozpočítat mezi byty</label>
                  <select
                    value={modalData.allocation_key}
                    onChange={(e) => setModalData({ ...modalData, allocation_key: e.target.value })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  >
                    <option value="area_sqm">Podle podlahové plochy (m²)</option>
                    <option value="share">Podle spoluvlastnického podílu</option>
                    <option value="persons">Podle počtu nahlášených osob</option>
                    <option value="equal">Rovným dílem na každý byt</option>
                    <option value="repair_fund">Hrazeno z fondu oprav (neroztahovat)</option>
                  </select>
                </div>
              </div>

              {/* Kdo platil */}
              <div className="pt-2 border-t border-line">
                <label className="block font-semibold text-fg mb-2">Způsob úhrady:</label>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setModalData({ ...modalData, payer: 'svj_bank' })}
                    className={`p-3 rounded-md border text-left transition-all ${
                      modalData.payer === 'svj_bank'
                        ? 'border-accent bg-accent-soft/50 text-accent font-semibold'
                        : 'border-line text-fg-2 hover:bg-surface-2'
                    }`}
                  >
                    <div className="font-semibold">Z bankovního účtu SVJ</div>
                    <div className="text-2xs text-fg-3 font-normal">Standardní převod z účtu domu</div>
                  </button>

                  <button
                    type="button"
                    onClick={() => setModalData({ ...modalData, payer: 'chairman' })}
                    className={`p-3 rounded-md border text-left transition-all ${
                      modalData.payer === 'chairman'
                        ? 'border-warn bg-warn-soft/50 text-warn font-semibold'
                        : 'border-line text-fg-2 hover:bg-surface-2'
                    }`}
                  >
                    <div className="font-semibold text-warn">Předseda ze svého</div>
                    <div className="text-2xs text-fg-3 font-normal">K proplacení z účtu SVJ</div>
                  </button>
                </div>
              </div>

              {!isNew && Number(modalData.amount) > 0 && (modalData.payer !== 'chairman' || modalData.chairman_reimbursed === 1) && (
                <button
                  type="button"
                  onClick={() => {
                    setOverpayExpense(data.expenses.find((x) => x.id === modalData.id) || modalData);
                    setModalData(null);
                  }}
                  className="link text-xs"
                >
                  Proplaceno víc, než byl náklad…
                </button>
              )}

              <div className="flex justify-end gap-2 pt-4 border-t border-line">
                <button
                  type="button"
                  onClick={() => setModalData(null)}
                  className="btn"
                >
                  Zrušit
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                >
                  Uložit výdaj
                </button>
              </div>
            </form>
          </div>
        </Overlay>
      )}

      {overpayExpense && (
        <OverpaymentModal expense={overpayExpense} onClose={() => setOverpayExpense(null)} onSubmit={handleOverpayment} />
      )}
      {showViaChairman && (
        <ViaChairmanModal expenses={viaChairman} onClose={() => setShowViaChairman(false)} onSubmit={handleViaChairman} />
      )}

      {/* Modal: Proplatit předsedovi */}
      {reimburseModal && (
        <Overlay onClose={() => setReimburseModal(null)} label="Proplacení výdaje" className="flex items-center justify-center p-4">
          <div className="bg-surface rounded-md max-w-md w-full p-6 border border-line">
            <h3 className="text-lg font-semibold text-fg mb-1">Proplatit výdaj předsedovi</h3>
            <p className="text-xs text-fg-3 mb-4">
              Zaznamenejte proplacení částky z účtu SVJ na účet předsedy.
            </p>

            <div className="bg-surface-2 p-3 rounded-md border border-line mb-4 text-xs space-y-1">
              <div className="flex justify-between">
                <span className="text-fg-3">Položka:</span>
                <span className="font-semibold text-fg">{reimburseModal.description}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-fg-3">Částka k vyrovnání:</span>
                <span className="font-semibold text-warn text-sm">{fmtNum(reimburseModal.amount)} Kč</span>
              </div>
            </div>

            <form onSubmit={handleReimburseSubmit} className="space-y-3 text-xs">
              <div>
                <label className="block font-semibold text-fg-2 mb-1">Datum bankovního převodu předsedovi</label>
                <input
                  type="date"
                  value={reimburseDate}
                  onChange={(e) => setReimburseDate(e.target.value)}
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  required
                />
              </div>

              <div>
                <label className="block font-semibold text-fg-2 mb-1">Poznámka / Doklad</label>
                <input
                  type="text"
                  value={reimburseNote}
                  onChange={(e) => setReimburseNote(e.target.value)}
                  placeholder="např. Výpis z účtu č. 2"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                />
              </div>

              <div className="flex justify-end gap-2 pt-3 border-t border-line">
                <button
                  type="button"
                  onClick={() => setReimburseModal(null)}
                  className="btn"
                >
                  Zrušit
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                >
                  Označit jako proplaceno
                </button>
              </div>
            </form>
          </div>
        </Overlay>
      )}
    </div>
  );
}
