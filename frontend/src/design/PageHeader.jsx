import React from 'react';

/** Záhlaví obrazovky: nadpis + řádek vysvětlení vlevo, akce vpravo (nejdůležitější úplně vpravo). */
export default function PageHeader({ title, meta, actions, className = '' }) {
  return (
    <div className={`page-header flex flex-col min-[58rem]:flex-row min-[58rem]:items-start justify-between gap-x-6 gap-y-4 ${className}`}>
      <div className="min-w-0">
        <h1 className="text-[26px] leading-tight font-bold tracking-tight">{title}</h1>
        {meta && <p className="text-sm text-fg-3 mt-1 max-w-[95ch]">{meta}</p>}
      </div>
      {actions && <div className="no-print flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
    </div>
  );
}
