import React from 'react';
import { Printer, Download } from 'lucide-react';
import PageHeader from '../../design/PageHeader';
import YearSwitch from '../../design/YearSwitch';

/** Hlavička účetnictví: přepínač období, výběr roku, export CSV, tisk. */
export default function AccountingHeader({
  year,
  setYear,
  periodMode,
  setPeriodMode,
  data,
  setPrintMode,
  handleExportCsv,
}) {
  const seg = (active) =>
    `px-2.5 h-full text-ui ${active ? 'bg-accent-soft text-accent font-semibold' : 'text-fg-2 hover:text-fg hover:bg-surface-2'}`;

  return (
    <PageHeader
      title="Účetnictví a závěrka"
      meta="Podvojné účetnictví vedené automaticky z předpisů, plateb a výdajů (vyhl. č. 504/2002 Sb.)"
      actions={
        <>
          {/* Rozsah období */}
          <div className="inline-flex items-stretch h-9 border border-line-strong rounded-md overflow-hidden bg-surface" role="group" aria-label="Rozsah období">
            <button
              type="button"
              onClick={() => setPeriodMode('to_date')}
              aria-pressed={periodMode === 'to_date'}
              className={seg(periodMode === 'to_date')}
              title="Předpisy záloh počítány do aktuálního měsíce (bez budoucích měsíců)"
            >
              Průběžně {data.start_month}–{data.end_month}/{year}
            </button>
            <button
              type="button"
              onClick={() => setPeriodMode('full_year')}
              aria-pressed={periodMode === 'full_year'}
              className={`${seg(periodMode === 'full_year')} border-l border-line`}
              title="Předpisy záloh na celý rok a roční vypořádání záloh k 31. 12."
            >
              Celý rok
            </button>
          </div>

          <YearSwitch year={year} onChange={setYear} />

          <button onClick={handleExportCsv} className="btn">
            <Download className="w-4 h-4" /> Deník CSV
          </button>
          <button onClick={() => setPrintMode('all')} className="btn btn-primary">
            <Printer className="w-4 h-4" /> Tisk závěrky (PDF)
          </button>
        </>
      }
    />
  );
}
