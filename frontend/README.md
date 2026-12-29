# SVJ Správce – frontend

React 19 + Vite + Tailwind 4 (ikony lucide-react). S backendem komunikuje přes `/api` (viz `src/api.js`).

## Vývoj

```bash
npm install
npm run dev
```

Vite běží na http://localhost:5173 a požadavky na `/api` přeposílá na backend na `http://127.0.0.1:8420` – backend musí běžet.

## Build

```bash
npm run build
```

Výstup jde do `../backend/static`, odkud ho servíruje backend.

## Struktura

- `src/components/` – pohledy aplikace, `src/components/accounting/` – části účetního modulu
- `src/lib/useApi.js` – načítání dat (`useApi`) a přenačtení po zápisu (`invalidate`)
- `src/ui/` – toast notifikace (`toast.success/error/info`) a potvrzovací dialog (`await confirm({...})`)
- `npm run lint` – oxlint
