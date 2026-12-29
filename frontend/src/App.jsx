import React, { useCallback, useEffect, useMemo, useState, useSyncExternalStore, lazy, Suspense } from 'react';
import { Menu, X } from 'lucide-react';

import ErrorBoundary from './components/ErrorBoundary';
import Dashboard from './components/Dashboard';
import Sidebar from './components/Sidebar';
import CommandPalette from './components/CommandPalette';
import ViewLoading from './components/ViewLoading';
import { getAlerts, getSVJ } from './api';
import { useApi } from './lib/useApi';
import { requestIntent } from './lib/intent';
import { ALL_SCREENS, resolveScreen } from './navigation';

// Obrazovky se načítají až při otevření
const PaymentsView = lazy(() => import('./components/PaymentsView'));
const DebtsView = lazy(() => import('./components/DebtsView'));
const ExpensesView = lazy(() => import('./components/ExpensesView'));
const SettlementView = lazy(() => import('./components/SettlementView'));
const AccountingView = lazy(() => import('./components/AccountingView'));
const ApartmentsView = lazy(() => import('./components/ApartmentsView'));
const MeetingsView = lazy(() => import('./components/MeetingsView'));
const ObligationsView = lazy(() => import('./components/ObligationsView'));
const DocumentsView = lazy(() => import('./components/DocumentsView'));
const InspectionsView = lazy(() => import('./components/InspectionsView'));
const SettingsView = lazy(() => import('./components/SettingsView'));

const VIEWS = {
  dashboard: Dashboard,
  payments: PaymentsView,
  debts: DebtsView,
  expenses: ExpensesView,
  settlement: SettlementView,
  accounting: AccountingView,
  apartments: ApartmentsView,
  meetings: MeetingsView,
  obligations: ObligationsView,
  documents: DocumentsView,
  inspections: InspectionsView,
  settings: SettingsView,
};

const screenFromHash = () => resolveScreen(window.location.hash.replace(/^#\/?/, ''));

// Menší okno: postranní panel se sám zúží na ikony
const NARROW = window.matchMedia('(width < 72rem)');
const subscribeNarrow = (cb) => {
  NARROW.addEventListener('change', cb);
  return () => NARROW.removeEventListener('change', cb);
};

export default function App() {
  const [screen, setScreen] = useState(screenFromHash);
  const [currentYear] = useState(new Date().getFullYear());
  const [menuOpen, setMenuOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const narrow = useSyncExternalStore(subscribeNarrow, () => NARROW.matches);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('svj_sidebar') === 'collapsed');

  const [darkMode, setDarkMode] = useState(() => {
    const saved = localStorage.getItem('svj_theme');
    if (saved) return saved === 'dark';
    return window.matchMedia('(prefers-color-scheme: dark)').matches;
  });

  useEffect(() => {
    document.documentElement.classList.toggle('dark', darkMode);
    localStorage.setItem('svj_theme', darkMode ? 'dark' : 'light');
  }, [darkMode]);

  useEffect(() => {
    localStorage.setItem('svj_sidebar', collapsed ? 'collapsed' : 'open');
  }, [collapsed]);

  // Obrazovka je v adrese (#/platby…): funguje Zpět a po obnovení zůstanete, kde jste byli
  useEffect(() => {
    const onHash = () => {
      setScreen(screenFromHash());
      window.scrollTo(0, 0);
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (!document.querySelector('dialog[open], .overlay')) setPaletteOpen(true);
      } else if (e.key === 'Escape') {
        setMenuOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const navigateTo = useCallback((target, intent) => {
    window.location.hash = `/${resolveScreen(target)}`;
    setMenuOpen(false);
    if (intent) requestIntent(intent);
  }, []);

  const { data: svj } = useApi('svj', getSVJ);
  // Připomínky se přepočítají i při přechodu mezi obrazovkami (po vyřízení věci zmizí číslo u modulu)
  const { data: alertsData } = useApi('alerts', getAlerts, [screen]);
  const alerts = useMemo(() => alertsData?.alerts || [], [alertsData]);
  const badges = useMemo(() => {
    const out = {};
    for (const a of alerts) {
      const id = resolveScreen(a.target);
      out[id] ??= { count: 0, bad: false };
      out[id].count += 1;
      out[id].bad ||= a.severity === 'bad';
    }
    return out;
  }, [alerts]);

  const View = VIEWS[screen];
  const sidebarProps = {
    screen,
    svj,
    badges,
    darkMode,
    onSelect: navigateTo,
    onToggleTheme: () => setDarkMode((d) => !d),
    onSearch: () => { setMenuOpen(false); setPaletteOpen(true); },
  };

  return (
    <div className="app-shell">
      <a href="#obsah" className="skip-link" onClick={(e) => { e.preventDefault(); document.getElementById('obsah')?.focus(); }}>
        Přejít na obsah
      </a>

      <aside className="no-print hidden md:block sticky top-0 h-dvh shrink-0">
        <Sidebar {...sidebarProps} collapsed={collapsed || narrow} onToggleCollapsed={narrow ? undefined : () => setCollapsed((c) => !c)} />
      </aside>

      {/* Úzké okno: horní lišta s výsuvným menu */}
      <header className="no-print md:hidden sticky top-0 z-40 flex items-center gap-3 h-14 px-4 bg-surface border-b border-line">
        <button type="button" onClick={() => setMenuOpen(true)} className="btn btn-ghost btn-icon -ml-2" aria-label="Otevřít menu" aria-expanded={menuOpen}>
          <Menu />
        </button>
        <span className="font-semibold">{ALL_SCREENS.find((s) => s.id === screen)?.label}</span>
      </header>
      {menuOpen && (
        <div className="no-print md:hidden overlay fixed inset-0 z-50" onClick={(e) => e.target === e.currentTarget && setMenuOpen(false)}>
          <div className="relative h-full w-72 max-w-[85vw]">
            <Sidebar {...sidebarProps} />
            <button type="button" onClick={() => setMenuOpen(false)} className="btn btn-ghost btn-icon absolute top-4 right-3" aria-label="Zavřít menu">
              <X />
            </button>
          </div>
        </div>
      )}

      <main id="obsah" tabIndex={-1} className="app-main">
        <ErrorBoundary key={screen}>
          <Suspense fallback={<ViewLoading />}>
            <View currentYear={currentYear} onNavigate={navigateTo} alerts={alerts} />
          </Suspense>
        </ErrorBoundary>
      </main>

      {paletteOpen && <CommandPalette onClose={() => setPaletteOpen(false)} onNavigate={navigateTo} />}
    </div>
  );
}
