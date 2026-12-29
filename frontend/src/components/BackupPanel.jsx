import React, { useState } from 'react';
import { FolderOpen, HardDrive, RefreshCw } from 'lucide-react';
import { getBackupStatus, runBackup, setBackupSecondDir } from '../api';
import { useApi, invalidate } from '../lib/useApi';
import { canChooseFolder, chooseFolder } from '../lib/desktop';
import { toast } from '../ui/toast';

const fmtDateTime = (iso) => (iso ? new Date(iso).toLocaleString('cs-CZ', { dateStyle: 'medium', timeStyle: 'short' }) : 'zatím žádná');

/** Automatická záloha (databáze + přílohy) a složka pro druhou kopii na jiném disku. */
export default function BackupPanel() {
  const { data: st, error } = useApi('backup-status', () => getBackupStatus());
  const [draft, setDraft] = useState(null); // rozepsaná cesta; null = zobrazit uloženou
  const [busy, setBusy] = useState(false);

  const run = async (action, message) => {
    setBusy(true);
    try {
      const res = await action();
      const problem = res.error || (res.second_ok === false && `Druhá záloha: ${res.second_error}`);
      if (problem) toast.error(problem);
      else toast.success(message);
      setDraft(null);
      invalidate('backup-status', 'svj');
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  };

  const browse = async () => {
    try {
      const path = await chooseFolder(st?.second_dir || '');
      if (path) setDraft(path);
    } catch (err) {
      toast.error(`Chyba: ${err.message}`);
    }
  };

  if (error) return <p className="text-xs text-bad">Stav záloh se nepodařilo načíst: {error.message}</p>;
  if (!st) return null;
  const path = draft ?? st.second_dir;

  return (
    <div className="border border-line rounded-md p-5 bg-surface-2/50 space-y-4 text-xs">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 font-semibold text-fg text-sm mb-1">
            <HardDrive className="w-4 h-4 text-accent" /> Automatická záloha
          </div>
          <p className="text-fg-3">Při každém spuštění se zálohuje databáze i všechny přílohy. Poslední: {fmtDateTime(st.last_backup)}.</p>
          <p className="text-fg-3 font-mono break-all mt-0.5">{st.backup_dir}</p>
          {st.error && <p className="text-bad mt-1">{st.error}</p>}
        </div>
        <button type="button" className="btn" disabled={busy} onClick={() => run(runBackup, 'Záloha je hotová.')}>
          <RefreshCw className="w-4 h-4" /> {busy ? 'Zálohuji…' : 'Zálohovat teď'}
        </button>
      </div>

      <div className="pt-3 border-t border-line">
        <label htmlFor="backup-second-dir" className="block font-semibold text-fg-2 mb-1">Druhá kopie na jiném místě</label>
        <p className="text-fg-3 mb-2">Externí disk nebo složka OneDrive či Google Disku. Chrání data při poruše nebo ztrátě počítače.</p>
        <div className="flex flex-wrap gap-2">
          <input
            id="backup-second-dir"
            type="text"
            value={path}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="např. E:\Zalohy"
            className="flex-1 min-w-[220px] px-3 py-2 border border-line-strong rounded-md font-mono bg-surface"
          />
          {canChooseFolder() && (
            <button type="button" className="btn" onClick={browse} disabled={busy}>
              <FolderOpen className="w-4 h-4" /> Vybrat složku
            </button>
          )}
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy || draft === null || draft.trim() === st.second_dir}
            onClick={() => run(() => setBackupSecondDir(draft.trim()), draft.trim() ? 'Druhá záloha je nastavená a hotová.' : 'Druhá záloha je vypnutá.')}
          >
            Uložit
          </button>
        </div>
        {!st.second_dir && <p className="text-warn mt-2">Zálohy jsou jen na tomto počítači. Při poruše disku byste o data přišli.</p>}
        {st.second_dir && st.second_ok === false && (
          <p className="text-bad mt-2">Poslední druhá záloha se nepovedla: {st.second_error}. Naposledy v pořádku: {fmtDateTime(st.second_last_success)}.</p>
        )}
        {st.second_dir && st.second_ok && <p className="text-ok mt-2">Druhá kopie v pořádku: {fmtDateTime(st.second_last_success)}.</p>}
        {st.second_dir && st.second_same_drive && (
          <p className="text-fg-3 mt-1">Složka je na stejném disku jako aplikace. Pokud ji nesynchronizuje cloud, při poruše disku nepomůže.</p>
        )}
      </div>
    </div>
  );
}
