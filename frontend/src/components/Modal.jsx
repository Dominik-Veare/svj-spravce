import React, { useEffect, useId, useRef } from 'react';
import { X } from 'lucide-react';

/**
 * Modální okno postavené na nativním <dialog> (showModal).
 * Zavírá se klávesou Esc / systémovým gestem zpět; obsah je mimo dialog inertní.
 * Rodič řídí zobrazení podmíněným renderováním a dostává onClose.
 */
export default function Modal({ title, subtitle, onClose, children, maxWidth = 'max-w-lg' }) {
  const ref = useRef(null);
  const titleId = useId();

  useEffect(() => {
    const dlg = ref.current;
    if (dlg && !dlg.open) dlg.showModal();
    return () => {
      if (dlg?.open) dlg.close();
    };
  }, []);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onClose={() => {
        // Opožděná událost „close“ z úklidu efektu (StrictMode v dev: mount → cleanup → mount)
        // dorazí, když je dialog už znovu otevřený – tu ignorujeme, jinak by se okno hned zavřelo.
        if (ref.current?.open) return;
        onClose?.();
      }}
      onCancel={(e) => {
        // Esc – necháme rodiče odmountovat dialog
        e.preventDefault();
        onClose?.();
      }}
      className={`modal-window w-[calc(100%-2rem)] ${maxWidth} p-6 m-auto max-h-[calc(100dvh-2rem)] overflow-y-auto`}
    >
      <div className="flex items-start justify-between gap-4 mb-4">
        <div>
          <h3 id={titleId} className="text-lg font-semibold">{title}</h3>
          {subtitle && <p className="text-xs text-fg-3 mt-0.5">{subtitle}</p>}
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Zavřít"
          className="btn btn-ghost btn-icon -mr-1.5 -mt-1"
        >
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}
