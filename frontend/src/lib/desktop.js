// Integrace s desktopovou aplikací (backend/desktop.py, pywebview).
// V běžném prohlížeči (vývoj přes Vite) se použije webové chování.
import { attachmentUrl } from '../api';

export const isDesktop = () => Boolean(window.pywebview?.api);

/** Uloží textový soubor – v aplikaci přes dialog „Uložit jako“, v prohlížeči jako stažení. */
export async function saveTextFile(filename, text, mime = 'text/plain;charset=utf-8') {
  if (isDesktop()) {
    const path = await window.pywebview.api.save_file(filename, text);
    return path || null; // null = uživatel dialog zrušil
  }
  const blob = new Blob([text], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
  return filename;
}

/** Otevře přílohu – v aplikaci ve výchozím programu Windows, v prohlížeči v nové kartě. */
export function openAttachment(id) {
  if (isDesktop()) {
    return window.pywebview.api.open_attachment(id);
  }
  window.open(attachmentUrl(id), '_blank', 'noopener');
  return Promise.resolve(null);
}

/** onClick pro odkaz na přílohu: v aplikaci zachytí kliknutí a otevře soubor nativně. */
export function attachmentClickHandler(id, onError) {
  return (e) => {
    if (!isDesktop()) return; // prohlížeč: nechat výchozí chování odkazu
    e.preventDefault();
    openAttachment(id).catch((err) => onError?.(err));
  };
}

/** Uloží binární soubor (base64 nebo data: URL) – v aplikaci přes „Uložit jako“, v prohlížeči jako stažení. */
export async function saveBinaryFile(filename, base64OrDataUrl, mime = 'application/octet-stream') {
  const b64 = String(base64OrDataUrl).replace(/^data:[^,]*,/, '');
  if (isDesktop() && window.pywebview.api.save_file_base64) {
    const path = await window.pywebview.api.save_file_base64(filename, b64);
    return path || null;
  }
  const a = document.createElement('a');
  a.href = `data:${mime};base64,${b64}`;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  return filename;
}

/** Lze vybrat složku systémovým dialogem? Jen v desktopové aplikaci. */
export const canChooseFolder = () => Boolean(isDesktop() && window.pywebview.api.choose_folder);

/** Dialog pro výběr složky; null = zrušeno. */
export async function chooseFolder(current = '') {
  return (await window.pywebview.api.choose_folder(current)) || null;
}

/** Lze uložit aktuální stránku (tiskovou sestavu) přímo do PDF? Jen v desktopové aplikaci. */
export const canSavePdf = () => Boolean(isDesktop() && window.pywebview.api.save_pdf);

/** Uloží právě zobrazenou tiskovou sestavu do PDF (WebView2 PrintToPdf). null = dialog zrušen. */
export async function savePagePdf(filename) {
  if (!canSavePdf()) throw new Error('Uložení do PDF je dostupné jen v desktopové aplikaci.');
  const path = await window.pywebview.api.save_pdf(filename);
  return path || null;
}

/** Otevře předvyplněný e-mail (mailto:) ve výchozím poštovním programu. */
export function openMailto(url) {
  if (isDesktop() && window.pywebview.api.open_mailto) {
    return window.pywebview.api.open_mailto(url);
  }
  window.location.href = url;
  return Promise.resolve(true);
}
