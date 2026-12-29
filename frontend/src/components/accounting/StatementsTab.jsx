import React from 'react';
import { Printer } from 'lucide-react';
import { fmt } from './constants';

/** Podzáložka 1: zákonná účetní závěrka (rozvaha, výsledovka, příloha). */
export default function StatementsTab({
  year,
  setPrintMode,
  checks,
  balance_sheet,
  income_statement,
  annex,
}) {
  return (
    <div className="space-y-6">
      {/* A) ROZVAHA VE ZKRÁCENÉM ROZSAHU */}
      <div className="panel p-6">
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3 mb-4 pb-3 border-b border-line">
          <div>
            <h2 className="text-base font-semibold text-fg">
              Rozvaha (Bilance) ve zkráceném rozsahu ({balance_sheet.as_of_date})
            </h2>
            <p className="text-xs text-fg-3">{balance_sheet.legal_form}</p>
          </div>
          <button
            onClick={() => setPrintMode('bs')}
            className="btn inline-flex"
          >
            <Printer className="w-3.5 h-3.5" /> Tisk Rozvahy
          </button>
        </div>

        <div className="space-y-6">
          {/* I. AKTIVA */}
          <div>
            <h3 className="font-semibold text-xs text-fg mb-2">I. AKTIVA (Majetek)</h3>
            <div tabIndex={0} role="region" aria-label="Tabulka aktiv rozvahy" className="overflow-x-auto border border-line rounded-md">
              <table className="w-full border-collapse text-xs">
                <thead>
                  <tr className="bg-surface-2 border-b border-line">
                    <th className="p-2.5 border-r border-line text-left w-16">Označení</th>
                    <th className="p-2.5 border-r border-line text-left">Položka aktiv (syntetický účet)</th>
                    <th className="p-2.5 border-r border-line text-right whitespace-nowrap amount-cell w-40">Stav k 1. 1. {year}</th>
                    <th className="p-2.5 text-right whitespace-nowrap amount-cell w-40">Stav k 31. 12. {year}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  <tr>
                    <td className="p-2.5 border-r border-line font-semibold">A.</td>
                    <td className="p-2.5 border-r border-line font-semibold">Stálá aktiva celkem</td>
                    <td className="p-2.5 border-r border-line font-mono text-right whitespace-nowrap amount-cell">0,00 Kč</td>
                    <td className="p-2.5 font-mono text-right whitespace-nowrap amount-cell">0,00 Kč</td>
                  </tr>
                  <tr>
                    <td className="p-2.5 border-r border-line font-semibold">B.</td>
                    <td className="p-2.5 border-r border-line font-semibold">Krátkodobá aktiva celkem</td>
                    <td className="p-2.5 border-r border-line font-mono font-semibold text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.opening_assets_total)} Kč</td>
                    <td className="p-2.5 font-mono font-semibold text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.assets_total)} Kč</td>
                  </tr>
                  <tr>
                    <td className="p-2.5 border-r border-line pl-4">B.II.</td>
                    <td className="p-2.5 border-r border-line">Pohledávky - Poskytnuté provozní zálohy dodavatelům energií (účet 314, 311, 315)</td>
                    <td className="p-2.5 border-r border-line font-mono text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.assets[1].children[0].opening_amount)} Kč</td>
                    <td className="p-2.5 font-mono text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.assets[1].children[0].amount)} Kč</td>
                  </tr>
                  <tr>
                    <td className="p-2.5 border-r border-line pl-4">B.III.</td>
                    <td className="p-2.5 border-r border-line">Krátkodobý finanční majetek - Běžný účet (účet 221)</td>
                    <td className="p-2.5 border-r border-line font-mono text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.assets[1].children[1].opening_amount)} Kč</td>
                    <td className="p-2.5 font-mono text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.assets[1].children[1].amount)} Kč</td>
                  </tr>
                  <tr className="bg-accent-soft/70 font-semibold border-t-2 border-line-strong">
                    <td colSpan={2} className="p-2.5 border-r border-line text-right">AKTIVA CELKEM:</td>
                    <td className="p-2.5 border-r border-line font-mono text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.opening_assets_total)} Kč</td>
                    <td className="p-2.5 font-mono text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.assets_total)} Kč</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          {/* II. PASIVA */}
          <div>
            <h3 className="font-semibold text-xs text-fg mb-2">II. PASIVA (Vlastní zdroje a závazky)</h3>
            <div tabIndex={0} role="region" aria-label="Tabulka pasiv rozvahy" className="overflow-x-auto border border-line rounded-md">
              <table className="w-full border-collapse text-xs">
                <thead>
                  <tr className="bg-surface-2 border-b border-line">
                    <th className="p-2.5 border-r border-line text-left w-16">Označení</th>
                    <th className="p-2.5 border-r border-line text-left">Položka pasiv (syntetický účet)</th>
                    <th className="p-2.5 border-r border-line text-right whitespace-nowrap amount-cell w-40">Stav k 1. 1. {year}</th>
                    <th className="p-2.5 text-right whitespace-nowrap amount-cell w-40">Stav k 31. 12. {year}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  <tr>
                    <td className="p-2.5 border-r border-line font-semibold">A.</td>
                    <td className="p-2.5 border-r border-line font-semibold">Vlastní jmění celkem (účet 901 + výsledek hospodaření)</td>
                    <td className="p-2.5 border-r border-line font-mono text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[0].opening_amount)} Kč</td>
                    <td className="p-2.5 font-mono text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[0].amount)} Kč</td>
                  </tr>
                  <tr>
                    <td className="p-2.5 border-r border-line font-semibold">B.</td>
                    <td className="p-2.5 border-r border-line font-semibold">Cizí zdroje celkem</td>
                    <td className="p-2.5 border-r border-line font-mono font-semibold text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[1].opening_amount)} Kč</td>
                    <td className="p-2.5 font-mono font-semibold text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[1].amount)} Kč</td>
                  </tr>
                  <tr>
                    <td className="p-2.5 border-r border-line pl-4">B.II.</td>
                    <td className="p-2.5 border-r border-line">Dlouhodobé závazky - Dlouhodobé zálohy na správu / Fond oprav (účet 955)</td>
                    <td className="p-2.5 border-r border-line font-mono text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[1].children[0].opening_amount)} Kč</td>
                    <td className="p-2.5 font-mono text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[1].children[0].amount)} Kč</td>
                  </tr>
                  <tr>
                    <td className="p-2.5 border-r border-line pl-4">B.III.</td>
                    <td className="p-2.5 border-r border-line">Krátkodobé závazky (účty 321, 324, 325, 389)</td>
                    <td className="p-2.5 border-r border-line font-mono text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[1].children[1].opening_amount)} Kč</td>
                    <td className="p-2.5 font-mono text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[1].children[1].amount)} Kč</td>
                  </tr>
                  <tr className="bg-accent-soft/70 font-semibold border-t-2 border-line-strong">
                    <td colSpan={2} className="p-2.5 border-r border-line text-right">PASIVA CELKEM:</td>
                    <td className="p-2.5 border-r border-line font-mono text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.opening_liabilities_total)} Kč</td>
                    <td className="p-2.5 font-mono text-right whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities_total)} Kč</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>

      {/* B) VÝKAZ ZISKU A ZTRÁTY VE ZKRÁCENÉM ROZSAHU */}
      <div className="panel p-6">
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3 mb-4 pb-3 border-b border-line">
          <div>
            <h2 className="text-base font-semibold text-fg">
              Výkaz zisku a ztráty (Výsledovka) ve zkráceném rozsahu za rok {year}
            </h2>
            <p className="text-xs text-fg-3">{income_statement.legal_form}</p>
          </div>
          <button
            onClick={() => setPrintMode('is')}
            className="btn inline-flex"
          >
            <Printer className="w-3.5 h-3.5" /> Tisk Výsledovky
          </button>
        </div>

        <div tabIndex={0} role="region" aria-label="Výkaz zisku a ztráty" className="overflow-x-auto border border-line rounded-md">
          <table className="w-full border-collapse text-xs">
            <thead>
              <tr className="bg-surface-2 border-b border-line">
                <th className="p-2.5 border-r border-line text-left w-24">Označení</th>
                <th className="p-2.5 border-r border-line text-left">Položka nákladů / výnosů</th>
                <th className="p-2.5 text-right whitespace-nowrap amount-cell w-44">Hlavní činnost (Kč)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              <tr className="bg-surface-2/80 font-semibold">
                <td className="p-2.5 border-r border-line">A.</td>
                <td className="p-2.5 border-r border-line">NÁKLADY CELKEM (účtová třída 5)</td>
                <td className="p-2.5 font-mono text-right whitespace-nowrap amount-cell">{fmt(income_statement.total_expenses)} Kč</td>
              </tr>
              {income_statement.expenses_lines.map((line) => (
                <React.Fragment key={line.code}>
                  <tr className="font-semibold bg-surface">
                    <td className="p-2.5 border-r border-line pl-4">{line.code}</td>
                    <td className="p-2.5 border-r border-line">{line.name}</td>
                    <td className="p-2.5 font-mono text-right whitespace-nowrap amount-cell">{fmt(line.amount)} Kč</td>
                  </tr>
                  {line.children.map((ch) => (
                    <tr key={ch.account} className="text-fg-2 bg-surface">
                      <td className="p-2.5 border-r border-line pl-6 font-mono whitespace-nowrap">Účet {ch.account}</td>
                      <td className="p-2.5 border-r border-line">{ch.name}</td>
                      <td className="p-2.5 font-mono text-right whitespace-nowrap amount-cell">{fmt(ch.amount)} Kč</td>
                    </tr>
                  ))}
                </React.Fragment>
              ))}
              <tr className="bg-surface-2/80 font-semibold border-t border-line-strong">
                <td className="p-2.5 border-r border-line">B.</td>
                <td className="p-2.5 border-r border-line">VÝNOSY CELKEM (účtová třída 6)</td>
                <td className="p-2.5 font-mono text-right whitespace-nowrap amount-cell">{fmt(income_statement.total_revenues)} Kč</td>
              </tr>
              {income_statement.revenues_lines.map((line) => (
                <tr key={line.code} className="bg-surface">
                  <td className="p-2.5 border-r border-line pl-4 font-semibold">{line.code}</td>
                  <td className="p-2.5 border-r border-line">{line.name} (účet 649)</td>
                  <td className="p-2.5 font-mono text-right whitespace-nowrap amount-cell">{fmt(line.amount)} Kč</td>
                </tr>
              ))}
              <tr className="bg-ok-soft font-semibold border-t-2 border-line-strong text-ok">
                <td colSpan={2} className="p-2.5 border-r border-line text-right">
                  VÝSLEDEK HOSPODAŘENÍ PŘED A PO ZDANĚNÍ:
                </td>
                <td className="p-2.5 font-mono text-right whitespace-nowrap amount-cell">{fmt(income_statement.profit_after_tax)} Kč</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      {/* C) PŘÍLOHA V ÚČETNÍ ZÁVĚRCE */}
      <div className="panel p-6 space-y-4">
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3 pb-3 border-b border-line">
          <div>
            <h2 className="text-base font-semibold text-fg">{annex.title}</h2>
            <p className="text-xs text-fg-3">{annex.legal_basis}</p>
          </div>
          <button
            onClick={() => setPrintMode('annex')}
            className="btn inline-flex"
          >
            <Printer className="w-3.5 h-3.5" /> Tisk Přílohy
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div className="bg-surface-2 border border-line rounded-md p-4 space-y-2">
            <div className="font-semibold text-fg text-2xs mb-2">
              2. Přehled o tvorbě a čerpání dlouhodobých záloh (Účet 955 – Fond oprav)
            </div>
            <div className="flex justify-between text-fg-2">
              <span>Počáteční zůstatek dlouhodobých záloh k 1. 1. {year} (účet 955):</span>
              <span className="font-semibold text-fg whitespace-nowrap amount-cell">{fmt(annex.repair_fund_table.opening_balance)} Kč</span>
            </div>
            <div className="flex justify-between text-fg-2">
              <span>+ Tvorba záloh (předepsané a přijaté příspěvky vlastníků v roce {year}):</span>
              <span className="font-semibold text-ok whitespace-nowrap amount-cell">+{fmt(annex.repair_fund_table.prescribed_additions)} Kč</span>
            </div>
            <div className="flex justify-between text-fg-2">
              <span>- Čerpání na opravy, údržbu a správu domu (zúčtováno do výnosů 649):</span>
              <span className="font-semibold text-bad whitespace-nowrap amount-cell">-{fmt(annex.repair_fund_table.used_for_admin_and_repairs)} Kč</span>
            </div>
            <div className="flex justify-between font-semibold text-fg pt-2 border-t border-line text-sm">
              <span>Konečný účetní zůstatek dlouhodobých záloh k 31. 12. {year} (účet 955):</span>
              <span className="text-accent whitespace-nowrap amount-cell">{fmt(annex.repair_fund_table.closing_balance)} Kč</span>
            </div>
            <p className="text-2xs text-fg-2 italic pt-2 border-t border-line leading-relaxed">
              {annex.repair_fund_table.coverage_note || `Z konečného zůstatku dlouhodobých záloh (${fmt(annex.repair_fund_table.closing_balance)} Kč) je částka ${fmt(checks.bank_balance_221)} Kč uložena na bankovním účtu SVJ (účet 221) a částka ${fmt(checks.advances_314)} Kč je vázána v uhrazených provozních zálohách u dodavatelů energií a vody pro společné prostory (účet 314) do doby jejich ročního vyúčtování.`}
            </p>
          </div>

          <div className="bg-surface-2 border border-line rounded-md p-4 space-y-2">
            <div className="font-semibold text-fg text-2xs">
              1. Obecná ustanovení a účetní metody (1–8)
            </div>
            <ol className="list-decimal pl-4 space-y-1.5 text-fg-2 text-2xs leading-relaxed">
              {annex.declarations.map((decl, idx) => (
                <li key={idx}>{decl}</li>
              ))}
            </ol>
          </div>
        </div>
      </div>
    </div>
  );
}
