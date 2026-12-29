import React, { useState, useEffect, useId } from 'react';
import Overlay from '../design/Overlay';
import {
  User,
  UserPlus,
  Phone, 
  Mail, 
  CreditCard,
  Users,
  Edit3, 
  Plus, 
  Trash2, 
  Save, 
  CheckCircle2,
  Info,
  Droplets
} from 'lucide-react';
import {
  getApartments,
  createApartment,
  updateApartment,
  deleteApartment,
  updateApartmentAccounts,
  createResident,
  updateResident,
  deleteResident
} from '../api';
import { toast } from '../ui/toast';
import { confirm } from '../ui/ConfirmDialog';
import { invalidate, invalidateFinance } from '../lib/useApi';
import PageHeader from '../design/PageHeader';
import StatRow from '../design/StatRow';
import UnitPlate from '../design/UnitPlate';
import Notice from '../design/Notice';

const RESIDENT_ROLE_LABELS = {
  owner: { label: 'Vlastník', cls: 'text-fg-2' },
  family: { label: 'Člen domácnosti', cls: 'text-fg-3' },
  tenant: { label: 'Nájemník', cls: 'text-fg-3' },
  other: { label: 'Jiná osoba', cls: 'bg-surface-3 text-fg-2 border-line' }
};

// Období pobytu osoby v bytě (valid_from / valid_to, 'YYYY-MM-DD'; prázdné = neomezeno)
const fmtCzDate = (iso) => (iso ? iso.split('-').reverse().map(Number).join('. ') : '');
function stayText(res) {
  const from = res.valid_from ? `od ${fmtCzDate(res.valid_from)}` : '';
  const to = res.valid_to ? `do ${fmtCzDate(res.valid_to)}` : '';
  return [from, to].filter(Boolean).join(' ');
}

