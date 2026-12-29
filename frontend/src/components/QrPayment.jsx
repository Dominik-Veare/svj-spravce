import React, { useEffect, useState } from 'react';
import { Download, Printer } from 'lucide-react';
import Modal from './Modal';
import Notice from '../design/Notice';
import { saveBinaryFile } from '../lib/desktop';
import { toast } from '../ui/toast';
import { fmtNum as fmtCzk } from '../lib/format';

const fmtDate = (iso) => (iso ? iso.split('-').reverse().map(Number).join('. ') : '');

/** SVG z backendu → data URL pro <img> (QR je vždy černý na bílém, i v tmavém režimu). */
const qrSvgDataUrl = (svg) => `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;

/** Obrázek QR kódu s bílým okrajem (quiet zone je součástí SVG). */
export function QrImage({ svg, size = 200, className = '' }) {
  if (!svg) return null;
  return (
    <img
      src={qrSvgDataUrl(svg)}
      width={size}
      height={size}
      alt="QR Platba"
      className={`bg-white block ${className}`}
      style={{ imageRendering: 'pixelated', width: size, height: size }}
    />
  );
}

/** Převod SVG QR kódu na PNG (base64 data URL) – pro uložení jako obrázek. */
async function svgToPngDataUrl(svg, px = 600) {
  const sized = svg.replace('<svg ', `<svg width="${px}" height="${px}" `);
  const img = new Image();
  img.src = qrSvgDataUrl(sized);
  await img.decode();
  const canvas = document.createElement('canvas');
  canvas.width = px;
  canvas.height = px;
  const ctx = canvas.getContext('2d');
  ctx.imageSmoothingEnabled = false;
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, px, px);
  ctx.drawImage(img, 0, 0, px, px);
  return canvas.toDataURL('image/png');
}

const escapeHtml = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

/** Vytiskne QR s údaji o platbě na bílý papír (skrytý iframe – nezávisle na stránce aplikace). */
function printQr(qr, title) {
  const rows = [
    ['Příjemce', qr.recipient],
    ['Účet', `${qr.account} (IBAN ${qr.iban_formatted})`],
    ['Částka', `${fmtCzk(qr.amount)} Kč`],
    ['Variabilní symbol', qr.vs || '—'],
    ['Zpráva pro příjemce', qr.message],
    ...(qr.due_date ? [['Splatnost', fmtDate(qr.due_date)]] : []),
  ];
  const html = `<!doctype html><html lang="cs"><head><meta charset="utf-8"><title>${escapeHtml(title)}</title>
