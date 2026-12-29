import React, { useEffect, useRef, useSyncExternalStore } from 'react';
import { CheckCircle2, AlertCircle, Info, X } from 'lucide-react';

/**
 * Jednoduché toast notifikace bez závislostí.
 *
 * Použití kdekoli (i mimo komponenty):
 *   import { toast } from '../ui/toast';
 *   toast.success('Uloženo');  toast.error('Chyba …');  toast.info('…');
 * nebo v komponentě:  const toast = useToast();
 *
 * <Toaster /> musí být jednou vykreslen v kořeni aplikace (main.jsx).
 */

const DURATION = { success: 4000, info: 5000, error: 9000 };

let toasts = [];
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
  return toasts;
}

function dismiss(id) {
  toasts = toasts.filter((t) => t.id !== id);
  emit();
}

function show(type, message, options = {}) {
  const id = nextId++;
  const text = message instanceof Error ? message.message : String(message ?? '');
  toasts = [...toasts, { id, type, message: text }].slice(-5);
  emit();
  const duration = options.duration ?? DURATION[type] ?? 5000;
  if (duration > 0) setTimeout(() => dismiss(id), duration);
  return id;
}

// Záměrně exportujeme i ne-komponentu (globální API), viz popis nahoře.
// eslint-disable-next-line react/only-export-components
export const toast = {
  success: (message, options) => show('success', message, options),
  error: (message, options) => show('error', message, options),
  info: (message, options) => show('info', message, options),
  dismiss,
};

// eslint-disable-next-line react/only-export-components
export function useToast() {
  return toast;
}

const STYLES = {
  success: { icon: CheckCircle2, icon_cls: 'text-ok' },
  error: { icon: AlertCircle, icon_cls: 'text-bad' },
  info: { icon: Info, icon_cls: 'text-fg-3' },
};

export function Toaster() {
  const items = useSyncExternalStore(subscribe, getSnapshot);
  const ref = useRef(null);

  // Kontejner je „manual popover“ → leží v top-layer, takže je vidět i nad otevřeným
  // nativním <dialog>. Při každé změně ho znovu vyneseme nahoru.
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof el.showPopover !== 'function') return;
    try {
      if (el.matches(':popover-open')) el.hidePopover();
      if (items.length > 0) el.showPopover();
    } catch {
      /* prohlížeč bez podpory popover – zůstává fixed z-index */
    }
  }, [items]);

  return (
    <div
      ref={ref}
      popover="manual"
      className="toast-stack no-print fixed z-[100] top-auto bottom-4 right-4 left-4 sm:left-auto sm:w-96 m-0 p-0 border-0 bg-transparent overflow-visible flex flex-col gap-2 pointer-events-none"
      aria-live="polite"
    >
      {items.map((t) => {
        const s = STYLES[t.type] || STYLES.info;
        const Icon = s.icon;
        return (
          <div
            key={t.id}
            role={t.type === 'error' ? 'alert' : 'status'}
            className={`pointer-events-auto flex items-start gap-3 bg-surface text-fg border border-line-strong rounded-lg shadow-lg px-3.5 py-2.5 text-ui`}
          >
            <Icon className={`w-4 h-4 shrink-0 mt-0.5 ${s.icon_cls}`} />
            <p className="flex-1 whitespace-pre-line break-words">{t.message}</p>
            <button
              type="button"
              onClick={() => dismiss(t.id)}
              aria-label="Zavřít oznámení"
              className="text-fg-3 hover:text-fg rounded-sm"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
