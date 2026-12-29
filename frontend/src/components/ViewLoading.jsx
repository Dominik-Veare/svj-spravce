import React from 'react';

/** Zástupný obsah, než se načte kód obrazovky (lazy import). */
export default function ViewLoading() {
  return (
    <div className="py-16 text-center text-sm text-fg-3" role="status" aria-live="polite">
      Načítám…
    </div>
  );
}