export default function ApartmentsView() {
  const residentsCaptionId = useId();
  const [data, setData] = useState({ apartments: [], all_residents: [], total_area_sqm: 0, total_persons: 0 });
  const [loading, setLoading] = useState(true);
  const [editModal, setEditModal] = useState(null); // null nebo objekt bytu
  const [isNew, setIsNew] = useState(false);
  const [residentModal, setResidentModal] = useState(null); // null nebo objekt osoby
  const [isNewResident, setIsNewResident] = useState(false);
  const [residentAptFilter, setResidentAptFilter] = useState('all');
  const [msg, setMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');
  
  // Rychlá editace účtů přímo v tabulce
  const [accountForm, setAccountForm] = useState({});
  const [savingAccounts, setSavingAccounts] = useState(false);
  const [vsPattern, setVsPattern] = useState({ prefix: '', digits: 3 });

  const loadData = async () => {
    try {
      setLoading(true);
      const res = await getApartments();
      setData(res);
      
      // Naplnit formulář pro rychlou editaci účtů
      const initialForm = {};
      res.apartments.forEach(a => {
        initialForm[a.id] = {
          owner_bank_account: a.owner_bank_account || '',
          variable_symbol: a.variable_symbol || ''
        };
      });
      setAccountForm(initialForm);
    } catch (err) {
      setErrorMsg(`Chyba při načítání bytů: ${err.message}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  // Změny bytů/osob ovlivňují platby, vyúčtování, účetnictví, nástěnku i dokumentaci
  const refreshDependents = () => {
    invalidateFinance();
    invalidate('documents', 'svj');
  };

  const handleOpenEdit = (apt) => {
    setIsNew(false);
    setEditModal({ ...apt });
  };

  const handleOpenNew = () => {
    const nextNumber = (data.apartments.length > 0 ? Math.max(...data.apartments.map(a => a.unit_number)) + 1 : 1);
    setIsNew(true);
    setEditModal({
      unit_number: nextNumber,
      designation: `Byt č. ${nextNumber}`,
      floor: 1,
      area_sqm: 60.0,
      persons_count: 2,
      owner_name: '',
      owner_email: '',
      owner_phone: '',
      owner_bank_account: '',
      variable_symbol: '',
      ownership_share: '',
      note: ''
    });
  };

  const handleSave = async (e) => {
    e.preventDefault();
    try {
      if (isNew) {
        await createApartment(editModal);
        setMsg(`Byt č. ${editModal.unit_number} byl úspěšně přidán.`);
      } else {
        await updateApartment(editModal.id, editModal);
        setMsg(`Byt č. ${editModal.unit_number} byl úspěšně upraven.`);
      }
      setEditModal(null);
      setTimeout(() => setMsg(''), 4000);
      loadData();
      refreshDependents();
    } catch (err) {
      toast.error(`Chyba při ukládání: ${err.message}`);
    }
  };

  const handleDelete = async (id, num) => {
    if ((await confirm({ title: 'Smazat byt', message: `Opravdu chcete smazat Byt č. ${num}? Dojde ke smazání i navázaných plateb.`, confirmLabel: 'Smazat byt', danger: true }))) {
      try {
        await deleteApartment(id);
        setMsg(`Byt č. ${num} byl smazán.`);
        setTimeout(() => setMsg(''), 4000);
        loadData();
        refreshDependents();
      } catch (err) {
        toast.error(`Chyba při mazání: ${err.message}`);
      }
    }
  };

  const handleAccountInputChange = (aptId, field, val) => {
    setAccountForm(prev => ({
      ...prev,
      [aptId]: {
        ...prev[aptId],
        [field]: val
      }
    }));
  };

  // Symboly podle vzoru: předpona + číslo jednotky doplněné nulami (jen do prázdných polí)
  const handleFillSymbols = () => {
    const prefix = vsPattern.prefix.replace(/\D/g, '');
    const built = data.apartments.map(a => [a.id, prefix + String(a.unit_number).padStart(Number(vsPattern.digits), '0')]);
    if (built.some(([, vs]) => vs.length > 10)) {
      toast.error('Variabilní symbol může mít nejvýše 10 číslic. Zkraťte předponu nebo počet míst.');
      return;
    }
    const empty = built.filter(([id]) => !accountForm[id]?.variable_symbol?.trim());
    setAccountForm(prev => ({
      ...prev,
      ...Object.fromEntries(empty.map(([id, vs]) => [id, { ...prev[id], variable_symbol: vs }])),
    }));
    if (empty.length) toast.info(`Symboly doplněny u ${empty.length} jednotek. Zkontrolujte je a uložte.`);
    else toast.info('Všechny jednotky už symbol mají.');
  };

  const handleSaveAllAccounts = async () => {
    try {
      setSavingAccounts(true);
      await updateApartmentAccounts({ accounts: accountForm });
      setMsg('Bankovní účty a VS pro úhradu příspěvků byly úspěšně uloženy.');
      setTimeout(() => setMsg(''), 4000);
      loadData();
      refreshDependents();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    } finally {
      setSavingAccounts(false);
    }
  };

  // --- OSOBA ŽIJÍCÍ V BYTĚ (RESIDENTS) ---
  const handleOpenNewResident = (apartmentId = null) => {
    const defaultAptId = apartmentId || (data.apartments[0]?.id ?? 1);
    setIsNewResident(true);
    setResidentModal({
      apartment_id: defaultAptId,
      full_name: '',
      role: 'family',
      phone: '',
      email: '',
      birth_year: '',
      counts_for_services: 1,
      note: '',
      valid_from: '',
      valid_to: '',
      sync_persons_count: true
    });
  };

  const handleOpenEditResident = (res) => {
    setIsNewResident(false);
    setResidentModal({
      ...res,
      birth_year: res.birth_year || '',
      counts_for_services: res.counts_for_services !== undefined ? Number(res.counts_for_services) : 1,
      valid_from: res.valid_from || '',
      valid_to: res.valid_to || '',
      sync_persons_count: true
    });
  };

  const handleSaveResident = async (e) => {
    e.preventDefault();
    if (residentModal.valid_from && residentModal.valid_to && residentModal.valid_to < residentModal.valid_from) {
      toast.error('Datum odstěhování nesmí být před datem nastěhování.');
      return;
    }
    try {
      const payload = {
        ...residentModal,
        valid_from: residentModal.valid_from || '',
        valid_to: residentModal.valid_to || '',
        apartment_id: Number(residentModal.apartment_id),
        birth_year: residentModal.birth_year ? Number(residentModal.birth_year) : null,
        counts_for_services: residentModal.counts_for_services ? 1 : 0,
        sync_persons_count: Boolean(residentModal.sync_persons_count)
      };
      if (isNewResident) {
        await createResident(payload);
        setMsg(`Osoba „${payload.full_name}“ byla přidána do seznamu osob žijících v bytě.`);
      } else {
        await updateResident(residentModal.id, payload);
        setMsg(`Údaje osoby „${payload.full_name}“ byly aktualizovány.`);
      }
      setResidentModal(null);
      setTimeout(() => setMsg(''), 4000);
      loadData();
      refreshDependents();
    } catch (err) {
      toast.error(`Chyba při ukládání osoby: ${err.message}`);
    }
  };

  const handleDeleteResident = async (res) => {
    if (!(await confirm({ title: 'Odebrat osobu', message: `Opravdu odebrat osobu „${res.full_name}“ ze seznamu osob v bytě?`, confirmLabel: 'Odebrat', danger: true }))) return;
    try {
      await deleteResident(res.id);
      setMsg(`Osoba „${res.full_name}“ byla odebrána.`);
      setTimeout(() => setMsg(''), 4000);
      loadData();
      refreshDependents();
    } catch (err) {
      toast.error(`Chyba při mazání osoby: ${err.message}`);
    }
  };

  const filteredResidents = (data.all_residents || []).filter(r =>
    residentAptFilter === 'all' ? true : String(r.apartment_id) === String(residentAptFilter)
  );

  return (
    <div className="space-y-6">
      {msg && <Notice kind="ok" onClose={() => setMsg('')}>{msg}</Notice>}
      {errorMsg && <Notice kind="bad" onClose={() => setErrorMsg('')}>{errorMsg}</Notice>}

      <div>
        <PageHeader
          title="Byty a vlastníci"
          meta="Jednotky, podlahové plochy, osoby v bytech a bankovní účty, ze kterých se hradí měsíční příspěvky"
          actions={
            <button onClick={handleOpenNew} className="btn">
              <Plus className="w-4 h-4" /> Přidat jednotku
            </button>
          }
        />
        <StatRow
          items={[
            { label: 'Jednotky v domě', value: data.count || data.apartments.length, note: 'bytové jednotky' },
            { label: 'Podlahová plocha', value: `${data.total_area_sqm} m²`, note: data.shares_source === 'declared' ? 'podíly jsou z prohlášení vlastníka' : 'základ podílů na společných částech' },
            { label: 'Nahlášené osoby', value: data.total_persons, note: 'základ pro vodu a osobové náklady' },
          ]}
        />
      </div>

      {data.shares_source === 'declared' && Math.abs(data.shares_total_percent - 100) > 0.01 && (
        <Notice kind="warn">Podíly jednotek dávají dohromady {data.shares_total_percent.toLocaleString('cs-CZ')} %, ne 100 %. Zkontrolujte je podle prohlášení vlastníka.</Notice>
      )}
      {data.shares_source === 'area' && data.shares_filled > 0 && (
        <Notice kind="warn">Podíl má vyplněný jen {data.shares_filled} z {data.apartments.length} jednotek, proto se zatím počítá podle podlahové plochy.</Notice>
      )}

      {/* Seznam bytů v kartách */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {data.apartments.map((apt) => (
          <div key={apt.id} className="panel p-5 flex flex-col justify-between">
            <div>
              <div className="flex items-start justify-between mb-3">
                <div className="flex items-center gap-3">
                  <UnitPlate n={apt.unit_number} size="lg" />
                  <div>
                    <h3 className="font-semibold text-fg text-base">{apt.designation}</h3>
                    <span className="text-xs text-fg-3">
                      Podlaží: {apt.floor === 0 ? 'Přízemí' : `${apt.floor}. patro`} • VS: <span className="font-mono font-medium text-fg">{apt.variable_symbol || '-'}</span>
                    </span>
                  </div>
                </div>

                <div className="flex items-center gap-1">
                  <button
                    onClick={() => handleOpenEdit(apt)}
                    className="icon-btn"
                    title="Upravit byt, účet a vlastníka"
                  >
                    <Edit3 className="w-4 h-4" />
                  </button>
                  {data.apartments.length > 1 && (
                    <button
                      onClick={() => handleDelete(apt.id, apt.unit_number)}
                      className="icon-btn is-danger"
                      title="Smazat jednotku"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  )}
                </div>
              </div>

              {/* Parametry jednotky */}
              <div className="grid grid-cols-3 gap-2 bg-surface-2 p-3 rounded-md border border-line/70 text-xs mb-4">
                <div>
                  <div className="text-fg-3">Plocha:</div>
                  <div className="font-semibold text-fg">{apt.area_sqm} m²</div>
                </div>
                <div>
                  <div className="text-fg-3">Podíl na domě:</div>
                  <div className="font-semibold text-accent">{apt.share_percent} %</div>
                </div>
                <div>
                  <div className="text-fg-3">Počet osob:</div>
                  <div className="font-semibold text-fg">{apt.persons_count} os.</div>
                </div>
              </div>

              {/* Vlastník a kontakty */}
              <div className="space-y-2 text-xs">
                <div className="flex items-center gap-2 text-fg font-medium">
                  <User className="w-4 h-4 text-fg-3 shrink-0" />
                  <span>{apt.owner_name}</span>
                </div>

                {apt.owner_phone && (
                  <div className="flex items-center gap-2 text-fg-2">
                    <Phone className="w-4 h-4 text-fg-3 shrink-0" />
                    <a href={`tel:${apt.owner_phone}`} className="hover:underline hover:text-accent">{apt.owner_phone}</a>
                  </div>
                )}

                {apt.owner_email && (
                  <div className="flex items-center gap-2 text-fg-2">
                    <Mail className="w-4 h-4 text-fg-3 shrink-0" />
                    <a href={`mailto:${apt.owner_email}`} className="hover:underline hover:text-accent">{apt.owner_email}</a>
                  </div>
                )}

                <div className="flex items-center gap-2 text-fg-2 bg-surface-2 p-2 rounded-md border border-line">
                  <CreditCard className="w-4 h-4 text-accent shrink-0" />
                  <div>
                    <span className="text-fg-3 text-2xs block">Účet pro úhradu příspěvků:</span>
                    <span className="font-mono font-semibold text-fg text-xs">{apt.owner_bank_account || 'Není zadán'}</span>
                  </div>
                </div>

                {apt.note && (
                  <div className="pt-2 border-t border-line text-fg-3 italic text-xs">
                    „{apt.note}“
                  </div>
                )}

                {/* Seznam osob žijících v tomto bytě */}
                <div className="pt-3 mt-3 border-t border-line/80 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-2xs font-semibold text-fg-2 flex items-center gap-1.5">
                      <Users className="w-3.5 h-3.5 text-accent" />
                      Osoby žijící v bytě ({(apt.residents || []).length})
                    </span>
                    <button
                      type="button"
                      onClick={() => handleOpenNewResident(apt.id)}
                      className="btn btn-ghost btn-sm"
                    >
                      <UserPlus className="w-3.5 h-3.5" /> Přidat osobu
                    </button>
                  </div>

                  {(apt.residents || []).length === 0 ? (
                    <div className="text-2xs text-fg-3 italic py-1">
                      Zatím nejsou evidovány žádné konkrétní osoby v bytě.
                    </div>
                  ) : (
                    <div className="space-y-1.5">
                      {(apt.residents || []).map((res) => {
                        const roleMeta = RESIDENT_ROLE_LABELS[res.role] || RESIDENT_ROLE_LABELS.other;
                        return (
                          <div
                            key={res.id}
                            onClick={() => handleOpenEditResident(res)}
                            className="group flex items-center justify-between gap-2 p-2 rounded-md bg-surface-2 hover:bg-surface-3 border border-line cursor-pointer"
                            title="Kliknutím upravíte údaje osoby"
                          >
                            <div className="min-w-0">
                              <div className="flex items-center gap-1.5 flex-wrap">
                                <span className="font-semibold text-fg text-xs">{res.full_name}</span>
                                <span className={`text-2xs ${roleMeta.cls}`}>
                                  {roleMeta.label}
                                </span>
                                {res.counts_for_services ? (
                                  <span
                                    className="inline-flex items-center gap-0.5 text-2xs text-fg-3"
                                    title="Započítává se do rozúčtování vody a služeb dle osob"
                                  >
                                    <Droplets className="w-2.5 h-2.5" /> Voda/služby
                                  </span>
                                ) : (
                                  <span className="text-3xs text-fg-3 italic">Nezapočítává se</span>
                                )}
                              </div>
                              {stayText(res) && (
                                <div className="text-2xs text-fg-3 mt-0.5">Pobyt: {stayText(res)}</div>
                              )}
                              {(res.phone || res.email || res.note) && (
                                <div className="text-2xs text-fg-3 truncate mt-0.5">
                                  {[res.phone, res.email, res.note].filter(Boolean).join(' • ')}
                                </div>
                              )}
                            </div>
                            <div className="flex items-center gap-1 shrink-0" onClick={(e) => e.stopPropagation()}>
                              <button
                                type="button"
                                onClick={() => handleOpenEditResident(res)}
                                className="icon-btn"
                                title="Upravit osobu"
                              >
                                <Edit3 className="w-3.5 h-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeleteResident(res)}
                                className="icon-btn is-danger"
                                title="Odebrat osobu"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* CELKOVÝ SEZNAM OSOB ŽIJÍCÍCH V BYTECH (EVIDENCE OBYVATEL DOMU) */}
      <div className="panel p-6 space-y-4">
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 pb-3 border-b border-line">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-semibold text-fg">
                Seznam osob žijících v bytech ({(data.all_residents || []).length} osob v domě)
              </h2>
            </div>
            <p className="text-xs text-fg-3 mt-0.5">
              Jmenná evidence vlastníků, členů domácnosti a nájemníků v domě. Vodu a služby dle osob rozúčtovává vyúčtování podle osoboměsíců (období „bydlí od – do“); počet osob u bytu se aktualizuje podle osob bydlících ke dnešku.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={residentAptFilter}
              onChange={(e) => setResidentAptFilter(e.target.value)}
              className="px-3 py-2 border border-line-strong rounded-md text-xs font-medium bg-surface text-fg-2"
            >
              <option value="all">Všechny byty ({(data.all_residents || []).length})</option>
              {data.apartments.map((a) => (
                <option key={a.id} value={a.id}>
                  Byt č. {a.unit_number} – {a.owner_name} ({(a.residents || []).length})
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => handleOpenNewResident(residentAptFilter !== 'all' ? Number(residentAptFilter) : null)}
              className="btn btn-primary"
            >
              <UserPlus className="w-4 h-4" /> Přidat osobu do bytu
            </button>
          </div>
        </div>

        <div
          className="overflow-x-auto max-w-full rounded-md border border-line"
          tabIndex={0}
          role="region"
          aria-labelledby={residentsCaptionId}
        >
          <table className="w-full text-left border-collapse text-xs">
            <caption id={residentsCaptionId} className="sr-only">
              Seznam osob žijících v bytech bytového domu SVJ
            </caption>
            <thead className="sticky top-0 z-10 bg-surface-2 text-fg-2 font-semibold text-2xs border-b border-line">
              <tr>
                <th scope="col" className="py-3 px-3 sticky left-0 z-20 bg-surface-2">Jméno a příjmení</th>
                <th scope="col" className="py-3 px-3">Byt</th>
                <th scope="col" className="py-3 px-3">Vztah k bytu</th>
                <th scope="col" className="py-3 px-3">Telefon a e-mail</th>
                <th scope="col" className="py-3 px-3 text-center">Započteno (voda/služby)</th>
                <th scope="col" className="py-3 px-3">Pobyt v bytě</th>
                <th scope="col" className="py-3 px-3">Poznámka</th>
                <th scope="col" className="py-3 px-3 text-right">Akce</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {filteredResidents.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-8 text-center text-fg-3 italic">
                    V tomto výběru nejsou evidovány žádné osoby.
                  </td>
                </tr>
              ) : (
                filteredResidents.map((res) => {
                  const roleMeta = RESIDENT_ROLE_LABELS[res.role] || RESIDENT_ROLE_LABELS.other;
                  return (
                    <tr
                      key={res.id}
                      onClick={() => handleOpenEditResident(res)}
                      className="hover:bg-surface-2 cursor-pointer"
                    >
                      <th scope="row" className="py-3 px-3 font-semibold text-fg sticky left-0 z-10 bg-surface">
                        {res.full_name}
                        {res.birth_year ? (
                          <span className="ml-1.5 text-2xs font-normal text-fg-3">(*{res.birth_year})</span>
                        ) : null}
                      </th>
                      <td className="py-3 px-3 font-semibold text-accent whitespace-nowrap">
                        <UnitPlate n={res.unit_number} />
                      </td>
                      <td className="py-3 px-3 whitespace-nowrap">
                        <span className={`text-2xs ${roleMeta.cls}`}>
                          {roleMeta.label}
                        </span>
                      </td>
                      <td className="py-3 px-3 text-fg-2">
                        <div>{res.phone || '—'}</div>
                        {res.email && <div className="text-2xs text-fg-3">{res.email}</div>}
                      </td>
                      <td className="py-3 px-3 text-center whitespace-nowrap">
                        {res.counts_for_services ? (
                          <span className="inline-flex items-center gap-1 text-2xs font-medium text-accent">
                            <Droplets className="w-3 h-3" /> Ano (1 os.)
                          </span>
                        ) : (
                          <span className="text-2xs text-fg-3">Ne</span>
                        )}
                      </td>
                      <td className="py-3 px-3 text-fg-2 whitespace-nowrap">
                        {stayText(res) || <span className="text-fg-3">neomezeně</span>}
                      </td>
                      <td className="py-3 px-3 text-fg-3">
                        {res.note || '—'}
                      </td>
                      <td className="py-3 px-3 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          onClick={() => handleOpenEditResident(res)}
                          className="icon-btn"
                          title="Upravit osobu"
                        >
                          <Edit3 className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteResident(res)}
                          className="icon-btn is-danger"
                          title="Odebrat osobu"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* KLÍČOVÝ MODUL: RYCHLÉ NASTAVENÍ BANKOVNÍCH ÚČTŮ PRO PŘÍSPĚVKY */}
      <div className="panel p-6 space-y-4">
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3 pb-3 border-b border-line">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-semibold text-fg">
                Symboly a účty pro párování plateb
              </h2>
            </div>
            <p className="text-xs text-fg-3 mt-0.5">
              Podle variabilního symbolu a účtu vlastníka import výpisu pozná, kterému bytu platba patří. Stačí vyplnit jedno z toho.
            </p>
          </div>

          <button
            type="button"
            onClick={handleSaveAllAccounts}
            disabled={savingAccounts}
            className="btn btn-primary shrink-0"
          >
            <Save className="w-4 h-4" />
            {savingAccounts ? 'Ukládám...' : 'Uložit symboly a účty'}
          </button>
        </div>

        <div className="flex flex-wrap items-end gap-3 text-xs">
          <label>
            <span className="block font-semibold text-fg-2 mb-1">Předpona symbolu</span>
            <input
              type="text"
              inputMode="numeric"
              value={vsPattern.prefix}
              onChange={(e) => setVsPattern({ ...vsPattern, prefix: e.target.value })}
              placeholder="např. číslo popisné"
              className="w-40 px-2.5 py-1.5 border border-line-strong rounded-md bg-surface"
            />
          </label>
          <label>
            <span className="block font-semibold text-fg-2 mb-1">Míst pro číslo jednotky</span>
            <select
              value={vsPattern.digits}
              onChange={(e) => setVsPattern({ ...vsPattern, digits: Number(e.target.value) })}
              className="px-2.5 py-1.5 border border-line-strong rounded-md bg-surface"
            >
              {[1, 2, 3, 4].map(n => <option key={n} value={n}>{n}</option>)}
            </select>
          </label>
          <button type="button" onClick={handleFillSymbols} className="btn btn-sm">Doplnit chybějící symboly</button>
          <span className="text-fg-3">
            Jednotka 5 dostane symbol {vsPattern.prefix.replace(/\D/g, '')}{'5'.padStart(vsPattern.digits, '0')}
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="bg-surface-2 text-fg-2 font-semibold text-2xs border-b border-line">
                <th className="py-2.5 px-3">Byt a vlastník</th>
                <th className="py-2.5 px-3">Číslo bankovního účtu (odesílatel plateb)</th>
                <th className="py-2.5 px-3 w-36">Variabilní symbol</th>
                <th className="py-2.5 px-3">Pravidlo párování</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {data.apartments.map((apt) => {
                const accVal = accountForm[apt.id]?.owner_bank_account ?? apt.owner_bank_account ?? '';
                const vsVal = accountForm[apt.id]?.variable_symbol ?? apt.variable_symbol ?? '';

                return (
                  <tr key={apt.id} className="hover:bg-surface-2/70 transition-colors">
                    <td className="py-3 px-3">
                      <div className="flex items-center gap-3">
                        <UnitPlate n={apt.unit_number} /> <span className="font-semibold text-fg text-ui">{apt.owner_name}</span>
                      </div>
                    </td>

                    <td className="py-3 px-3">
                      <input
                        type="text"
                        value={accVal}
                        onChange={(e) => handleAccountInputChange(apt.id, 'owner_bank_account', e.target.value)}
                        placeholder="např. 123456789/0100"
                        className="w-full max-w-xs px-2.5 py-1.5 font-mono text-xs border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 bg-surface"
                      />
                    </td>

                    <td className="py-3 px-3">
                      <input
                        type="text"
                        value={vsVal}
                        onChange={(e) => handleAccountInputChange(apt.id, 'variable_symbol', e.target.value)}
                        placeholder="např. 101"
                        className="w-32 px-2.5 py-1.5 font-mono text-xs border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 bg-surface text-center"
                      />
                    </td>

                    <td className="py-3 px-3">
                      {vsVal || accVal ? (
                        <span className="inline-flex items-center gap-1 text-2xs text-ok font-medium">
                          <CheckCircle2 className="w-3.5 h-3.5 text-ok" /> Páruje se {[vsVal && 'podle symbolu', accVal && 'podle účtu'].filter(Boolean).join(' a ')}
                        </span>
                      ) : (
                        <span className="text-fg-3 text-2xs italic">
                          Doplňte symbol nebo účet
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <div className="bg-surface-2 p-3 rounded-md border border-line text-2xs text-fg-2 flex items-start gap-2">
          <Info className="w-4 h-4 text-fg-3 shrink-0 mt-0.5" />
          <div>
            <strong>Přednost má symbol.</strong> Hledá se ve variabilním i specifickém symbolu platby. Bez symbolu rozhoduje účet, ze kterého platba přišla. Víc symbolů nebo účtů u jednoho bytu oddělte čárkou; pro QR platby se použije první symbol.
          </div>
        </div>
      </div>

      {/* Edit Modal */}
      {editModal && (
        <Overlay onClose={() => setEditModal(null)} label="Úprava bytu" className="flex items-center justify-center p-4">
          <div className="bg-surface rounded-md max-w-lg w-full p-6 border border-line my-8">
            <div className="flex justify-between items-center mb-4 pb-2 border-b border-line">
              <h3 className="text-lg font-semibold text-fg">
                {isNew ? 'Přidat novou jednotku' : `Úprava: ${editModal.designation}`}
              </h3>
              <button onClick={() => setEditModal(null)} className="icon-btn" aria-label="Zavřít">✕</button>
            </div>

            <form onSubmit={handleSave} className="space-y-4 text-xs">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Číslo jednotky / bytu</label>
                  <input
                    type="number"
                    value={editModal.unit_number}
                    onChange={(e) => setEditModal({ ...editModal, unit_number: parseInt(e.target.value) || 0 })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                    required
                  />
                </div>
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Podlaží (0 = přízemí)</label>
                  <input
                    type="number"
                    value={editModal.floor}
                    onChange={(e) => setEditModal({ ...editModal, floor: parseInt(e.target.value) || 0 })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  />
                </div>
              </div>

              <div>
                <label className="block font-semibold text-fg-2 mb-1">Název / Označení bytu</label>
                <input
                  type="text"
                  value={editModal.designation}
                  onChange={(e) => setEditModal({ ...editModal, designation: e.target.value })}
                  placeholder="např. Byt č. 1 (Přízemí vlevo)"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  required
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Podlahová plocha (m²)</label>
                  <input
                    type="number"
                    step="0.01"
                    value={editModal.area_sqm}
                    onChange={(e) => setEditModal({ ...editModal, area_sqm: parseFloat(e.target.value) || 0 })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                    required
                  />
                </div>
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Počet nahlášených osob</label>
                  <input
                    type="number"
                    min="1"
                    value={editModal.persons_count}
                    onChange={(e) => setEditModal({ ...editModal, persons_count: parseInt(e.target.value) || 1 })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                    required
                  />
                </div>
              </div>

              <div>
                <label className="block font-semibold text-fg-2 mb-1" htmlFor="apt-share">Podíl na společných částech</label>
                <input
                  id="apt-share"
                  type="text"
                  value={editModal.ownership_share || ''}
                  onChange={(e) => setEditModal({ ...editModal, ownership_share: e.target.value })}
                  placeholder="např. 653/10000 nebo 6,53 %"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                />
                <p className="text-2xs text-fg-3 mt-1">
                  Najdete ho v prohlášení vlastníka nebo v katastru. Použije se pro hlasování a rozúčtování, až ho budou mít všechny jednotky; do té doby platí podíl podle plochy.
                </p>
              </div>

              <div className="pt-2 border-t border-line">
                <h4 className="font-semibold text-fg mb-2">Vlastník jednotky</h4>
                <div className="space-y-3">
                  <div>
                    <label className="block font-semibold text-fg-2 mb-1">Jméno a příjmení vlastníka</label>
                    <input
                      type="text"
                      value={editModal.owner_name}
                      onChange={(e) => setEditModal({ ...editModal, owner_name: e.target.value })}
                      placeholder="např. Ing. Petr Novák"
                      className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                      required
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block font-semibold text-fg-2 mb-1">Telefon</label>
                      <input
                        type="text"
                        value={editModal.owner_phone}
                        onChange={(e) => setEditModal({ ...editModal, owner_phone: e.target.value })}
                        placeholder="+420 777 000 000"
                        className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                      />
                    </div>
                    <div>
                      <label className="block font-semibold text-fg-2 mb-1">E-mail</label>
                      <input
                        type="email"
                        value={editModal.owner_email}
                        onChange={(e) => setEditModal({ ...editModal, owner_email: e.target.value })}
                        placeholder="vlastnik@email.cz"
                        className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                      />
                    </div>
                  </div>

                  {/* BANKOVNÍ ÚČET PRO ÚHRADU PŘÍSPĚVKŮ */}
                  <div className="p-3 bg-surface-2 rounded-md border border-line space-y-2">
                    <label className="block font-semibold text-accent">
                      Bankovní účet odesílatele plateb (protiúčet pro příspěvky)
                    </label>
                    <input
                      type="text"
                      value={editModal.owner_bank_account}
                      onChange={(e) => setEditModal({ ...editModal, owner_bank_account: e.target.value })}
                      placeholder="např. 123456789/0100"
                      className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-mono bg-surface"
                    />
                    <p className="text-3xs text-fg-3">
                      Z tohoto účtu přichází měsíční příspěvky. Při importu výpisu z banky se platba z tohoto účtu automaticky zaúčtuje k tomuto bytu.
                    </p>
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block font-semibold text-fg-2 mb-1">Variabilní symbol (platby)</label>
                      <input
                        type="text"
                        value={editModal.variable_symbol}
                        onChange={(e) => setEditModal({ ...editModal, variable_symbol: e.target.value })}
                        placeholder="např. 101"
                        className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                      />
                    </div>
                    <div>
                      <label className="block font-semibold text-fg-2 mb-1">Poznámka</label>
                      <input
                        type="text"
                        value={editModal.note}
                        onChange={(e) => setEditModal({ ...editModal, note: e.target.value })}
                        placeholder="např. pronajatý byt"
                        className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                      />
                    </div>
                  </div>
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-4 border-t border-line">
                <button
                  type="button"
                  onClick={() => setEditModal(null)}
                  className="btn"
                >
                  Zrušit
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                >
                  <Save className="w-4 h-4" /> Uložit údaje
                </button>
              </div>
            </form>
          </div>
        </Overlay>
      )}

      {/* Modal: Přidat / Upravit osobu žijící v bytě */}
      {residentModal && (
        <Overlay onClose={() => setResidentModal(null)} label="Osoba žijící v bytě" className="flex items-center justify-center p-4">
          <div className="bg-surface rounded-md max-w-md w-full p-6 border border-line my-8">
            <div className="flex justify-between items-center mb-4 pb-2 border-b border-line">
              <h3 className="text-lg font-semibold text-fg flex items-center gap-2">
                <UserPlus className="w-5 h-5 text-accent" />
                {isNewResident ? 'Přidat osobu žijící v bytě' : `Úprava osoby: ${residentModal.full_name}`}
              </h3>
              <button onClick={() => setResidentModal(null)} className="icon-btn" aria-label="Zavřít">✕</button>
            </div>

            <form onSubmit={handleSaveResident} className="space-y-4 text-xs">
              <div>
                <label className="block font-semibold text-fg-2 mb-1">Bytová jednotka</label>
                <select
                  value={residentModal.apartment_id}
                  onChange={(e) => setResidentModal({ ...residentModal, apartment_id: Number(e.target.value) })}
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 bg-surface"
                  required
                >
                  {data.apartments.map((apt) => (
                    <option key={apt.id} value={apt.id}>
                      {apt.designation} — vlastník: {apt.owner_name}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block font-semibold text-fg-2 mb-1">Jméno a příjmení osoby *</label>
                <input
                  type="text"
                  value={residentModal.full_name}
                  onChange={(e) => setResidentModal({ ...residentModal, full_name: e.target.value })}
                  placeholder="např. Jana Nováková"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  required
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Vztah k bytu</label>
                  <select
                    value={residentModal.role}
                    onChange={(e) => setResidentModal({ ...residentModal, role: e.target.value })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 bg-surface"
                  >
                    <option value="owner">Vlastník / Spoluvlastník</option>
                    <option value="family">Člen domácnosti / Rodina</option>
                    <option value="tenant">Nájemník / Podnájemník</option>
                    <option value="other">Jiná osoba</option>
                  </select>
                </div>
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Rok narození (volitelné)</label>
                  <input
                    type="number"
                    min="1900"
                    max="2100"
                    value={residentModal.birth_year}
                    onChange={(e) => setResidentModal({ ...residentModal, birth_year: e.target.value })}
                    placeholder="např. 1988"
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Telefon</label>
                  <input
                    type="text"
                    value={residentModal.phone || ''}
                    onChange={(e) => setResidentModal({ ...residentModal, phone: e.target.value })}
                    placeholder="+420 777 000 000"
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">E-mail</label>
                  <input
                    type="email"
                    value={residentModal.email || ''}
                    onChange={(e) => setResidentModal({ ...residentModal, email: e.target.value })}
                    placeholder="osoba@email.cz"
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  />
                </div>
              </div>

              <div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block font-semibold text-fg-2 mb-1" htmlFor="resident-valid-from">Bydlí od (nastěhování)</label>
                    <input
                      id="resident-valid-from"
                      type="date"
                      value={residentModal.valid_from || ''}
                      onChange={(e) => setResidentModal({ ...residentModal, valid_from: e.target.value })}
                      className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-fg-2 mb-1" htmlFor="resident-valid-to">Bydlí do (odstěhování)</label>
                    <input
                      id="resident-valid-to"
                      type="date"
                      value={residentModal.valid_to || ''}
                      min={residentModal.valid_from || undefined}
                      onChange={(e) => setResidentModal({ ...residentModal, valid_to: e.target.value })}
                      className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                    />
                  </div>
                </div>
                <p className="text-2xs text-fg-3 mt-1">
                  Prázdné = bez omezení. Pro vyúčtování vody se osoba započte v každém měsíci, kdy v bytě bydlela aspoň jeden den (osoboměsíce).
                </p>
              </div>

              <div>
                <label className="block font-semibold text-fg-2 mb-1">Poznámka</label>
                <input
                  type="text"
                  value={residentModal.note || ''}
                  onChange={(e) => setResidentModal({ ...residentModal, note: e.target.value })}
                  placeholder="např. trvalý pobyt, kontaktní osoba, klíče od sklepa..."
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                />
              </div>

              <div className="p-3 rounded-md bg-surface-2 border border-line space-y-2">
                <label className="flex items-start gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={Boolean(residentModal.counts_for_services)}
                    onChange={(e) => setResidentModal({ ...residentModal, counts_for_services: e.target.checked ? 1 : 0 })}
                    className="mt-0.5 rounded border-line-strong text-accent focus:ring-accent/40"
                  />
                  <div>
                    <span className="font-semibold text-fg block">
                      Započítávat osobu do vyúčtování služeb a vody
                    </span>
                    <span className="text-2xs text-fg-2">
                      Osoba reálně v bytě bydlí a počítá se do celkového počtu osob v bytě.
                    </span>
                  </div>
                </label>

                <label className="flex items-center gap-2 cursor-pointer pt-1 border-t border-accent/30">
                  <input
                    type="checkbox"
                    checked={Boolean(residentModal.sync_persons_count)}
                    onChange={(e) => setResidentModal({ ...residentModal, sync_persons_count: e.target.checked })}
                    className="rounded border-line-strong text-accent focus:ring-accent/40"
                  />
                  <span className="text-2xs text-fg-2 font-medium">
                    Automaticky aktualizovat celkový počet osob u bytu dle tohoto seznamu
                  </span>
                </label>
              </div>

              <div className="flex justify-end gap-2 pt-3 border-t border-line">
                <button
                  type="button"
                  onClick={() => setResidentModal(null)}
                  className="btn"
                >
                  Zrušit
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                >
                  <Save className="w-4 h-4" /> Uložit osobu
                </button>
              </div>
            </form>
          </div>
        </Overlay>
      )}
    </div>
  );
}
