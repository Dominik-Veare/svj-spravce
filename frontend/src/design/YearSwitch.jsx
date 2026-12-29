import React from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';

/** Přepínač roku: ‹ 2026 › – obrysový, stejná výška jako .btn */
export default function YearSwitch({ year, onChange, label = 'Rok' }) {
  return (
    <div className="inline-flex items-center border border-line-strong rounded-md bg-surface h-9" role="group" aria-label={label}>
      <button
        type="button"
        onClick={() => onChange(year - 1)}
        className="px-1.5 h-full text-fg-3 hover:text-fg hover:bg-surface-2 rounded-l-md"
        aria-label="Předchozí rok"
      >
        <ChevronLeft className="w-4 h-4" />
      </button>
      <span className="px-2 text-ui font-semibold tabular-nums">{year}</span>
      <button
        type="button"
        onClick={() => onChange(year + 1)}
        className="px-1.5 h-full text-fg-3 hover:text-fg hover:bg-surface-2 rounded-r-md"
        aria-label="Další rok"
      >
        <ChevronRight className="w-4 h-4" />
      </button>
    </div>
  );
}
