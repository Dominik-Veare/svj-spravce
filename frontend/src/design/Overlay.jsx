import React, { useEffect, useRef } from 'react';

const FOCUSABLE = 'button:not([disabled]), a[href], input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex="0"]';

/**
 * Pozadí okna s formulářem nebo tiskovým náhledem. Esc zavírá, kurzor skočí do prvního pole
 * a Tab zůstává uvnitř. Klik mimo okno nic nedělá, aby se neztratil rozepsaný formulář.
 */
export default function Overlay({ onClose, label, className = '', children }) {
  const ref = useRef(null);

  useEffect(() => {
    const root = ref.current;
    const previous = document.activeElement;
    if (!root.contains(document.activeElement)) {
      const field = root.querySelector('form input:not([type="hidden"]):not([disabled]), form select:not([disabled])');
      (field || root).focus({ preventScroll: true });
    }
    return () => previous?.focus?.({ preventScroll: true });
  }, []);

  useEffect(() => {
    const onKey = (e) => {
      const root = ref.current;
      const all = document.querySelectorAll('.overlay');
      // Klávesy patří jen nejvyššímu oknu; potvrzovací dialog (<dialog>) si je řeší sám
      if (!root || all[all.length - 1] !== root || document.querySelector('dialog[open]')) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose?.();
      } else if (e.key === 'Tab') {
        const items = [...root.querySelectorAll(FOCUSABLE)].filter((el) => el.offsetParent !== null);
        if (!items.length) return;
        const first = items[0];
        const last = items[items.length - 1];
        const at = document.activeElement;
        if (e.shiftKey && (at === first || !root.contains(at) || at === root)) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && (at === last || !root.contains(at))) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label={label} tabIndex={-1} className={`overlay fixed inset-0 z-50 overflow-y-auto ${className}`}>
      {children}
    </div>
  );
}
