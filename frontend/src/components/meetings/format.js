import { bodyName, chairRole } from '../../lib/statutory';
// Pomocné funkce a popisky modulu Shromáždění.

export const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};

export const fmtDate = (iso) => {
  if (!iso) return '–';
  const [y, m, d] = String(iso).slice(0, 10).split('-').map(Number);
  if (!y || !m || !d) return iso;
  return `${d}. ${m}. ${y}`;
};

/** ISO datum + n dní (bez vlivu časového pásma). */
export const addDaysIso = (iso, days) => {
  const [y, m, d] = String(iso || '').slice(0, 10).split('-').map(Number);
  if (!y || !m || !d) return '';
  const dt = new Date(Date.UTC(y, m - 1, d + Number(days || 0)));
  return dt.toISOString().slice(0, 10);
};

/** Počet dní mezi dvěma ISO daty (b − a); null, pokud některé chybí. */
export const daysBetween = (a, b) => {
  const pa = String(a || '').slice(0, 10).split('-').map(Number);
  const pb = String(b || '').slice(0, 10).split('-').map(Number);
  if (pa.length < 3 || pb.length < 3 || pa.some((x) => !x) || pb.some((x) => !x)) return null;
  return Math.round((Date.UTC(pb[0], pb[1] - 1, pb[2]) - Date.UTC(pa[0], pa[1] - 1, pa[2])) / 86400000);
};

export const fmtPct = (v) => `${Number(v ?? 0).toLocaleString('cs-CZ', { maximumFractionDigits: 2 })} %`;

export const STATUS_LABEL = { planned: 'Plánované', held: 'Proběhlo', closed: 'Uzavřené' };
export const STATUS_CLASS = { planned: 'status-warn', held: 'status-ok', closed: 'status-muted' };
export const RESULT_LABEL = { approved: 'Přijato', rejected: 'Nepřijato', pending: 'Nevyhodnoceno' };
export const RESULT_CLASS = { approved: 'status-ok', rejected: 'status-bad', pending: 'status-muted' };
export const VOTE_LABEL = { for: 'Pro', against: 'Proti', abstain: 'Zdržel se' };

export const MAJORITY_TYPES = {
  simple_present: 'Prostá většina přítomných',
  three_quarters_present: 'Tři čtvrtiny přítomných',
  majority_all: 'Většina všech hlasů',
  unanimous: 'Souhlas všech vlastníků',
};

export const RESOLUTION_TYPES = {
  general: 'Obecné usnesení',
  financial_statements: 'Schválení účetní závěrky',
  budget: 'Rozpočet / plán hospodaření',
  contributions: 'Výše příspěvků',
  surplus_carry_over: 'Převod přeplatků do dalšího roku',
  settlement_method: 'Způsob rozúčtování',
  board_election: 'Volba orgánů',
  bylaws_change: 'Změna stanov',
};

/** Typy usnesení, u kterých dává smysl rok (za který rok / od kterého roku). */
export const YEAR_TYPES = new Set(['financial_statements', 'budget', 'contributions', 'surplus_carry_over', 'settlement_method']);

/** Stav lhůty → tón pro Notice. */
export const deadlineTone = (status) =>
  ({ ok: 'ok', pending: 'info', short: 'warn', overdue: 'bad', late: 'warn', missing: 'warn' })[status] || 'info';

export const inputCls = 'px-2.5 h-9 border border-line-strong rounded-md text-ui bg-surface text-fg';
export const textareaCls = 'w-full px-2.5 py-2 border border-line-strong rounded-md text-ui bg-surface text-fg';

export const isPerRollam = (m) => m?.kind === 'per_rollam';

/** Lhůta pro vyjádření per rollam ze stanov (Nastavení). */
export const perRollamDays = (m) => m?.settings?.per_rollam_days ?? 15;

/** Věta o usnášeníschopnosti do pozvánky – u náhradního shromáždění snížené kvórum podle stanov. */
export function quorumSentence(m) {
  if (m?.is_substitute) {
    const orig = m.substitute_for?.meeting_date ? ` svolané na ${fmtDate(m.substitute_for.meeting_date)}` : '';
    return `Shromáždění${orig} nebylo usnášeníschopné, proto se svolává náhradní shromáždění. Podle stanov je náhradní shromáždění `
      + `schopné usnášení za přítomnosti vlastníků jednotek, kteří mají alespoň ${fmtPct(m.quorum_percent ?? 51)} všech hlasů.`;
  }
  return 'Shromáždění je usnášeníschopné, jsou-li přítomni vlastníci jednotek s většinou všech hlasů.';
}

/** Adresáti e-mailu – vlastníci s vyplněným e-mailem. */
export const ownerEmails = (meeting) =>
  [...new Set((meeting?.apartments || []).map((a) => (a.owner_email || '').trim()).filter(Boolean))];

export function buildMailto(emails, subject, body) {
  return `mailto:${emails.map(encodeURIComponent).join(',')}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}

/** Text pozvánky na shromáždění (pro e-mail; tisková verze má stejný obsah). */
export function invitationText(m, svj) {
  const lines = [
    'Vážená paní, vážený pane,',
    '',
    `${bodyName(svj)} ${svj?.name || 'SVJ'} Vás zve na ${m.is_substitute ? 'náhradní shromáždění' : 'shromáždění'} vlastníků jednotek, které se koná`,
    `${fmtDate(m.meeting_date)}${m.meeting_time ? ` v ${m.meeting_time}` : ''}${m.location ? `, místo: ${m.location}` : ''}.`,
    '',
    'Program:',
    ...m.items.map((it) => `${it.order_no}. ${it.title}${it.proposal ? `\n   Návrh usnesení: ${it.proposal}` : ''}`),
    '',
    'Nemůžete-li se zúčastnit osobně, můžete se nechat zastoupit zmocněncem na základě písemné plné moci.',
    quorumSentence(m),
    '',
    'S pozdravem',
    svj?.chairman_name || '',
    `${chairRole(svj)}, ${svj?.name || 'SVJ'}`,
  ];
  if (svj?.chairman_phone) lines.push(`tel. ${svj.chairman_phone}`);
  return lines.join('\n');
}

/** Text výzvy k hlasování per rollam. */
export function perRollamText(m, svj) {
  const lines = [
    'Vážená paní, vážený pane,',
    '',
    `${svj?.name || 'SVJ'} Vás žádá o hlasování mimo zasedání (per rollam) o těchto návrzích usnesení:`,
    '',
    ...m.items.map((it) => `${it.order_no}. ${it.title}\n   Návrh usnesení: ${it.proposal || it.title}`),
    '',
    `Své vyjádření (PRO / PROTI / ZDRŽUJI SE) k jednotlivým bodům zašlete písemně s podpisem do ${perRollamDays(m)} dnů od doručení výzvy, nejpozději do ${fmtDate(m.meeting_date)}.`,
    'K vyjádření doručenému po této lhůtě se nepřihlíží.',
    'Nevyjádříte-li se v této lhůtě, platí, že s návrhem nesouhlasíte.',
    'Usnesení je přijato, vyjádří-li souhlas potřebná většina všech hlasů vlastníků jednotek.',
    '',
    'S pozdravem',
    svj?.chairman_name || '',
    `${chairRole(svj)}, ${svj?.name || 'SVJ'}`,
  ];
  if (svj?.chairman_phone) lines.push(`tel. ${svj.chairman_phone}`);
  return lines.join('\n');
}
