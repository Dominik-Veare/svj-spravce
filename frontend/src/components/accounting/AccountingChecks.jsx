import React from 'react';
import { fmt } from './constants';
import StatRow from '../../design/StatRow';
import Notice from '../../design/Notice';

/** Kontrolní čísla (podvojnost, bilance, fond oprav, HV & daň) + vysvětlivky rozdílů. */
export default function AccountingChecks({
  checks,
  journal,
}) {
  const b = checks.repair_fund_difference_breakdown || {};
  const rfDiff = Math.abs(checks.repair_fund_difference_955_vs_app || 0) >= 0.01;
  const bankMismatch = checks.app_bank_balance !== undefined && !checks.bank_matches_app;

  const details = [
    `Rozvaha: účet 221 (banka) ${fmt(checks.bank_balance_221)} Kč · účet 314 (zálohy) ${fmt(checks.advances_314)} Kč`,
    checks.advances_settled === false && {
      tone: 'text-warn',
      text: 'Průběžný pohled bez ročního vypořádání záloh. Závěrku k 31. 12. tiskněte v pohledu „Celý rok“.',
    },
    bankMismatch && {
      tone: 'text-warn',
      text: `Nástěnka uvádí zůstatek ${fmt(checks.app_bank_balance)} Kč – rozdíl u pohybů zapsaných k jinému roku`,
    },
    checks.app_repair_fund_balance !== undefined &&
      `Fond oprav v aplikaci (nástěnka, vyúčtování): ${fmt(checks.app_repair_fund_balance)} Kč` +
        (rfDiff
          ? ` · rozdíl proti 955 ${fmt(checks.repair_fund_difference_955_vs_app)} Kč = neuhrazené předpisy ${fmt(b.unpaid_prescribed_contributions)} Kč` +
            ` + zálohy dodavatelům (314) ${fmt(b.supplier_advances_314_covered_by_fund)} Kč` +
            (Math.abs(b.previous_years || 0) >= 0.01 ? ` + z minulých let ${fmt(b.previous_years)} Kč` : '') +
            (Math.abs(b.other || 0) >= 0.01 ? ` + ostatní ${fmt(b.other)} Kč` : '')
          : ''),
    (checks.services_cost_settled_against_324 || 0) > 0 &&
      `Služby zúčtované proti zálohám (324): ${fmt(checks.services_cost_settled_against_324)} Kč`,
    checks.dppo_reason && `Daň z příjmů: ${checks.dppo_reason}`,
  ].filter(Boolean);

  return (
    <div>
      <StatRow
        items={[
          {
            label: 'Podvojnost (MD = D)',
            value: `${fmt(checks.total_debit)} Kč`,
            note: checks.is_balanced_md_d ? `souhlasí · ${journal.length} zápisů` : 'obraty Má dáti a Dal nesouhlasí',
            noteTone: checks.is_balanced_md_d ? 'ok' : 'bad',
          },
          {
            label: 'Rozvaha (aktiva = pasiva)',
            value: `${fmt(checks.assets_total)} Kč`,
            note: checks.is_balanced_bs ? 'souhlasí' : 'aktiva a pasiva nesedí',
            noteTone: checks.is_balanced_bs ? 'ok' : 'bad',
          },
          {
            label: 'Fond oprav (účet 955)',
            value: `${fmt(checks.repair_fund_955)} Kč`,
            note: 'kryto účty 221 a 314',
          },
          {
            label: 'Hospodářský výsledek',
            value: `${fmt(checks.profit_loss)} Kč`,
            note: 'bez daně z příjmů (DPPO)',
            title: checks.dppo_reason,
          },
        ]}
      />
      {details.length > 0 && (
        <div className="mt-3 space-y-2">
          {details.filter((d) => typeof d === 'object').map((d) => <Notice key={d.text} kind="warn">{d.text}</Notice>)}
          <details className="text-xs text-fg-2">
            <summary className="link inline-block py-1">Jak kontroly vycházejí</summary>
            <ul className="mt-1 space-y-1">
              {details.filter((d) => typeof d === 'string').map((d) => <li key={d}>{d}</li>)}
            </ul>
          </details>
        </div>
      )}
    </div>
  );
}
