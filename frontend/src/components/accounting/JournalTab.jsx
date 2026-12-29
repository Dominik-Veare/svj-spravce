import React, { useId } from 'react';
import { Trash2, Edit3, Search } from 'lucide-react';
import { fmtDate } from '../../lib/format';
import { fmt, SOURCE_BADGES } from './constants';

/** Podzáložka 3: účetní deník s filtry (stav filtrů drží rodič, aby přežil přepnutí záložek). */
export default function JournalTab({
  year,
  journal,
  chart_of_accounts,
  accountFilter,
  setAccountFilter,
  sourceFilter,
  setSourceFilter,
  searchQuery,
  setSearchQuery,
  handleDeleteManual,
  openEditJournalEntry,
}) {
  const journalCaptionId = useId();

  const filteredJournal = journal.filter((item) => {
    if (accountFilter !== 'all' && item.debit_account !== accountFilter && item.credit_account !== accountFilter) {
      return false;
    }
    if (sourceFilter !== 'all' && item.source_type !== sourceFilter) {
      return false;
    }
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      const hay = `${item.doc_number} ${item.description} ${item.debit_account} ${item.credit_account} ${item.note || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const filteredJournalSum = filteredJournal.reduce((acc, j) => acc + j.amount, 0);

  return (
    <div className="panel p-6 space-y-4">
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-3">
        <div>
          <h2 id={journalCaptionId} className="text-base font-semibold text-fg">
            Účetní deník SVJ ({filteredJournal.length} z {journal.length} zápisů)
          </h2>
          <p className="text-xs text-fg-3">
            Kliknutím na libovolný řádek můžete účetní případ okamžitě upravit (změnit částku, datum, popis, smazat nebo ignorovat měsíc).
          </p>
        </div>

        {/* Filtry */}
        <div className="flex flex-wrap items-center gap-2 w-full md:w-auto">
          <div className="relative flex-1 sm:flex-initial">
            <Search className="w-3.5 h-3.5 text-fg-3 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Hledat doklad nebo text..."
              className="pl-8 pr-3 py-1.5 text-xs border border-line rounded-md w-full sm:w-48"
            />
          </div>

          <select
            value={accountFilter}
            onChange={(e) => setAccountFilter(e.target.value)}
            className="px-3 py-1.5 text-xs border border-line rounded-md bg-surface"
            aria-label="Filtrovat podle účtu"
          >
            <option value="all">Všechny účty</option>
            {chart_of_accounts.map((a) => (
              <option key={a.code} value={a.code}>
                Účet {a.code} – {a.name}
              </option>
            ))}
          </select>

          <select
            value={sourceFilter}
            onChange={(e) => setSourceFilter(e.target.value)}
            className="px-3 py-1.5 text-xs border border-line rounded-md bg-surface"
            aria-label="Filtrovat podle typu operace"
          >
            <option value="all">Všechny typy operací</option>
            <option value="opening">Počáteční stavy</option>
            <option value="prescription">Měsíční předpisy záloh</option>
            <option value="payment">Platby vlastníků</option>
            <option value="expense">Náklady a faktury</option>
            <option value="fund_drawdown">Čerpání fondu oprav (955 → 649)</option>
            <option value="advance_clearing">Roční vypořádání záloh dodavatelům (314)</option>
            <option value="settlement">Roční vyúčtování služeb (324 / 311)</option>
            <option value="manual">Ruční interní doklady</option>
          </select>

          {(accountFilter !== 'all' || sourceFilter !== 'all' || searchQuery) && (
            <button
              onClick={() => {
                setAccountFilter('all');
                setSourceFilter('all');
                setSearchQuery('');
              }}
              className="text-xs text-accent hover:underline font-semibold px-2"
            >
              Zrušit filtr
            </button>
          )}
        </div>
      </div>

      <div
        tabIndex={0}
        role="region"
        aria-labelledby={journalCaptionId}
        className="overflow-x-auto max-w-full max-h-[600px] rounded-md border border-line"
      >
        <table className="w-full text-left border-collapse text-xs">
          <caption className="sr-only">Chronologický účetní deník SVJ za rok {year}</caption>
          <thead className="sticky top-0 z-10 bg-surface-2 border-b border-line text-fg-2 font-semibold">
            <tr>
              <th scope="col" className="py-2.5 px-2.5 text-center">#</th>
              <th scope="col" className="py-2.5 px-2.5">Datum</th>
              <th scope="col" className="py-2.5 px-2.5">Doklad</th>
              <th scope="col" className="py-2.5 px-3">Popis účetního případu</th>
              <th scope="col" className="py-2.5 px-2.5 text-center">Typ</th>
              <th scope="col" className="py-2.5 px-2.5 text-center">MD</th>
              <th scope="col" className="py-2.5 px-2.5 text-center">D</th>
              <th scope="col" className="py-2.5 px-3 text-right">Částka (Kč)</th>
              <th scope="col" className="py-2.5 px-2 text-center">Akce</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {filteredJournal.map((j) => {
              const b = SOURCE_BADGES[j.source_type] || { label: j.source_type, cls: 'text-fg-2' };
              return (
                <tr
                  key={j.row_number}
                  onClick={() => openEditJournalEntry(j)}
                  className="hover:bg-accent-soft/60 cursor-pointer transition-colors group"
                  title="Kliknutím upravíte tento účetní případ (částku, datum, popis...)"
                >
                  <td className="py-2 px-2.5 text-center text-fg-3 font-mono">{j.row_number}</td>
                  <td className="py-2 px-2.5 whitespace-nowrap font-mono text-fg-2">{fmtDate(j.date)}</td>
                  <th scope="row" className="sticky left-0 bg-surface group-hover:bg-accent-soft/60 py-2 px-2.5 whitespace-nowrap font-mono font-semibold text-fg">
                    {j.doc_number}
                  </th>
                  <td className="py-2 px-3 text-fg">
                    <div className="group-hover:text-accent font-medium">{j.description}</div>
                    {j.note && <div className="text-2xs text-fg-3">{j.note}</div>}
                  </td>
                  <td className="py-2 px-2.5 text-center whitespace-nowrap">
                    <span className={`text-2xs whitespace-nowrap ${b.cls}`}>
                      {b.label}
                    </span>
                  </td>
                  <td
                    className="py-2 px-2.5 text-center font-mono font-semibold text-accent"
                    title={j.debit_name}
                  >
                    {j.debit_account}
                  </td>
                  <td
                    className="py-2 px-2.5 text-center font-mono font-semibold text-ok"
                    title={j.credit_name}
                  >
                    {j.credit_account}
                  </td>
                  <td className="py-2 px-3 text-right font-mono font-semibold text-fg whitespace-nowrap">
                    {fmt(j.amount)} Kč
                  </td>
                  <td className="py-2 px-2 text-center whitespace-nowrap">
                    <div className="inline-flex items-center gap-1">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          openEditJournalEntry(j);
                        }}
                        className="p-1 text-accent hover:bg-accent-soft rounded-md transition-colors"
                        title="Upravit tento účetní případ"
                      >
                        <Edit3 className="w-3.5 h-3.5" />
                      </button>
                      {j.is_manual && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleDeleteManual(j.source_id);
                          }}
                          className="p-1 text-bad hover:bg-bad-soft rounded-md"
                          title="Smazat ruční interní doklad"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
          <tfoot>
            <tr className="bg-surface-2 border-t-2 border-line font-semibold text-fg">
              <td colSpan={7} className="py-2.5 px-3 text-right">
                Součet zobrazených obratů v deníku:
              </td>
              <td className="py-2.5 px-3 text-right font-mono text-accent">
                {fmt(filteredJournalSum)} Kč
              </td>
              <td></td>
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
  );
}
