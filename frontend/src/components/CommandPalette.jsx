import React, { useEffect, useRef, useState } from 'react';
import { CornerDownLeft, FileUp, Plus, Search } from 'lucide-react';
import { ALL_SCREENS } from '../navigation';

const plain = (s) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

const ACTIONS = [
  { id: 'new-payment', label: 'Zapsat platbu', screen: 'payments', icon: Plus, words: 'úhrada nová přidat' },
  { id: 'new-expense', label: 'Zadat výdaj', screen: 'expenses', icon: Plus, words: 'faktura náklad nový přidat' },
  { id: 'bank-import', label: 'Importovat výpis z banky', screen: 'payments', icon: FileUp, words: 'csv gpc kb výpis' },
];

/** Rychlé hledání (Ctrl+K): přejít na obrazovku nebo rovnou spustit častou akci. Hledá i bez diakritiky. */
export default function CommandPalette({ onClose, onNavigate }) {
  const ref = useRef(null);
  const [query, setQuery] = useState('');
  const [index, setIndex] = useState(0);

  useEffect(() => {
    const dlg = ref.current;
    if (dlg && !dlg.open) dlg.showModal();
    return () => dlg?.open && dlg.close();
  }, []);

  const words = plain(query).split(/\s+/).filter(Boolean);
  const match = (x) => words.every((w) => plain(`${x.label} ${x.group || ''} ${x.words || ''}`).includes(w));
  const items = [
    ...ACTIONS.filter(match).map((a) => ({ ...a, key: a.id, hint: 'Akce', run: () => onNavigate(a.screen, a.id) })),
    ...ALL_SCREENS.filter(match).map((s) => ({ ...s, key: s.id, hint: s.group || 'Obrazovka', run: () => onNavigate(s.id) })),
  ];
  const current = Math.min(index, Math.max(items.length - 1, 0));

  const choose = (item) => {
    if (!item) return;
    onClose();
    item.run();
  };
  const onKeyDown = (e) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (items.length) setIndex((current + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      choose(items[current]);
    }
  };

  return (
    <dialog
      ref={ref}
      aria-label="Rychlé hledání"
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onClick={(e) => e.target === ref.current && onClose()}
      className="no-print modal-window w-[calc(100%-2rem)] max-w-xl mx-auto mt-[12vh] p-0 overflow-hidden"
    >
      <div className="flex items-center gap-3 px-4 border-b border-line">
        <Search className="w-5 h-5 text-fg-3 shrink-0" aria-hidden="true" />
        <input
          autoFocus
          type="text"
          value={query}
          onChange={(e) => { setQuery(e.target.value); setIndex(0); }}
          onKeyDown={onKeyDown}
          placeholder="Kam chcete přejít nebo co udělat?"
          aria-label="Hledat obrazovku nebo akci"
          className="palette-input"
        />
      </div>
      <ul className="max-h-[50vh] overflow-y-auto p-2">
        {items.length === 0 && <li className="px-3 py-6 text-center text-sm text-fg-3">Nic takového tu není. Zkuste třeba „platby“ nebo „revize“.</li>}
        {items.map((item, i) => {
          const Icon = item.icon;
          return (
            <li key={item.key}>
              <button
                type="button"
                onClick={() => choose(item)}
                onMouseMove={() => setIndex(i)}
                ref={(el) => { if (i === current) el?.scrollIntoView({ block: 'nearest' }); }}
                className={`nav-item ${i === current ? 'is-current' : ''}`}
              >
                <Icon aria-hidden="true" />
                <span className="flex-1">{item.label}</span>
                {i === current ? <CornerDownLeft aria-hidden="true" /> : <span className="text-2xs text-fg-3">{item.hint}</span>}
              </button>
            </li>
          );
        })}
      </ul>
    </dialog>
  );
}
