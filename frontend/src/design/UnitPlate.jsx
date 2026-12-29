import React from 'react';

/**
 * Cedulka s číslem bytu (podle smaltovaných domovních čísel) – byt je na všech obrazovkách poznat na první pohled.
 * tone: undefined (modrá) | 'ok' | 'warn' | 'bad' | 'muted'; size: undefined | 'lg'
 */
export default function UnitPlate({ n, tone, size, title }) {
  return (
    <span className={`plate ${tone ? `plate-${tone}` : ''} ${size === 'lg' ? 'plate-lg' : ''}`} title={title || `Byt č. ${n}`}>
      <span className="sr-only">Byt č. </span>
      {n}
    </span>
  );
}
