import React, { useState, useEffect } from 'react';
import { Save, Download, Upload, Search, Trash2 } from 'lucide-react';
import { getSVJ, updateSVJ, exportBackup, importBackup, fetchAres, resetAccountingData } from '../api';
import { toast } from '../ui/toast';
import { confirm } from '../ui/ConfirmDialog';
import { invalidate, invalidateFinance } from '../lib/useApi';
import { saveTextFile } from '../lib/desktop';

const START_MONTHS = ['', 'leden', 'únor', 'březen', 'duben', 'květen', 'červen', 'červenec', 'srpen', 'září', 'říjen', 'listopad', 'prosinec'];
import BackupPanel from './BackupPanel';
import BankRulesView from './BankRulesView';
import PageHeader from '../design/PageHeader';
import Notice from '../design/Notice';

const SECTIONS = [
  ['n-spolecenstvi', 'Údaje společenství'],
  ['n-predseda', 'Předseda'],
  ['n-stanovy', 'Předseda podle stanov'],
  ['n-stavy', 'Počáteční stavy'],
  ['n-zahajeni', 'Zahájení hospodaření'],
  ['n-preplatky', 'Přeplatky'],
  ['n-shromazdeni', 'Lhůty shromáždění'],
  ['n-dodavatele', 'Dodavatelé a splatnost'],
  ['n-pravidla', 'Pravidla párování'],
  ['n-zalohy', 'Zálohy dat'],
];

