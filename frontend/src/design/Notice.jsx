import React from 'react';
import { CheckCircle2, AlertCircle, Info, X } from 'lucide-react';

const KIND = {
  ok: { icon: CheckCircle2, bar: 'bg-ok-soft border-ok/25', icon_cls: 'text-ok', role: 'status' },
  bad: { icon: AlertCircle, bar: 'bg-bad-soft border-bad/25', icon_cls: 'text-bad', role: 'alert' },
  warn: { icon: AlertCircle, bar: 'bg-warn-soft border-warn/25', icon_cls: 'text-warn', role: 'status' },
  info: { icon: Info, bar: 'bg-surface border-line', icon_cls: 'text-fg-3', role: 'status' },
};

/** Řádkové oznámení v obsahu: jemně podbarvená plocha podle druhu. */
export default function Notice({ kind = 'ok', children, onClose, className = '' }) {
  const k = KIND[kind] || KIND.info;
  const Icon = k.icon;
  return (
    <div
      role={k.role}
      className={`flex items-start gap-3 px-4 py-3 border ${k.bar} rounded-lg text-ui ${className}`}
    >
      <Icon className={`w-4 h-4 shrink-0 mt-0.5 ${k.icon_cls}`} />
      <div className="flex-1 min-w-0">{children}</div>
      {onClose && (
        <button type="button" onClick={onClose} className="text-fg-3 hover:text-fg" aria-label="Zavřít">
          <X className="w-4 h-4" />
        </button>
      )}
    </div>
  );
}
