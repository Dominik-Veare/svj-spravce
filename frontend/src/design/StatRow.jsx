import React from 'react';

// Tailwind potřebuje celé názvy tříd v kódu – proto pevná mapa podle počtu položek
// 5–6 čísel se do jednoho řádku vejde až na široké obrazovce (xl), do té doby 3 sloupce
const COLS = {
  1: 'min-[58rem]:grid-cols-1',
  2: 'min-[58rem]:grid-cols-2',
  3: 'min-[58rem]:grid-cols-3',
  4: 'min-[58rem]:grid-cols-4',
  5: 'md:grid-cols-3 xl:grid-cols-5',
  6: 'md:grid-cols-3 xl:grid-cols-6',
};
const DIVIDER = {
  lg: 'min-[58rem]:border-l',
  xl: 'xl:border-l',
};

const TONE = {
  accent: 'text-accent',
  ok: 'text-ok',
  warn: 'text-warn',
  bad: 'text-bad',
  muted: 'text-fg-3',
};

/**
 * Klíčová čísla obrazovky v jednom panelu, oddělená svislou linkou.
 *
 *   <StatRow items={[
 *     { label: 'Celkem', value: '12 300 Kč', note: '42 položek' },
 *     { label: 'K proplacení', value: '800 Kč', tone: 'warn', note: <span className="text-warn">…</span> },
 *     { label: 'Detail', value: '…', onClick: () => …, title: 'Přejít …' },
 *   ]} />
 *
 * tone = barva hodnoty (accent | ok | warn | bad | muted), noteTone = barva poznámky.
 */
export default function StatRow({ items, className = '' }) {
  const list = items.filter(Boolean);
  const divider = list.length >= 5 ? DIVIDER.xl : DIVIDER.lg;
  return (
    <div className={`panel overflow-hidden grid grid-cols-2 ${COLS[list.length] || 'min-[58rem]:grid-cols-4'} ${className}`}>
      {list.map((k, i) => {
        const Tag = k.onClick ? 'button' : 'div';
        return (
          <Tag
            key={k.key || k.label}
            type={k.onClick ? 'button' : undefined}
            onClick={k.onClick}
            title={k.title}
            aria-expanded={k.expanded}
            className={`text-left px-5 py-4 min-w-0 border-line ${i > 0 ? divider : ''} ${
              k.onClick ? 'hover:bg-surface-2 cursor-pointer' : ''
            } ${k.expanded ? 'bg-surface-2' : ''}`}
          >
            <div className="label">{k.label}</div>
            <div className={`mt-0.5 text-[21px] xl:text-[25px] leading-9 font-bold tracking-tight tabular-nums whitespace-nowrap ${TONE[k.tone] || ''}`}>
              {k.value}
            </div>
            {k.note != null && k.note !== '' && (
              <div className={`text-xs mt-0.5 truncate ${TONE[k.noteTone] || 'text-fg-3'}`}>{k.note}</div>
            )}
          </Tag>
        );
      })}
    </div>
  );
}
