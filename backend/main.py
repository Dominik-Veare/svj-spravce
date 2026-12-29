import os
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse

from database import init_db, backup_db_on_startup
from services.backup import run_backup_in_background
from routers import (
    inspections as inspections_router,
    attachments as attachments_router,
    accounting as accounting_router,
    svj as svj_router,
    apartments as apartments_router,
    documents as documents_router,
    prescriptions as prescriptions_router,
    payments as payments_router,
    expenses as expenses_router,
    settlement as settlement_router,
    dashboard as dashboard_router,
    backup as backup_router,
    bank as bank_router,
    debts as debts_router,
    alerts as alerts_router,
    meetings as meetings_router,
    obligations as obligations_router,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db_backup = backup_db_on_startup()
    init_db()
    backup_thread = run_backup_in_background(db_backup)
    yield
    backup_thread.join(timeout=5)


app = FastAPI(title="SVJ Správce & Účetnictví", version="1.2.0", lifespan=lifespan)

# Moduly v samostatných souborech (backend/routers/), čistá výpočetní logika v backend/services/
for _router_module in (
    inspections_router,
    attachments_router,
    accounting_router,
    svj_router,
    apartments_router,
    documents_router,
    prescriptions_router,
    payments_router,
    expenses_router,
    settlement_router,
    dashboard_router,
    backup_router,
    bank_router,
    debts_router,
    alerts_router,
    meetings_router,
    obligations_router,
):
    app.include_router(_router_module.router)

# QR platby (SPAYD) a evidence doručení vyúčtování
from routers import qr as qr_router, deliveries as deliveries_router  # noqa: E402
app.include_router(qr_router.router)
app.include_router(deliveries_router.router)

# ==========================================
# OCHRANA LOKÁLNÍHO SERVERU
# ==========================================
# Aplikace běží jen na tomto PC a frontend se servíruje ze stejného originu,
# takže CORS NENÍ potřeba. Dříve povolené allow_origins=["*"] umožňovalo
# libovolné webové stránce otevřené v prohlížeči číst nebo mazat data SVJ.
LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "[::1]"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _hostname(value: str) -> str:
    """'localhost:8420' -> 'localhost', 'http://127.0.0.1:5173' -> '127.0.0.1'."""
    value = (value or "").strip().lower()
    if "://" in value:
        value = urlsplit(value).netloc
    if value.startswith("["):
        return value[: value.find("]") + 1]
    return value.split(":")[0]


@app.middleware("http")
async def local_only_guard(request: Request, call_next):
    # 1) Host musí být lokální – chrání proti DNS rebinding útokům.
    if _hostname(request.headers.get("host", "")) not in LOCAL_HOSTNAMES:
        return JSONResponse({"detail": "Nepovolený hostitel"}, status_code=403)
    # 2) Změnové požadavky (POST/PUT/DELETE) smí přijít jen z lokální stránky.
    #    Prohlížeč posílá Origin u každého cross-site požadavku, takže cizí web
    #    neprojde ani s „jednoduchým“ POST bez těla (např. /api/accounting/reset).
    if request.method not in SAFE_METHODS:
        origin = request.headers.get("origin")
        if origin and _hostname(origin) not in LOCAL_HOSTNAMES:
            return JSONResponse({"detail": "Požadavek z cizí stránky byl zablokován"}, status_code=403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Požadavek z cizí stránky byl zablokován"}, status_code=403)
    return await call_next(request)


# Obsluha statických souborů frontendu po sestavení (build)
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
if os.path.exists(STATIC_DIR):
    app.mount("/assets", StaticFiles(directory=os.path.join(STATIC_DIR, "assets")), name="assets")

    @app.get("/{full_path:path}")
    def serve_frontend(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail=f"API endpoint /{full_path} nebyl nalezen")
        # Jen soubory uvnitř static/ – „..“, „C:/…“ ani „//server/…“ nesmí vést jinam.
        # Kontrola je čistě textová, na cizí cestu se vůbec nesahá.
        file_path = os.path.abspath(os.path.join(STATIC_DIR, full_path))
        inside = os.path.normcase(file_path).startswith(os.path.normcase(STATIC_DIR) + os.sep)
        if inside and os.path.isfile(file_path):
            return FileResponse(file_path)
        return FileResponse(os.path.join(STATIC_DIR, "index.html"))
