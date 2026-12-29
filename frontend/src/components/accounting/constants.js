// Sdílené konstanty a pomocné funkce účetního modulu

export const MONTH_NAMES_CS = ["", "Leden", "Únor", "Březen", "Duben", "Květen", "Červen", "Červenec", "Srpen", "Září", "Říjen", "Listopad", "Prosinec"];
export const EXPENSE_CATEGORIES = [
  { code: 'electricity', name: 'Účet 314 – Poskytnuté provozní zálohy: Elektřina společných prostor', shortName: 'Poskytnutá záloha – Elektřina společné prostory', account: '314', defaultKey: 'area_sqm' },
  { code: 'water', name: 'Účet 314 – Poskytnuté provozní zálohy: Vodné a stočné', shortName: 'Poskytnutá záloha – Vodné a stočné', account: '314', defaultKey: 'persons' },
  { code: 'material', name: 'Účet 501 – Spotřeba materiálu a drobného vybavení', shortName: 'Spotřeba materiálu a drobného vybavení', account: '501', defaultKey: 'repair_fund' },
  { code: 'repair_maintenance', name: 'Účet 511 – Opravy a udržování společných částí', shortName: 'Opravy a udržování společných částí', account: '511', defaultKey: 'repair_fund' },
  { code: 'inspection', name: 'Účet 518 – Ostatní služby: Revize a zákonné kontroly', shortName: 'Revize a zákonné kontroly', account: '518', defaultKey: 'repair_fund' },
  { code: 'services', name: 'Účet 518 – Ostatní služby (posudky, úklid, správa, odpad)', shortName: 'Ostatní služby (posudky, úklid, správa)', account: '518', defaultKey: 'repair_fund' },
  { code: 'insurance', name: 'Účet 549 – Jiné ostatní náklady: Pojištění bytového domu', shortName: 'Pojištění bytového domu', account: '549', defaultKey: 'repair_fund' },
  { code: 'bank_fee', name: 'Účet 549 – Jiné ostatní náklady: Bankovní poplatky', shortName: 'Bankovní poplatky', account: '549', defaultKey: 'repair_fund' }
];

export const fmt = (val) => {
  const num = Number(val || 0);
  return num.toLocaleString('cs-CZ', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
};

export const SOURCE_BADGES = {
  opening: { label: 'Počáteční stav', cls: 'text-fg-2' },
  prescription: { label: 'Předpis záloh', cls: 'text-fg-2' },
  payment: { label: 'Platba vlastníka', cls: 'text-fg-2' },
  expense: { label: 'Náklad / Faktura', cls: 'text-fg-2' },
  expense_refund: { label: 'Vratka nákladu', cls: 'text-fg-2' },
  fund_drawdown: { label: 'Čerpání fondu 955', cls: 'text-fg-2' },
  fund_drawdown_reversal: { label: 'Storno čerpání 955', cls: 'text-fg-2' },
  reimbursement: { label: 'Proplacení předsedovi', cls: 'text-fg-2' },
  advance_clearing: { label: 'Vypořádání záloh', cls: 'text-fg-2' },
  settlement: { label: 'Vyúčtování služeb', cls: 'text-fg-2' },
  manual: { label: 'Interní doklad', cls: 'text-fg-2' }
};

// Živý náhled nového zaúčtování MD / D v modalu úpravy účetního případu
export const getLiveAccountingPreview = (modal) => {
  if (!modal || !modal.form) return { md: '-', d: '-', label: '', extra: '' };
  const { type, form } = modal;
  if (type === 'payment') {
    return {
      md: '221',
      d: '311',
      label: 'MD 221 (Běžný účet v bance) / D 311 (Pohledávky za vlastníky – zálohy)',
      extra: 'Zaeviduje úhradu příspěvku u zvoleného bytu a měsíce v Přehledu úhrad.'
    };
  }
  if (type === 'expense') {
    const catObj = EXPENSE_CATEGORIES.find((c) => c.code === form.category) || EXPENSE_CATEGORIES[3];
    const targetAcc = catObj.account;
    const payAcc = form.payer === 'chairman' ? '325' : '221';
    const payAccName = form.payer === 'chairman' ? 'Závazky vůči předsedovi' : 'Běžný účet v bance';
    if (!form.is_income) {
      const extra =
        targetAcc === '314'
          ? 'Poskytnutá provozní záloha dodavateli v Aktivech (účet 314), k 31. 12. se automaticky převede do nákladů.'
          : 'Automatické čerpání dlouhodobé zálohy (fondu oprav): MD 955 / D 649';
      const reimbExtra =
        form.payer === 'chairman' && form.chairman_reimbursed
          ? ' + Proplacení předsedovi z BÚ: MD 325 / D 221'
          : '';
      return {
        md: targetAcc,
        d: payAcc,
        label: `MD ${targetAcc} (${catObj.shortName}) / D ${payAcc} (${payAccName})`,
        extra: extra + reimbExtra
      };
    } else {
      const extra =
        targetAcc === '314'
          ? 'Vratka přeplatku poskytnuté provozní zálohy na účtu 314'
          : 'Automatické snížení čerpání fondu oprav: MD 649 / D 955';
      return {
        md: payAcc,
        d: targetAcc,
        label: `MD ${payAcc} (${payAccName}) / D ${targetAcc} (Vratka – ${catObj.shortName})`,
        extra
      };
    }
  }
  if (type === 'prescription') {
    return {
      md: '311',
      d: '955',
      label: 'MD 311 (Pohledávky za vlastníky) / D 955 (Dlouhodobé zálohy – Fond oprav)',
      extra: 'Upraví měsíční předpis záloh pro vybraný byt.'
    };
  }
  if (type === 'opening') {
    return {
      md: '221',
      d: '961 / 955',
      label: 'MD 221 / D 961 a MD 961 / D 955 (Počáteční stav účtu a fondu oprav)',
      extra: 'Upraví počáteční stav bankovního účtu SVJ a fondu oprav.'
    };
  }
  if (type === 'manual') {
    return {
      md: form.debit_account,
      d: form.credit_account,
      label: `MD ${form.debit_account} / D ${form.credit_account} (Ruční interní doklad)`,
      extra: 'Přímé zaúčtování na zvolené syntetické účty MD a D.'
    };
  }
  return {
    md: modal.entry?.debit_account || '-',
    d: modal.entry?.credit_account || '-',
    label: `MD ${modal.entry?.debit_account} / D ${modal.entry?.credit_account}`,
    extra: ''
  };
};
