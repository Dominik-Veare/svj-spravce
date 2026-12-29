import React, { useEffect, useId, useRef, useSyncExternalStore } from 'react';
import { AlertTriangle } from 'lucide-react';

/**
 * Potvrzovací dialog s promise API (náhrada window.confirm).
 *
 *   import { confirm } from '../ui/ConfirmDialog';
 *   const ok = await confirm({ title, message, confirmLabel, cancelLabel, danger });
 *   if (!ok) return;
 *
 * <ConfirmDialogHost /> musí být jednou vykreslen v kořeni aplikace (main.jsx).
 */

let current = null; // { id, title, message, confirmLabel, cancelLabel, danger, resolve }
let nextId = 1;
const listeners = new Set();

function emit() {
  for (const l of listeners) l();
}

function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function getSnapshot() {
  return current;
}

// Záměrně exportujeme i ne-komponentu (promise API), viz popis nahoře.
// eslint-disable-next-line react/only-export-components
export function confirm(options = {}) {
  const opts = typeof options === 'string' ? { message: options } : options;
  // Případný otevřený dialog se zavře jako „zrušeno“
  if (current) current.resolve(false);
  return new Promise((resolve) => {
    current = {
      id: nextId++,
      title: opts.title || 'Potvrzení',
      message: opts.message || '',
      confirmLabel: opts.confirmLabel || 'Potvrdit',
      cancelLabel: opts.cancelLabel || 'Zrušit',
      danger: !!opts.danger,
      resolve,
    };
    emit();
  });
}

// eslint-disable-next-line react/only-export-components
export function useConfirm() {
  return confirm;
}

function close(result) {
  if (!current) return;
  const { resolve } = current;
  current = null;
  emit();
  resolve(result);
}

function ConfirmDialogInner({ request }) {
  const ref = useRef(null);
  const confirmBtnRef = useRef(null);
  const cancelBtnRef = useRef(null);
  const titleId = useId();
  const descId = useId();

  useEffect(() => {
    const dlg = ref.current;
    if (dlg && !dlg.open) dlg.showModal();
    // U destruktivních akcí výchozí fokus na „Zrušit“
    (request.danger ? cancelBtnRef : confirmBtnRef).current?.focus();
    return () => {
      if (dlg?.open) dlg.close();
    };
  }, [request]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      aria-describedby={descId}
      onCancel={(e) => {
        e.preventDefault();
        close(false);
      }}
      className="modal-window w-[calc(100%-2rem)] max-w-md p-6 m-auto"
    >
      <div className="flex items-start gap-3">
        {request.danger && (
          <AlertTriangle className="w-5 h-5 shrink-0 mt-0.5 text-bad" />
        )}
        <div className="flex-1 min-w-0">
          <h3 id={titleId} className="text-base font-semibold">{request.title}</h3>
          {request.message && (
            <p id={descId} className="mt-1.5 text-sm text-fg-2 whitespace-pre-line break-words">
              {request.message}
            </p>
          )}
        </div>
      </div>
      <div className="mt-5 flex justify-end gap-2">
        <button
          ref={cancelBtnRef}
          type="button"
          onClick={() => close(false)}
          className="btn"
        >
          {request.cancelLabel}
        </button>
        <button
          ref={confirmBtnRef}
          type="button"
          onClick={() => close(true)}
          className={`btn ${request.danger ? 'btn-danger-solid' : 'btn-primary'}`}
        >
          {request.confirmLabel}
        </button>
      </div>
    </dialog>
  );
}

export default function ConfirmDialogHost() {
  const request = useSyncExternalStore(subscribe, getSnapshot);
  if (!request) return null;
  return <ConfirmDialogInner key={request.id} request={request} />;
}