<style>
  @page { size: A4; margin: 18mm; }
  html, body { background: #fff; color: #111; font-family: "Segoe UI", system-ui, sans-serif; }
  h1 { font-size: 16pt; font-weight: 600; margin: 0 0 4mm; }
  p.sub { font-size: 10pt; color: #555; margin: 0 0 8mm; }
  .wrap { display: flex; gap: 10mm; align-items: flex-start; }
  img { width: 60mm; height: 60mm; image-rendering: pixelated; }
  table { border-collapse: collapse; font-size: 11pt; }
  td { padding: 1.5mm 4mm 1.5mm 0; vertical-align: top; }
  td:first-child { color: #555; white-space: nowrap; }
  .note { margin-top: 10mm; font-size: 9pt; color: #555; }
</style></head><body>
<h1>${escapeHtml(title)}</h1>
<p class="sub">QR Platba – naskenujte v aplikaci své banky.</p>
<div class="wrap"><img src="${qrSvgDataUrl(qr.svg)}" alt="QR Platba">
<table>${rows.map(([k, v]) => `<tr><td>${escapeHtml(k)}</td><td>${escapeHtml(v)}</td></tr>`).join('')}</table></div>
<p class="note">Vyhotoveno ${escapeHtml(new Date().toLocaleDateString('cs-CZ'))}.</p>
</body></html>`;
  const iframe = document.createElement('iframe');
  iframe.setAttribute('aria-hidden', 'true');
  iframe.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0;';
  document.body.appendChild(iframe);
  const doc = iframe.contentDocument;
  doc.open();
  doc.write(html);
  doc.close();
  const cleanup = () => setTimeout(() => iframe.remove(), 500);
  const go = () => {
    try {
      iframe.contentWindow.focus();
      iframe.contentWindow.addEventListener('afterprint', cleanup, { once: true });
      iframe.contentWindow.print();
    } catch (err) {
      toast.error(`Tisk se nepodařil: ${err.message}`);
      cleanup();
    }
  };
  const img = doc.querySelector('img');
  if (img && !img.complete) img.onload = go;
  else go();
}

/** Údaje platby (účet, částka, VS …) vedle QR kódu. */
export function QrDetails({ qr, compact = false }) {
  const row = (label, value, mono = false) => (
    <div className="flex justify-between gap-3">
      <span className="text-fg-3">{label}</span>
      <span className={`text-fg text-right ${mono ? 'font-mono' : 'font-medium'}`}>{value}</span>
    </div>
  );
  return (
    <div className={`text-xs space-y-1 ${compact ? '' : 'min-w-[220px]'}`}>
      {row('Částka', `${fmtCzk(qr.amount)} Kč`)}
      {row('Účet SVJ', qr.account, true)}
      {!compact && row('IBAN', qr.iban_formatted, true)}
      {row('Variabilní symbol', qr.vs || '—', true)}
      {row('Zpráva', qr.message)}
      {qr.due_date && row('Splatnost', fmtDate(qr.due_date))}
    </div>
  );
}

/**
 * Modální okno „QR k platbě“.
 *   variants: [{ id, label, load: () => Promise<qr> }] – např. celý předpis / zbývající částka
 */
export function QrPaymentModal({ title, subtitle, variants, fileName = 'qr-platba', onClose }) {
  const [variantId, setVariantId] = useState(variants[0]?.id);
  const [state, setState] = useState({ loading: true, qr: null, error: null });
  const variant = variants.find((v) => v.id === variantId) || variants[0];

  useEffect(() => {
    let alive = true;
    setState({ loading: true, qr: null, error: null });
    variant.load()
      .then((qr) => alive && setState({ loading: false, qr, error: null }))
      .catch((err) => alive && setState({ loading: false, qr: null, error: err.message }));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [variantId]);

  const { qr, loading, error } = state;

  const handleSave = async () => {
    try {
      const png = await svgToPngDataUrl(qr.svg);
      const path = await saveBinaryFile(`${fileName}.png`, png, 'image/png');
      if (path) toast.success(`QR kód uložen: ${path}`);
    } catch (err) {
      toast.error(`Uložení QR kódu se nepodařilo: ${err.message}`);
    }
  };

  return (
    <Modal title={title} subtitle={subtitle} onClose={onClose} maxWidth="max-w-xl">
      {variants.length > 1 && (
        <div className="tabs mb-4" role="tablist">
          {variants.map((v) => (
            <button
              key={v.id}
              role="tab"
              aria-selected={v.id === variant.id}
              onClick={() => setVariantId(v.id)}
              className="tab"
            >
              {v.label}
            </button>
          ))}
        </div>
      )}

      {loading && <div className="py-12 text-center text-sm text-fg-3">Připravuji QR kód…</div>}

      {error && (
        <Notice kind="bad">
          <p className="font-semibold">QR platbu nelze vytvořit</p>
          <p className="text-xs text-fg-2 mt-0.5">{error}</p>
        </Notice>
      )}

      {qr && (
        <>
          <div className="flex flex-col sm:flex-row gap-5 items-center sm:items-start">
            <div className="p-2 bg-white border border-line rounded-md shrink-0">
              <QrImage svg={qr.svg} size={200} />
            </div>
            <QrDetails qr={qr} />
          </div>
          {qr.warnings?.length > 0 && (
            <Notice kind="warn" className="mt-3">
              {qr.warnings.map((w) => <div key={w} className="text-xs">{w}</div>)}
            </Notice>
          )}
          <p className="text-2xs text-fg-3 mt-3">
            Standard QR Platba (SPAYD) – vlastník naskenuje kód v mobilním bankovnictví a platba se předvyplní.
          </p>
        </>
      )}

      <div className="flex flex-wrap justify-end gap-2 pt-4 mt-4 border-t border-line">
        <button onClick={handleSave} disabled={!qr} className="btn">
          <Download /> Uložit obrázek
        </button>
        <button onClick={() => printQr(qr, title)} disabled={!qr} className="btn">
          <Printer /> Vytisknout
        </button>
        <button onClick={onClose} className="btn btn-primary">Zavřít</button>
      </div>
    </Modal>
  );
}