export default function SettingsView() {
  const [dirty, setDirty] = useState(false);
  const [svj, setSvj] = useState({
    name: '',
    ico: '',
    address: '',
    bank_account: '',
    bank_name: '',
    chairman_name: '',
    chairman_phone: '',
    chairman_email: '',
    chairman_bank_account: '',
    initial_repair_fund: 0,
    initial_bank_balance: 0,
    settlement_deadline: '30. dubna'
  });
  const [loading, setLoading] = useState(true);
  const [aresLoading, setAresLoading] = useState(false);
  const [error, setError] = useState('');

  const loadData = async () => {
    try {
      setLoading(true);
      const res = await getSVJ();
      setSvj(res);
      setDirty(false);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleFetchAres = async () => {
    const cleanIco = svj.ico ? svj.ico.replace(/\s+/g, '') : '';
    if (!cleanIco) {
      setError('Nejprve prosím zadejte IČO Vašeho SVJ.');
      return;
    }
    try {
      setAresLoading(true);
      setError('');
      const res = await fetchAres(cleanIco);
      setSvj(prev => ({
        ...prev,
        ico: res.ico,
        name: res.name || prev.name,
        address: res.address || prev.address
      }));
      setDirty(true);
      toast.success(`Údaje byly úspěšně načteny z registru ARES (MFČR)! ${res.legal_form ? `Právní forma: ${res.legal_form}.` : ''} Klikněte na „Uložit nastavení“ pro uložení změn.`);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setAresLoading(false);
    }
  };

  const handleSave = async (e) => {
    e.preventDefault();
    if (svj.surplus_handling === 'carry_over' && !(svj.surplus_resolution_ref || '').trim()) {
      toast.error('Převod přeplatků do dalšího roku vyžaduje dohodu / usnesení – vyplňte odkaz na usnesení.');
      return;
    }
    try {
      const saved = await updateSVJ({
        ...svj,
        operations_start_date: svj.operations_start_date || '',
        operations_start_month: svj.operations_start_month || null,
      });
      setSvj(saved);
      setDirty(false);
      toast.success('Údaje SVJ byly úspěšně uloženy.');
      // Datum zahájení a režim přeplatků mění platby, vyúčtování i účetnictví
      invalidate('svj');
      invalidateFinance();
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  const handleExportBackup = async () => {
    try {
      const data = await exportBackup();
      const saved = await saveTextFile(
        `svj_zaloha_${new Date().toISOString().split('T')[0]}.json`,
        JSON.stringify(data, null, 2),
        'application/json'
      );
      if (!saved) return; // uživatel zrušil dialog „Uložit jako“
      toast.success('Záloha databáze byla uložena do vašeho počítače.');
    } catch (err) {
      toast.error(`Chyba při exportu: ${err.message}`);
    }
  };

  const handleImportBackup = async (e) => {
    const input = e.target;
    const file = input.files[0];
    if (!file) return;

    if (!(await confirm({ title: 'Obnovit ze zálohy', message: 'UPOZORNĚNÍ: Obnovením ze zálohy budou stávající data v programu přepsána daty ze souboru. Přejete si pokračovat?', confirmLabel: 'Obnovit a přepsat data', danger: true }))) {
      input.value = '';
      return;
    }

    const reader = new FileReader();
    reader.onload = async (evt) => {
      try {
        const json = JSON.parse(evt.target.result);
        await importBackup(json);
        toast.success('Záloha byla úspěšně obnovena!');
        loadData();
        invalidate();
      } catch (err) {
        toast.error(`Chyba při importu zálohy: ${err.message}`);
      }
    };
    reader.readAsText(file);
    input.value = '';
  };

  const handleCleanData = async () => {
    if ((await confirm({ title: 'Vymazat účetní data', message: 'Opravdu chcete vymazat všechna účetní data (platby, náklady, ruční účetní doklady a počáteční finanční zůstatky)?\n\nÚdaje o právnické osobě (SVJ, IČO, účet, předseda) i o všech bytech (vlastníci, plochy, účty, VS) zůstanou plně zachovány.', confirmLabel: 'Vymazat účetní data', danger: true }))) {
      try {
        await resetAccountingData();
        toast.success('Všechna účetní data byla vymazána. Údaje o SVJ a bytech zůstaly zachovány; záloha před vymazáním je ve složce zalohy.');
        loadData();
        invalidate();
      } catch (err) {
        toast.error(`Chyba: ${err.message}`);
      }
    }
  };

  return (
    <div className="space-y-6">
      {error && <Notice kind="bad" onClose={() => setError('')}>{error}</Notice>}

      <PageHeader
        title="Nastavení"
        meta="Údaje domu, lhůty, párování plateb a zálohy"
      />

      <div className="settings-layout">
      <nav className="settings-nav" aria-label="Části nastavení">
        {SECTIONS.map(([id, label]) => (
          <button key={id} type="button" onClick={() => document.getElementById(id)?.scrollIntoView({ block: 'start' })}>{label}</button>
        ))}
      </nav>
      <div className="min-w-0 space-y-6">
        <form onSubmit={handleSave} onChange={() => setDirty(true)} className="space-y-6 text-xs">
          <section id="n-spolecenstvi" className="panel settings-section space-y-4">
          <h2>Údaje společenství</h2>
          {/* IČO s tlačítkem ARES */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 ">
            <div>
              <label className="block font-semibold text-fg mb-1">
                IČO společenství
              </label>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={svj.ico}
                  onChange={(e) => setSvj({ ...svj, ico: e.target.value })}
                  placeholder="např. 12345678"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-mono font-semibold"
                />
                <button
                  type="button"
                  onClick={handleFetchAres}
                  disabled={aresLoading}
                  className="btn shrink-0"
                  title="Načte oficiální název a adresu SVJ ze státního registru ARES (MFČR)"
                >
                  <Search className="w-3.5 h-3.5" />
                  {aresLoading ? 'Načítám...' : 'Načíst z ARES'}
                </button>
              </div>
              <span className="text-2xs text-fg-3 mt-1 block">
                Zadejte IČO a klikněte na <strong>Načíst z ARES</strong> pro automatické doplnění údajů.
              </span>
            </div>

            <div>
              <label className="block font-semibold text-fg mb-1">
                Oficiální sídlo / adresa domu
              </label>
              <input
                type="text"
                value={svj.address}
                onChange={(e) => setSvj({ ...svj, address: e.target.value })}
                placeholder="Květinová 12, 130 00 Praha 3"
                className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
              />
              <span className="text-2xs text-fg-3 mt-1 block">
                Ulice, číslo popisné/orientační, PSČ a město
              </span>
            </div>
          </div>

          <div>
            <label className="block font-semibold text-fg-2 mb-1">Oficiální název SVJ</label>
            <input
              type="text"
              value={svj.name}
              onChange={(e) => setSvj({ ...svj, name: e.target.value })}
              className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-semibold"
              required
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block font-semibold text-fg-2 mb-1">Číslo bankovního účtu SVJ (pro platby vlastníků)</label>
              <input
                type="text"
                value={svj.bank_account}
                onChange={(e) => setSvj({ ...svj, bank_account: e.target.value })}
                placeholder="123456789/0800"
                className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-mono font-semibold"
                required
              />
            </div>
            <div>
              <label className="block font-semibold text-fg-2 mb-1">Název banky</label>
              <input
                type="text"
                value={svj.bank_name}
                onChange={(e) => setSvj({ ...svj, bank_name: e.target.value })}
                placeholder="např. Banka Vzor, a.s."
                className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
              />
            </div>
          </div>
          </section>

          <section id="n-predseda" className="panel settings-section">
            <h2 className="mb-1">Předseda a statutární orgán</h2>
            <div className="mb-3 max-w-sm">
              <label className="block font-semibold text-fg-2 mb-1" htmlFor="svj-statutory-body">Statutární orgán</label>
              <select
                id="svj-statutory-body"
                value={svj.statutory_body || 'chairman'}
                onChange={(e) => setSvj({ ...svj, statutory_body: e.target.value })}
                className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface"
              >
                <option value="chairman">Předseda společenství</option>
                <option value="committee">Výbor (jedná předseda výboru)</option>
              </select>
              <p className="text-xs text-fg-3 mt-1">Podle toho se podepisují pozvánky, zápisy, vyúčtování a výzvy k úhradě.</p>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="block font-semibold text-fg-2 mb-1">Jméno a příjmení předsedy</label>
                <input
                  type="text"
                  value={svj.chairman_name}
                  onChange={(e) => setSvj({ ...svj, chairman_name: e.target.value })}
                  placeholder="Jan Novák"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-medium"
                />
              </div>
              <div>
                <label className="block font-semibold text-fg-2 mb-1">Telefon předsedy</label>
                <input
                  type="text"
                  value={svj.chairman_phone}
                  onChange={(e) => setSvj({ ...svj, chairman_phone: e.target.value })}
                  placeholder="+420 777 123 456"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                />
              </div>
              <div>
                <label className="block font-semibold text-fg-2 mb-1">E-mail předsedy</label>
                <input
                  type="email"
                  value={svj.chairman_email}
                  onChange={(e) => setSvj({ ...svj, chairman_email: e.target.value })}
                  placeholder="predseda@dum.cz"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                />
              </div>
              <div className="sm:col-span-3">
                <label className="block font-semibold text-fg-2 mb-1" htmlFor="svj-chairman-account">Bankovní účet předsedy</label>
                <input
                  id="svj-chairman-account"
                  type="text"
                  value={svj.chairman_bank_account ?? ''}
                  onChange={(e) => setSvj({ ...svj, chairman_bank_account: e.target.value })}
                  placeholder="např. 123456789/0100, více účtů oddělte čárkou"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-mono"
                />
                <p className="text-xs text-fg-3 mt-1">
                  Převody z účtu SVJ na tento účet import zapíše jako proplacení výdajů předsedy. Když je pole prázdné, řídí se jménem ve výpisu.
                </p>
              </div>
            </div>
          </section>

          {/* Stanovy – funkční období a limit samostatného rozhodování předsedy */}
          <section id="n-stanovy" className="panel settings-section">
            <h2 className="mb-1">Předseda podle stanov</h2>
            <p className="text-fg-3 mb-2">
              Funkční období předsedy hlídá Kalendář povinností – upozorní 6 měsíců před koncem.
              Nad limit v jednotlivém případě rozhoduje shromáždění; pod limitem jen výdaj krytý schváleným rozpočtem nebo havárie. Přesná pravidla najdete ve svých stanovách.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
              <div>
                <label className="block font-semibold text-fg-2 mb-1" htmlFor="svj-chairman-term-start">Začátek funkčního období</label>
                <input
                  id="svj-chairman-term-start"
                  type="date"
                  value={svj.chairman_term_start || ''}
                  onChange={(e) => setSvj({ ...svj, chairman_term_start: e.target.value })}
                  className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface text-fg"
                />
              </div>
              <div>
                <label className="block font-semibold text-fg-2 mb-1" htmlFor="svj-chairman-term-years">Délka období (let)</label>
                <input
                  id="svj-chairman-term-years"
                  type="number"
                  min="1"
                  max="20"
                  step="1"
                  value={svj.chairman_term_years ?? 5}
                  onChange={(e) => {
                    const v = parseInt(e.target.value, 10);
                    setSvj({ ...svj, chairman_term_years: Number.isFinite(v) ? Math.min(20, Math.max(1, v)) : 5 });
                  }}
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-semibold"
                />
              </div>
              <div>
                <label className="block font-semibold text-fg-2 mb-1" htmlFor="svj-chairman-limit">Limit výdajů předsedy (Kč, 0 = nehlídat)</label>
                <input
                  id="svj-chairman-limit"
                  type="number"
                  min="0"
                  step="1000"
                  value={svj.chairman_spending_limit ?? 0}
                  onChange={(e) => {
                    const v = parseFloat(e.target.value);
                    setSvj({ ...svj, chairman_spending_limit: Number.isFinite(v) ? Math.max(0, v) : 0 });
                  }}
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-semibold"
                />
              </div>
            </div>
          </section>

          <section id="n-stavy" className="panel settings-section">
            <h2 className="mb-1">Počáteční finanční stavy účtů</h2>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="block font-semibold text-fg-2 mb-1">Počáteční stav Fondu oprav (Kč)</label>
                <input
                  type="number"
                  step="0.01"
                  value={svj.initial_repair_fund}
                  onChange={(e) => setSvj({ ...svj, initial_repair_fund: parseFloat(e.target.value) || 0 })}
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-semibold"
                />
              </div>
              <div>
                <label className="block font-semibold text-fg-2 mb-1">Počáteční zůstatek na účtu (Kč)</label>
                <input
                  type="number"
                  step="0.01"
                  value={svj.initial_bank_balance}
                  onChange={(e) => setSvj({ ...svj, initial_bank_balance: parseFloat(e.target.value) || 0 })}
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-semibold"
                />
              </div>
              <div>
                <label className="block font-semibold text-fg-2 mb-1">Termín předání vyúčtování</label>
                <input
                  type="text"
                  value={svj.settlement_deadline}
                  onChange={(e) => setSvj({ ...svj, settlement_deadline: e.target.value })}
                  placeholder="30. dubna"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                />
              </div>
            </div>
          </section>

          {/* Zahájení hospodaření (rok/měsíc zahájení pro předpisy, platby a vyúčtování) */}
          <section id="n-zahajeni" className="panel settings-section">
            <h2 className="mb-1">Zahájení hospodaření SVJ</h2>
            <p className="text-fg-3 mb-2">
              Měsíce před zahájením netvoří dluh. Bez data se rok zahájení odvodí z nejstarší platby / výdaje (jinak aktuální rok).
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
              <div>
                <label className="block font-semibold text-fg-2 mb-1" htmlFor="svj-start-date">Datum zahájení</label>
                <div className="flex gap-1">
                  <input
                    id="svj-start-date"
                    type="date"
                    value={svj.operations_start_date || ''}
                    onChange={(e) => {
                      const v = e.target.value;
                      // Nové datum → měsíc zahájení podle data (lze přepsat níže); vymazání → odvodit z dat
                      setSvj({ ...svj, operations_start_date: v, operations_start_month: v ? Number(v.slice(5, 7)) : null });
                    }}
                    className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface text-fg"
                  />
                  {svj.operations_start_date && (
                    <button
                      type="button"
                      onClick={() => {
                        setSvj({ ...svj, operations_start_date: '', operations_start_month: null });
                        setDirty(true);
                      }}
                      className="btn btn-ghost btn-sm"
                      title="Vymazat datum zahájení (rok se odvodí z dat)"
                    >
                      Vymazat
                    </button>
                  )}
                </div>
              </div>
              <div>
                <label className="block font-semibold text-fg-2 mb-1" htmlFor="svj-start-month">První měsíc plateb (jen v roce zahájení)</label>
                <select
                  id="svj-start-month"
                  value={svj.operations_start_month || ''}
                  onChange={(e) => setSvj({ ...svj, operations_start_month: e.target.value ? Number(e.target.value) : null })}
                  className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface text-fg"
                >
                  <option value="">dle data zahájení</option>
                  {START_MONTHS.slice(1).map((name, i) => (
                    <option key={i + 1} value={i + 1}>{name}</option>
                  ))}
                </select>
              </div>
            </div>
          </section>

          {/* Přeplatky ze služeb (zákon č. 67/2013 Sb.) */}
          <section id="n-preplatky" className="panel settings-section">
            <h2 className="mb-1">Přeplatky z vyúčtování služeb</h2>
            <p className="text-fg-3 mb-2">
              Podle zákona č. 67/2013 Sb. se přeplatek vrací do 4 měsíců od doručení vyúčtování, pokud se SVJ s vlastníky nedohodne jinak.
              Příspěvky do fondu oprav se nevracejí.
            </p>
            <div className="space-y-2" role="radiogroup" aria-label="Nakládání s přeplatky">
              <label className="flex items-start gap-2 cursor-pointer">
                <input
                  type="radio"
                  name="surplus_handling"
                  value="refund"
                  checked={(svj.surplus_handling || 'refund') === 'refund'}
                  onChange={() => setSvj({ ...svj, surplus_handling: 'refund' })}
                  className="mt-0.5"
                />
                <span>
                  <span className="font-semibold text-fg">Vracet vlastníkům</span>
                  <span className="text-fg-3"> – do 4 měsíců od doručení vyúčtování na účet vlastníka (výchozí dle zákona).</span>
                </span>
              </label>
              <label className="flex items-start gap-2 cursor-pointer">
                <input
                  type="radio"
                  name="surplus_handling"
                  value="carry_over"
                  checked={svj.surplus_handling === 'carry_over'}
                  onChange={() => setSvj({ ...svj, surplus_handling: 'carry_over' })}
                  className="mt-0.5"
                />
                <span>
                  <span className="font-semibold text-fg">Převádět do dalšího roku</span>
                  <span className="text-fg-3"> – jen na základě dohody / usnesení shromáždění; výsledek se započte ve vyúčtování dalšího roku.</span>
                </span>
              </label>
              {svj.surplus_handling === 'carry_over' && (
                <div>
                  <label className="block font-semibold text-fg-2 mb-1" htmlFor="svj-surplus-ref">Odkaz na usnesení / dohodu</label>
                  <input
                    id="svj-surplus-ref"
                    type="text"
                    value={svj.surplus_resolution_ref || ''}
                    onChange={(e) => setSvj({ ...svj, surplus_resolution_ref: e.target.value })}
                    placeholder="např. usnesení shromáždění ze dne 15. 3. 2026, bod 4"
                    className="w-full px-3 py-2 border border-line-strong rounded-md bg-surface text-fg"
                    required
                  />
                </div>
              )}
            </div>
          </section>

          {/* Lhůty shromáždění (výchozí dle občanského zákoníku; stanovy mohou určit jinak) */}
          <section id="n-shromazdeni" className="panel settings-section">
            <h2 className="mb-1">Shromáždění vlastníků – lhůty</h2>
            <p className="text-fg-3 mb-2">
              Výchozí hodnoty podle občanského zákoníku: pozvánka nejméně 15 dní předem, zápis do 30 dní. Pokud stanovy určují jinak, upravte je.
              Odkaz na usnesení o převodu přeplatků lze převzít přímo ze schváleného bodu v části Shromáždění.
              Podle stanov: náhradní shromáždění (když původní není usnášeníschopné) se koná do 15 dní a stačí mu přítomnost
              vlastníků s alespoň 51 % všech hlasů; per rollam se vlastník vyjadřuje do 15 dnů od doručení výzvy.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              {[
                ['meeting_invitation_days', 'Pozvánka nejméně (dní předem)', 15],
                ['meeting_minutes_days', 'Zápis vyhotovit do (dní)', 30],
                ['substitute_meeting_days', 'Náhradní shromáždění konat do (dní od původního)', 15],
                ['per_rollam_response_days', 'Per rollam – lhůta pro vyjádření (dní)', 15],
              ].map(([key, label, def]) => (
                <div key={key}>
                  <label className="block font-semibold text-fg-2 mb-1" htmlFor={`svj-${key}`}>{label}</label>
                  <input
                    id={`svj-${key}`}
                    type="number"
                    min="0"
                    max="365"
                    step="1"
                    value={svj[key] ?? def}
                    onChange={(e) => {
                      const v = parseInt(e.target.value, 10);
                      setSvj({ ...svj, [key]: Number.isFinite(v) ? Math.min(365, Math.max(0, v)) : def });
                    }}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-semibold"
                  />
                </div>
              ))}
              <div>
                <label className="block font-semibold text-fg-2 mb-1" htmlFor="svj-substitute_quorum_percent">
                  Náhradní shromáždění usnášeníschopné od (% všech hlasů)
                </label>
                <input
                  id="svj-substitute_quorum_percent"
                  type="number"
                  min="1"
                  max="100"
                  step="0.01"
                  value={svj.substitute_quorum_percent ?? 51}
                  onChange={(e) => {
                    const v = parseFloat(e.target.value);
                    setSvj({ ...svj, substitute_quorum_percent: Number.isFinite(v) ? Math.min(100, Math.max(0.01, v)) : 51 });
                  }}
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-semibold"
                />
              </div>
            </div>
          </section>

          <section id="n-dodavatele" className="panel settings-section">
            <div className="flex justify-between items-center mb-2">
              <div>
                <h2 className="mb-1">Bankovní účty dodavatelů pro automatické párování</h2>
                <p className="text-xs text-fg-3">
                  Odchozí platby na tyto účty z výpisu se automaticky zaúčtují do příslušných kategorií.
                </p>
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              <div>
                <label className="block font-semibold text-fg-2 mb-1">
                  Dodavatel elektřiny
                </label>
                <input
                  type="text"
                  value={svj.supplier_electricity_name ?? ''}
                  onChange={(e) => setSvj({ ...svj, supplier_electricity_name: e.target.value })}
                  placeholder="Název dodavatele"
                  aria-label="Dodavatel elektřiny – název"
                  className="w-full px-3 py-2 mb-1.5 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                />
                <input
                  type="text"
                  value={svj.supplier_electricity_account ?? ''}
                  aria-label="Dodavatel elektřiny – číslo účtu"
                  onChange={(e) => setSvj({ ...svj, supplier_electricity_account: e.target.value })}
                  placeholder="číslo účtu/kód banky"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-mono"
                />
                <span className="text-2xs text-fg-3 mt-0.5 block">Kategorie: Elektřina spol. prostor</span>
              </div>
              <div>
                <label className="block font-semibold text-fg-2 mb-1">
                  Dodavatel vody
                </label>
                <input
                  type="text"
                  value={svj.supplier_water_name ?? ''}
                  onChange={(e) => setSvj({ ...svj, supplier_water_name: e.target.value })}
                  placeholder="Název dodavatele"
                  aria-label="Dodavatel vody – název"
                  className="w-full px-3 py-2 mb-1.5 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                />
                <input
                  type="text"
                  value={svj.supplier_water_account ?? ''}
                  aria-label="Dodavatel vody – číslo účtu"
                  onChange={(e) => setSvj({ ...svj, supplier_water_account: e.target.value })}
                  placeholder="číslo účtu/kód banky"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-mono"
                />
                <span className="text-2xs text-fg-3 mt-0.5 block">Kategorie: Vodné a stočné</span>
              </div>
              <div>
                <label className="block font-semibold text-fg-2 mb-1">
                  Poplatek za vedení účtu
                </label>
                <div className="relative">
                  <input
                    type="number"
                    step="1"
                    value={svj.bank_monthly_fee ?? 0}
                    onChange={(e) => setSvj({ ...svj, bank_monthly_fee: parseFloat(e.target.value) || 0 })}
                    placeholder="0"
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-semibold pr-8"
                  />
                  <span className="absolute right-3 top-2 text-xs text-fg-3 font-medium">Kč</span>
                </div>
                <span className="text-2xs text-fg-3 mt-0.5 block">Ostatní odchozí platby = Provozní náklady</span>
              </div>
              <div>
                <label className="block font-semibold text-fg-2 mb-1">
                  Den splatnosti předpisu
                </label>
                <input
                  type="number"
                  min="1"
                  max="31"
                  step="1"
                  value={svj.payment_due_day ?? 20}
                  onChange={(e) => {
                    const v = parseInt(e.target.value, 10);
                    setSvj({ ...svj, payment_due_day: Number.isFinite(v) ? Math.min(31, Math.max(1, v)) : 20 });
                  }}
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-semibold"
                />
                <span className="text-2xs text-fg-3 mt-0.5 block">Do kterého dne v měsíci má vlastník zaplatit (pro Dlužníky a upomínky)</span>
              </div>
            </div>
          </section>

          <div className={`save-bar ${dirty ? 'is-dirty' : ''}`}>
            <span className="text-ui text-fg-2" aria-live="polite">{dirty ? 'Máte neuložené změny.' : 'Všechno je uložené.'}</span>
            <button type="submit" className="btn btn-primary">
              <Save className="w-4 h-4" /> Uložit nastavení
            </button>
          </div>
        </form>

      {/* Pravidla párování bankovních plateb */}
      <div id="n-pravidla" className="settings-anchor"><BankRulesView /></div>

      {/* Zálohování & Bezpečnost dat */}
      <div id="n-zalohy" className="panel settings-anchor p-6 space-y-4">
        <div className="pb-3 border-b border-line">
          <div>
            <h2 className="text-base font-semibold text-fg">Zálohování a obnova dat</h2>
            <p className="text-xs text-fg-3">
              Všechna data jsou uložena výhradně na vašem počítači v databázi SQLite (soubor svj_data.db).
            </p>
          </div>
        </div>

        <BackupPanel />

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
          {/* Export zálohy */}
          <div className="border border-line rounded-md p-5 bg-surface-2/50 flex flex-col justify-between space-y-4">
            <div>
              <div className="flex items-center gap-2 font-semibold text-fg text-sm mb-1">
                <Download className="w-4 h-4 text-accent" /> Stáhnout kompletní zálohu
              </div>
              <p className="text-xs text-fg-3">
                Stáhne jeden přehledný JSON soubor obsahující všechny byty, vlastníky, předpisy, platby i faktury. Můžete si jej uložit na flash disk nebo do cloudu.
              </p>
            </div>
            <button
              onClick={handleExportBackup}
              className="btn w-full justify-center"
            >
              <Download className="w-4 h-4 text-accent" /> Stáhnout zálohu do PC (.json)
            </button>
          </div>

          {/* Obnova ze zálohy */}
          <div className="border border-line rounded-md p-5 bg-surface-2/50 flex flex-col justify-between space-y-4">
            <div>
              <div className="flex items-center gap-2 font-semibold text-fg text-sm mb-1">
                <Upload className="w-4 h-4 text-accent" /> Obnovit data ze zálohy
              </div>
              <p className="text-xs text-fg-3">
                Nahraje dříve uložený záložní soubor a obnoví kompletní stav všech tabulek a záznamů.
              </p>
            </div>
            <label className="btn w-full justify-center cursor-pointer">
              <Upload className="w-4 h-4 text-accent" /> Vybrat soubor zálohy...
              <input
                type="file"
                accept=".json"
                onChange={handleImportBackup}
                className="hidden"
              />
            </label>
          </div>
        </div>

        {/* Vymazání účetních dat */}
        <div className="pt-4 border-t border-line space-y-3">
          <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 bg-bad-soft/40 p-4 rounded-md border border-bad/30">
            <div>
              <h4 className="font-semibold text-bad text-xs flex items-center gap-1.5">
                <Trash2 className="w-3.5 h-3.5 text-bad" /> Reset účetních dat (ponechat údaje o SVJ a bytech)
              </h4>
              <p className="text-2xs text-fg-3">
                Vymaže všechny platby, náklady, ruční doklady a vynuluje počáteční zůstatky. Údaje o PO (SVJ, IČO, účet, předseda) i o všech bytech zůstanou zachovány.
              </p>
            </div>
            <button
              onClick={handleCleanData}
              className="btn btn-danger-solid shrink-0"
            >
              Vymazat všechna účetní data
            </button>
          </div>
        </div>
      </div>
      </div>
      </div>
    </div>
  );
}
