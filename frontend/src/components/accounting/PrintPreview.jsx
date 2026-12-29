import React from 'react';
import Overlay from '../../design/Overlay';
import { Printer } from 'lucide-react';
import { fmt } from './constants';

/** Tiskový náhled účetní závěrky (pro sbírku listin / justice.cz). */
export default function PrintPreview({
  year,
  printMode,
  setPrintMode,
  svj,
  checks,
  balance_sheet,
  income_statement,
  annex,
}) {
  return (
    <Overlay onClose={() => setPrintMode(null)} label="Účetní závěrka" className="p-4 sm:p-6 print:p-0 print:bg-surface print:static">
      <div className="max-w-4xl mx-auto bg-surface rounded-md print:shadow-none print:border-none p-6 sm:p-8 print:p-0 space-y-6 print:space-y-0">
        {/* Ovládací lišta tisku */}
        <div className="no-print flex flex-wrap justify-between items-center gap-3 pb-4 border-b border-line">
          <div className="flex items-center gap-2">
            <Printer className="w-5 h-5 text-accent" />
            <span className="font-semibold text-fg text-sm">
              Účetní závěrka SVJ za rok {year} (Zkrácený rozsah – vyhláška č. 504/2002 Sb.)
            </span>
          </div>
          <div className="flex gap-2">
            <button
              onClick={() => window.print()}
              className="btn btn-primary"
            >
              <Printer className="w-4 h-4" /> Vytisknout / Uložit jako PDF
            </button>
            <button
              onClick={() => setPrintMode(null)}
              className="btn"
            >
              Zavřít
            </button>
          </div>
        </div>

        {/* LIST 1: ROZVAHA VE ZKRÁCENÉM ROZSAHU */}
        {(printMode === 'all' || printMode === 'bs') && (
          <div className="print-statement-page print-page-break border border-line-strong rounded-md p-8 bg-surface text-fg space-y-6 text-xs print:border-none">
            <div className="flex justify-between items-start border-b-2 border-fg pb-4">
              <div>
                <h2 className="text-base font-semibold text-fg">{svj?.name}</h2>
                <p className="text-fg-2">Sídlo: {svj?.address || '-'} • IČO: <span className="font-mono font-semibold">{svj?.ico || 'Neuvedeno'}</span></p>
                <p className="text-fg-3 text-2xs">Právní forma: Společenství vlastníků jednotek (mikro účetní jednotka)</p>
              </div>
              <div className="text-right">
                <div className="inline-block bg-surface-3 border border-line-strong px-3 py-1 rounded-md font-semibold text-fg">
                  ROZVAHA {year}
                </div>
                <p className="text-fg-3 text-2xs mt-1">Stav k: 31. 12. {year}</p>
              </div>
            </div>

            <div className="text-center py-2 bg-surface-2 border border-line rounded-md">
              <h1 className="text-sm font-semibold text-fg">
                ROZVAHA (BILANCE) VE ZKRÁCENÉM ROZSAHU
              </h1>
              <p className="text-2xs text-fg-3">
                dle § 3a a Přílohy č. 1 vyhlášky č. 504/2002 Sb. (v Kč s přesností na haléře)
              </p>
            </div>

            <div className="space-y-4">
              <h3 className="font-semibold text-fg border-b border-line-strong pb-1">I. AKTIVA (Majetek)</h3>
              <table className="w-full border border-line-strong border-collapse text-xs">
                <thead>
                  <tr className="bg-surface-3 border-b border-line-strong">
                    <th className="p-2 border-r border-line-strong text-left w-16">Označení</th>
                    <th className="p-2 border-r border-line-strong text-left">Položka aktiv (syntetický účet)</th>
                    <th className="p-2 border-r border-line-strong text-right whitespace-nowrap amount-cell w-36">Stav k 1. 1. {year}</th>
                    <th className="p-2 text-right whitespace-nowrap amount-cell w-36">Stav k 31. 12. {year}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  <tr>
                    <td className="p-2 border-r border-line-strong font-semibold">A.</td>
                    <td className="p-2 border-r border-line-strong font-semibold">Stálá aktiva celkem</td>
                    <td className="p-2 border-r border-line-strong text-right font-mono whitespace-nowrap amount-cell">0,00 Kč</td>
                    <td className="p-2 text-right font-mono whitespace-nowrap amount-cell">0,00 Kč</td>
                  </tr>
                  <tr>
                    <td className="p-2 border-r border-line-strong font-semibold">B.</td>
                    <td className="p-2 border-r border-line-strong font-semibold">Krátkodobá aktiva celkem</td>
                    <td className="p-2 border-r border-line-strong text-right font-mono font-semibold whitespace-nowrap amount-cell">{fmt(balance_sheet.opening_assets_total)} Kč</td>
                    <td className="p-2 text-right font-mono font-semibold whitespace-nowrap amount-cell">{fmt(balance_sheet.assets_total)} Kč</td>
                  </tr>
                  <tr>
                    <td className="p-2 border-r border-line-strong pl-4">B.II.</td>
                    <td className="p-2 border-r border-line-strong">Pohledávky - Poskytnuté provozní zálohy dodavatelům energií (účet 314, 311, 315)</td>
                    <td className="p-2 border-r border-line-strong text-right font-mono whitespace-nowrap amount-cell">{fmt(balance_sheet.assets[1].children[0].opening_amount)} Kč</td>
                    <td className="p-2 text-right font-mono whitespace-nowrap amount-cell">{fmt(balance_sheet.assets[1].children[0].amount)} Kč</td>
                  </tr>
                  <tr>
                    <td className="p-2 border-r border-line-strong pl-4">B.III.</td>
                    <td className="p-2 border-r border-line-strong">Krátkodobý finanční majetek - Běžný účet (účet 221)</td>
                    <td className="p-2 border-r border-line-strong text-right font-mono whitespace-nowrap amount-cell">{fmt(balance_sheet.assets[1].children[1].opening_amount)} Kč</td>
                    <td className="p-2 text-right font-mono whitespace-nowrap amount-cell">{fmt(balance_sheet.assets[1].children[1].amount)} Kč</td>
                  </tr>
                  <tr className="bg-surface-3 font-semibold border-t-2 border-line-strong">
                    <td colSpan={2} className="p-2 border-r border-line-strong text-right">AKTIVA CELKEM:</td>
                    <td className="p-2 border-r border-line-strong text-right font-mono whitespace-nowrap amount-cell">{fmt(balance_sheet.opening_assets_total)} Kč</td>
                    <td className="p-2 text-right font-mono whitespace-nowrap amount-cell">{fmt(balance_sheet.assets_total)} Kč</td>
                  </tr>
                </tbody>
              </table>

              <h3 className="font-semibold text-fg border-b border-line-strong pb-1 pt-2">II. PASIVA (Vlastní zdroje a závazky)</h3>
              <table className="w-full border border-line-strong border-collapse text-xs">
                <thead>
                  <tr className="bg-surface-3 border-b border-line-strong">
                    <th className="p-2 border-r border-line-strong text-left w-16">Označení</th>
                    <th className="p-2 border-r border-line-strong text-left">Položka pasiv (syntetický účet)</th>
                    <th className="p-2 border-r border-line-strong text-right whitespace-nowrap amount-cell w-36">Stav k 1. 1. {year}</th>
                    <th className="p-2 text-right whitespace-nowrap amount-cell w-36">Stav k 31. 12. {year}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  <tr>
                    <td className="p-2 border-r border-line-strong font-semibold">A.</td>
                    <td className="p-2 border-r border-line-strong font-semibold">Vlastní jmění celkem (účet 901 + výsledek hospodaření)</td>
                    <td className="p-2 border-r border-line-strong text-right font-mono whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[0].opening_amount)} Kč</td>
                    <td className="p-2 text-right font-mono whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[0].amount)} Kč</td>
                  </tr>
                  <tr>
                    <td className="p-2 border-r border-line-strong font-semibold">B.</td>
                    <td className="p-2 border-r border-line-strong font-semibold">Cizí zdroje celkem</td>
                    <td className="p-2 border-r border-line-strong text-right font-mono font-semibold whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[1].opening_amount)} Kč</td>
                    <td className="p-2 text-right font-mono font-semibold whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[1].amount)} Kč</td>
                  </tr>
                  <tr>
                    <td className="p-2 border-r border-line-strong pl-4">B.II.</td>
                    <td className="p-2 border-r border-line-strong">Dlouhodobé závazky - Dlouhodobé zálohy na správu / Fond oprav (účet 955)</td>
                    <td className="p-2 border-r border-line-strong text-right font-mono whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[1].children[0].opening_amount)} Kč</td>
                    <td className="p-2 text-right font-mono whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[1].children[0].amount)} Kč</td>
                  </tr>
                  <tr>
                    <td className="p-2 border-r border-line-strong pl-4">B.III.</td>
                    <td className="p-2 border-r border-line-strong">Krátkodobé závazky (účty 321, 324, 325, 389)</td>
                    <td className="p-2 border-r border-line-strong text-right font-mono whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[1].children[1].opening_amount)} Kč</td>
                    <td className="p-2 text-right font-mono whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities[1].children[1].amount)} Kč</td>
                  </tr>
                  <tr className="bg-surface-3 font-semibold border-t-2 border-line-strong">
                    <td colSpan={2} className="p-2 border-r border-line-strong text-right">PASIVA CELKEM:</td>
                    <td className="p-2 border-r border-line-strong text-right font-mono whitespace-nowrap amount-cell">{fmt(balance_sheet.opening_liabilities_total)} Kč</td>
                    <td className="p-2 text-right font-mono whitespace-nowrap amount-cell">{fmt(balance_sheet.liabilities_total)} Kč</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div className="print-keep grid grid-cols-2 gap-8 pt-8 mt-6 border-t border-line-strong">
              <div>
                <p className="text-fg-3">Sestaveno dne: {annex?.compiled_date || `15. 1. ${year + 1}`}</p>
              </div>
              <div className="text-center">
                <div className="border-b border-line-strong pb-10"></div>
                <div className="pt-1.5 font-semibold text-fg">{svj?.chairman_name || 'Předseda SVJ'}</div>
                <div className="text-3xs text-fg-3">Podpis statutárního orgánu (předsedy SVJ)</div>
              </div>
            </div>
          </div>
        )}

        {/* LIST 2: VÝKAZ ZISKU A ZTRÁTY */}
        {(printMode === 'all' || printMode === 'is') && (
          <div className="print-statement-page print-page-break border border-line-strong rounded-md p-8 bg-surface text-fg space-y-6 text-xs print:border-none">
            <div className="flex justify-between items-start border-b-2 border-fg pb-4">
              <div>
                <h2 className="text-base font-semibold text-fg">{svj?.name}</h2>
                <p className="text-fg-2">Sídlo: {svj?.address || '-'} • IČO: <span className="font-mono font-semibold">{svj?.ico || 'Neuvedeno'}</span></p>
              </div>
              <div className="text-right">
                <div className="inline-block bg-surface-3 border border-line-strong px-3 py-1 rounded-md font-semibold text-fg">
                  VÝKAZ ZISKU A ZTRÁTY {year}
                </div>
              </div>
            </div>

            <div className="text-center py-2 bg-surface-2 border border-line rounded-md">
              <h1 className="text-sm font-semibold text-fg">
                VÝKAZ ZISKU A ZTRÁTY VE ZKRÁCENÉM ROZSAHU
              </h1>
              <p className="text-2xs text-fg-3">
                dle § 3a a Přílohy č. 2 vyhlášky č. 504/2002 Sb. (v Kč s přesností na haléře)
              </p>
            </div>

            <table className="w-full border border-line-strong border-collapse text-xs">
              <thead>
                <tr className="bg-surface-3 border-b border-line-strong">
                  <th className="p-2 border-r border-line-strong text-left w-24">Označení</th>
                  <th className="p-2 border-r border-line-strong text-left">Položka nákladů / výnosů</th>
                  <th className="p-2 text-right whitespace-nowrap amount-cell w-40">Hlavní činnost (Kč)</th>
                </tr>
              </thead>
              <tbody>
                <tr className="bg-surface-2 font-semibold border-b border-line">
                  <td className="p-2 border-r border-line-strong">A.</td>
                  <td className="p-2 border-r border-line-strong">NÁKLADY CELKEM (účtová třída 5)</td>
                  <td className="p-2 text-right font-mono whitespace-nowrap amount-cell">{fmt(income_statement.total_expenses)} Kč</td>
                </tr>
                {income_statement.expenses_lines.map((line) => (
                  <React.Fragment key={line.code}>
                    <tr className="font-semibold border-b border-line">
                      <td className="p-2 border-r border-line-strong pl-4">{line.code}</td>
                      <td className="p-2 border-r border-line-strong">{line.name}</td>
                      <td className="p-2 text-right font-mono whitespace-nowrap amount-cell">{fmt(line.amount)} Kč</td>
                    </tr>
                    {line.children.map((ch) => (
                      <tr key={ch.account} className="text-fg-2 border-b border-line">
                        <td className="p-2 border-r border-line-strong pl-6 font-mono whitespace-nowrap">Účet {ch.account}</td>
                        <td className="p-2 border-r border-line-strong">{ch.name}</td>
                        <td className="p-2 text-right font-mono whitespace-nowrap amount-cell">{fmt(ch.amount)} Kč</td>
                      </tr>
                    ))}
                  </React.Fragment>
                ))}
                <tr className="bg-surface-2 font-semibold border-t border-b border-line-strong">
                  <td className="p-2 border-r border-line-strong">B.</td>
                  <td className="p-2 border-r border-line-strong">VÝNOSY CELKEM (účtová třída 6)</td>
                  <td className="p-2 text-right font-mono whitespace-nowrap amount-cell">{fmt(income_statement.total_revenues)} Kč</td>
                </tr>
                {income_statement.revenues_lines.map((line) => (
                  <tr key={line.code} className="border-b border-line">
                    <td className="p-2 border-r border-line-strong pl-4 font-semibold">{line.code}</td>
                    <td className="p-2 border-r border-line-strong">{line.name} (účet 649)</td>
                    <td className="p-2 text-right font-mono whitespace-nowrap amount-cell">{fmt(line.amount)} Kč</td>
                  </tr>
                ))}
                <tr className="bg-surface-3 font-semibold border-t-2 border-line-strong">
                  <td colSpan={2} className="p-2 border-r border-line-strong text-right">
                    VÝSLEDEK HOSPODAŘENÍ PŘED A PO ZDANĚNÍ:
                  </td>
                  <td className="p-2 text-right font-mono whitespace-nowrap amount-cell">{fmt(income_statement.profit_after_tax)} Kč</td>
                </tr>
              </tbody>
            </table>

            <div className="print-keep grid grid-cols-2 gap-8 pt-8 mt-6 border-t border-line-strong">
              <div>
                <p className="text-fg-3">Sestaveno dne: {annex?.compiled_date || `15. 1. ${year + 1}`}</p>
              </div>
              <div className="text-center">
                <div className="border-b border-line-strong pb-10"></div>
                <div className="pt-1.5 font-semibold text-fg">{svj?.chairman_name || 'Předseda SVJ'}</div>
                <div className="text-3xs text-fg-3">Podpis statutárního orgánu (předsedy SVJ)</div>
              </div>
            </div>
          </div>
        )}

        {/* LIST 3: PŘÍLOHA V ÚČETNÍ ZÁVĚRCE */}
        {(printMode === 'all' || printMode === 'annex') && (
          <div className="print-statement-page print-compact border border-line-strong rounded-md p-8 bg-surface text-fg space-y-6 text-xs print:border-none">
            <div className="flex justify-between items-start border-b-2 border-fg pb-4">
              <div>
                <h2 className="text-base font-semibold text-fg">{svj?.name}</h2>
                <p className="text-fg-2">Sídlo: {svj?.address || '-'} • IČO: <span className="font-mono font-semibold">{svj?.ico || 'Neuvedeno'}</span></p>
              </div>
              <div className="text-right">
                <div className="inline-block bg-surface-3 border border-line-strong px-3 py-1 rounded-md font-semibold text-fg">
                  PŘÍLOHA ZÁVĚRKY {year}
                </div>
              </div>
            </div>

            <div className="text-center py-2 bg-surface-2 border border-line rounded-md">
              <h1 className="text-sm font-semibold text-fg">{annex.title}</h1>
              <p className="text-2xs text-fg-3">{annex.legal_basis}</p>
            </div>

            <div className="space-y-4">
              <div>
                <h3 className="font-semibold text-fg mb-1">1. Obecná ustanovení a účetní metody</h3>
                <ul className="list-decimal pl-5 space-y-1 text-fg-2 leading-relaxed">
                  {annex.declarations.map((d, idx) => (
                    <li key={idx}>{d}</li>
                  ))}
                </ul>
              </div>

              <div>
                <h3 className="font-semibold text-fg mb-2">
                  2. Přehled o tvorbě a čerpání dlouhodobých záloh (Účet 955 – Fond oprav)
                </h3>
                <table className="w-full border border-line-strong border-collapse text-xs">
                  <tbody className="divide-y divide-line">
                    <tr>
                      <td className="p-2 border-r border-line-strong">Počáteční zůstatek dlouhodobých záloh k 1. 1. {year} (účet 955)</td>
                      <td className="p-2 text-right font-mono whitespace-nowrap amount-cell w-40">{fmt(annex.repair_fund_table.opening_balance)} Kč</td>
                    </tr>
                    <tr>
                      <td className="p-2 border-r border-line-strong">+ Tvorba záloh (předepsané a přijaté příspěvky vlastníků v roce {year})</td>
                      <td className="p-2 text-right font-mono whitespace-nowrap amount-cell w-40">+{fmt(annex.repair_fund_table.prescribed_additions)} Kč</td>
                    </tr>
                    <tr>
                      <td className="p-2 border-r border-line-strong">- Čerpání na opravy, údržbu a správu domu (zúčtováno do výnosů 649)</td>
                      <td className="p-2 text-right font-mono whitespace-nowrap amount-cell w-40">-{fmt(annex.repair_fund_table.used_for_admin_and_repairs)} Kč</td>
                    </tr>
                    <tr className="bg-surface-3 font-semibold border-t-2 border-line-strong">
                      <td className="p-2 border-r border-line-strong">Konečný účetní zůstatek dlouhodobých záloh k 31. 12. {year} (účet 955)</td>
                      <td className="p-2 text-right font-mono whitespace-nowrap amount-cell w-40">{fmt(annex.repair_fund_table.closing_balance)} Kč</td>
                    </tr>
                  </tbody>
                </table>
                <p className="text-2xs text-fg-2 italic mt-2 leading-relaxed">
                  {annex.repair_fund_table.coverage_note || `Z konečného zůstatku dlouhodobých záloh (${fmt(annex.repair_fund_table.closing_balance)} Kč) je částka ${fmt(checks.bank_balance_221)} Kč uložena na bankovním účtu SVJ (účet 221) a částka ${fmt(checks.advances_314)} Kč je vázána v uhrazených provozních zálohách u dodavatelů energií a vody pro společné prostory (účet 314) do doby jejich ročního vyúčtování.`}
                </p>
              </div>

              <div>
                <h3 className="font-semibold text-fg mb-1">
                  3. Stav peněžních prostředků, pohledávek a závazků
                </h3>
                <p className="text-fg-2 leading-relaxed">
                  Peněžní prostředky na bankovním účtu SVJ ({svj?.bank_account}) činí k rozvahovému dni{' '}
                  <strong>{fmt(checks.bank_balance_221)} Kč</strong>. Pohledávky z titulu poskytnutých provozních záloh dodavatelům energií a vody (účet 314) činí{' '}
                  <strong>{fmt(checks.advances_314)} Kč</strong>. Závazky po lhůtě splatnosti SVJ neeviduje.
                </p>
              </div>
            </div>

            <div className="print-keep grid grid-cols-2 gap-8 pt-8 mt-6 border-t border-line-strong">
              <div>
                <p className="text-fg-3">V {svj?.address || 'sídle SVJ'} dne: {annex?.compiled_date || `15. 1. ${year + 1}`}</p>
              </div>
              <div className="text-center">
                <div className="border-b border-line-strong pb-10"></div>
                <div className="pt-1.5 font-semibold text-fg">{svj?.chairman_name || 'Předseda SVJ'}</div>
                <div className="text-3xs text-fg-3">Podpis statutárního orgánu (předsedy SVJ)</div>
              </div>
            </div>
          </div>
        )}
      </div>
    </Overlay>
  );
}
