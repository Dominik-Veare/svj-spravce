import {
  LayoutDashboard, Wallet, HandCoins, Receipt, FileCheck2, BookOpenText,
  Users, Gavel, CalendarCheck, FolderOpen, ShieldCheck, Settings,
} from 'lucide-react';

/** Všechny obrazovky aplikace – jediný zdroj pro postranní panel, rychlé hledání i adresu (#/…). */
export const NAV_GROUPS = [
  { items: [{ id: 'dashboard', label: 'Přehled', icon: LayoutDashboard }] },
  {
    label: 'Finance',
    items: [
      { id: 'payments', label: 'Předpisy a platby', icon: Wallet, words: 'úhrady zálohy matice příspěvky' },
      { id: 'debts', label: 'Dlužníci', icon: HandCoins, words: 'dluhy upomínky nedoplatky' },
      { id: 'expenses', label: 'Výdaje a faktury', icon: Receipt, words: 'náklady doklady dodavatelé' },
      { id: 'settlement', label: 'Roční vyúčtování', icon: FileCheck2, words: 'služby přeplatky rozúčtování' },
      { id: 'accounting', label: 'Účetní závěrka', icon: BookOpenText, words: 'účetnictví deník rozvaha výsledovka hlavní kniha' },
    ],
  },
  {
    label: 'Dům a lidé',
    items: [
      { id: 'apartments', label: 'Byty a vlastníci', icon: Users, words: 'osoby jednotky kontakty' },
      { id: 'meetings', label: 'Shromáždění', icon: Gavel, words: 'schůze hlasování zápis pozvánka per rollam' },
      { id: 'obligations', label: 'Kalendář povinností', icon: CalendarCheck, words: 'termíny lhůty' },
      { id: 'documents', label: 'Dokumenty', icon: FolderOpen, words: 'stanovy smlouvy přílohy' },
      { id: 'inspections', label: 'Revize a termíny', icon: ShieldCheck, words: 'kontroly závady hromosvod komín' },
    ],
  },
];

export const SETTINGS_ITEM = { id: 'settings', label: 'Nastavení', icon: Settings, words: 'zálohy zálohování párování ares banka' };

export const ALL_SCREENS = [...NAV_GROUPS.flatMap((g) => g.items.map((i) => ({ ...i, group: g.label }))), SETTINGS_ITEM];

const ALIASES = { system: 'settings', backup: 'settings', finance: 'payments', house: 'apartments' };

/** Převede cíl propojky (i starší názvy) na platnou obrazovku. */
export function resolveScreen(target) {
  const id = ALIASES[target] || target;
  return ALL_SCREENS.some((s) => s.id === id) ? id : 'dashboard';
}
