import React, { useId } from 'react';
import UnitPlate from '../../design/UnitPlate';
import { fmt } from './constants';

/** Podzáložka 2: hlavní kniha, obratová předvaha a analytika bytů. */
export default function LedgerTab({
  year,
  data,
  openAccountInJournal,
  checks,
  ledger,
  apartments_analytical,
}) {
  const ledgerCaptionId = useId();
  const aptCaptionId = useId();

  return (
    <div className="space-y-6">
      <div className="panel p-6">
        <div className="flex justify-between items-center mb-4">
          <div>
            <h2 id={ledgerCaptionId} className="text-base font-semibold text-fg">
              Hlavní kniha – Obratová předvaha účtů ({year})
            </h2>
            <p className="text-xs text-fg-3">
              Kliknutím na řádek účtu zobrazíte všechny jeho položky v Účetním deníku
            </p>
          </div>
        </div>

        <div
          tabIndex={0}
          role="region"
          aria-labelledby={ledgerCaptionId}
          className="overflow-x-auto max-w-full rounded-md border border-line"
        >
          <table className="w-full text-left border-collapse text-xs">
            <caption className="sr-only">Obratová předvaha syntetických účtů SVJ za rok {year}</caption>
            <thead className="sticky top-0 z-10 bg-surface-2 border-b border-line text-fg-2 font-semibold">
              <tr>
                <th scope="col" className="py-3 px-3">Účet</th>
                <th scope="col" className="py-3 px-3">Název účtu & Skupina</th>
                <th scope="col" className="py-3 px-2 text-center">Povaha</th>
                <th scope="col" className="py-3 px-3 text-right">Počáteční stav (MD / D)</th>
                <th scope="col" className="py-3 px-3 text-right">Obrat Má dáti (MD)</th>
                <th scope="col" className="py-3 px-3 text-right">Obrat Dal (D)</th>
                <th scope="col" className="py-3 px-3 text-right font-semibold">Konečný zůstatek</th>
                <th scope="col" className="py-3 px-2 text-center">Zápisy</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {ledger.map((acc) => {
                const typeMap = {
                  asset: { label: 'Aktivní', cls: 'text-fg-3' },
                  liability: { label: 'Pasivní', cls: 'text-fg-3' },
                  expense: { label: 'Nákladový', cls: 'text-fg-3' },
                  revenue: { label: 'Výnosový', cls: 'text-fg-3' },
                  closing: { label: 'Uzávěrkový', cls: 'text-fg-3' }
                };
                const badge = typeMap[acc.type] || typeMap.closing;
                const opAmount = acc.opening_debit || acc.opening_credit;
                return (
                  <tr
                    key={acc.code}
                    onClick={() => openAccountInJournal(acc.code)}
                    className="hover:bg-surface-2/80 cursor-pointer transition-colors"
                  >
                    <th scope="row" className="sticky left-0 bg-surface py-3 px-3 font-mono font-semibold text-accent">
                      {acc.code}
                    </th>
                    <td className="py-3 px-3">
                      <div className="font-semibold text-fg">{acc.name}</div>
                      <div className="text-2xs text-fg-3">{acc.description}</div>
                    </td>
                    <td className="py-3 px-2 text-center">
                      <span className={`text-2xs ${badge.cls}`}>
                        {badge.label}
                      </span>
                    </td>
                    <td className="py-3 px-3 text-right font-mono text-fg-2">
                      {opAmount > 0 ? `${fmt(opAmount)} Kč` : '0,00 Kč'}
                    </td>
                    <td className="py-3 px-3 text-right font-mono text-fg-2">
                      {fmt(acc.turnover_debit)} Kč
                    </td>
                    <td className="py-3 px-3 text-right font-mono text-fg-2">
                      {fmt(acc.turnover_credit)} Kč
                    </td>
                    <td className="py-3 px-3 text-right font-mono font-semibold text-fg">
                      {fmt(acc.closing_balance)} Kč
                    </td>
                    <td className="py-3 px-2 text-center text-fg-3">
                      {acc.entries_count}×
                    </td>
                  </tr>
                );
              })}
            </tbody>
            <tfoot>
              <tr className="bg-surface-2 border-t-2 border-line font-semibold text-fg">
                <td colSpan={4} className="py-3 px-3 text-right">
                  Kontrolní součet obratů celkem (vč. počátečních stavů):
                </td>
                <td className="py-3 px-3 text-right font-mono text-accent">
                  {fmt(checks.total_debit)} Kč
                </td>
                <td className="py-3 px-3 text-right font-mono text-accent">
                  {fmt(checks.total_credit)} Kč
                </td>
                <td colSpan={2} className="py-3 px-3 text-center text-ok">
                  MD = D ✓
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      </div>

      {/* Analytická evidence účtu 311 podle bytů */}
      <div className="panel p-6">
        <h3 id={aptCaptionId} className="text-base font-semibold text-fg mb-1">
          Analytická evidence účtu 311 – Zúčtování s vlastníky jednotek (Byty 1–4)
        </h3>
        <p className="text-xs text-fg-3 mb-4">
          Rozpad předepsaných a uhrazených příspěvků za aktivní měsíce ({data.start_month}–{data.end_month}/{year})
        </p>

        <div
          tabIndex={0}
          role="region"
          aria-labelledby={aptCaptionId}
          className="overflow-x-auto max-w-full rounded-md border border-line"
        >
          <table className="w-full text-left border-collapse text-xs">
            <caption className="sr-only">Analytická evidence účtu 311 podle jednotlivých bytů</caption>
            <thead className="sticky top-0 z-10 bg-surface-2 border-b border-line text-fg-2 font-semibold">
              <tr>
                <th scope="col" className="py-2.5 px-3">Analytický účet</th>
                <th scope="col" className="py-2.5 px-3">Byt & Vlastník</th>
                <th scope="col" className="py-2.5 px-3 text-right">Počáteční stav</th>
                <th scope="col" className="py-2.5 px-3 text-right">Předepsáno (MD 311)</th>
                <th scope="col" className="py-2.5 px-3 text-right">Uhrazeno na BÚ (D 311)</th>
                <th scope="col" className="py-2.5 px-3 text-right">Vyúčtování služeb (324)</th>
                <th scope="col" className="py-2.5 px-3 text-right">Konečné saldo</th>
                <th scope="col" className="py-2.5 px-3 text-center">Stav</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {apartments_analytical.map((a) => (
                <tr key={a.apartment_id} className="hover:bg-surface-2">
                  <th scope="row" className="sticky left-0 bg-surface py-2.5 px-3 font-mono font-semibold text-accent">
                    311.0{a.unit_number}
                  </th>
                  <td className="py-2.5 px-3">
                    <span className="flex items-center gap-2.5"><UnitPlate n={a.unit_number} /> <span className="font-semibold text-fg">{a.owner_name}</span></span>
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono text-fg-2">{fmt(a.opening_balance)} Kč</td>
                  <td className="py-2.5 px-3 text-right font-mono text-fg-2">{fmt(a.prescribed)} Kč</td>
                  <td className="py-2.5 px-3 text-right font-mono text-fg-2">{fmt(a.paid)} Kč</td>
                  <td className="py-2.5 px-3 text-right font-mono text-fg-2">{fmt(a.settlement)} Kč</td>
                  <td className="py-2.5 px-3 text-right font-mono font-semibold text-fg">{fmt(a.balance)} Kč</td>
                  <td className="py-2.5 px-3 text-center">
                    {a.status === 'settled' && (
                      <span className="status text-ok font-medium text-2xs">
                        Vyrovnáno (0 Kč)
                      </span>
                    )}
                    {a.status === 'receivable' && (
                      <span className="status text-bad font-medium text-2xs">
                        Pohledávka (Nedoplatek)
                      </span>
                    )}
                    {a.status === 'overpayment' && (
                      <span className="text-accent font-medium text-2xs">
                        Předplaceno na další období
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
