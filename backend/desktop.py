"""SVJ Správce – desktopová aplikace.

Otevře aplikaci ve vlastním okně (Microsoft Edge WebView2) bez konzole a bez
prohlížeče. Backend běží uvnitř tohoto procesu jen na rozhraní 127.0.0.1
na náhodném volném portu – zvenku není dostupný a nekoliduje s jinými programy.
Zavřením okna se celá aplikace ukončí.

Spuštění: `.venv\\Scripts\\pythonw.exe backend\\desktop.py` (dělá to zástupce na ploše).
"""
import ctypes
import logging
import os
import re
import socket
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import urllib.request

FROZEN = getattr(sys, "frozen", False)  # True = zabalená verze (SVJ-Spravce.exe)
BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))


def _find_project_dir() -> str:
    """Složka s daty (svj_data.db, archiv/, zalohy/, logs/).

    Ze zdrojáků: kořen projektu (nad backend/). Zabalená verze leží v
    <projekt>/aplikace/SVJ-Spravce/SVJ-Spravce.exe – data hledáme v nadřazených
    složkách exe, jinak bereme <projekt> (o dvě úrovně výš). Verze z instalátoru má vedle
    exe soubor instalovano.txt a data v %LOCALAPPDATA%\\SVJ Spravce\\data, aby je aktualizace
    ani odinstalace programu nesmazala. Lze přepsat SVJ_DATA_DIR.
    """
    if os.environ.get("SVJ_DATA_DIR"):
        return os.path.abspath(os.environ["SVJ_DATA_DIR"])
    if not FROZEN:
        return os.path.dirname(BACKEND_DIR)
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    if os.path.isfile(os.path.join(exe_dir, "instalovano.txt")) and os.environ.get("LOCALAPPDATA"):
        return os.path.join(os.environ["LOCALAPPDATA"], "SVJ Spravce", "data")
    candidate = exe_dir
    for _ in range(3):
        if os.path.isfile(os.path.join(candidate, "svj_data.db")):
            return candidate
        candidate = os.path.dirname(candidate)
    return os.path.dirname(os.path.dirname(exe_dir))


PROJECT_DIR = _find_project_dir()
# Cesty pro database.py (čte je při importu) – jen pokud je nenastavil uživatel
os.environ.setdefault("SVJ_DB_PATH", os.path.join(PROJECT_DIR, "svj_data.db"))
os.environ.setdefault("SVJ_ARCHIVE_DIR", os.path.join(PROJECT_DIR, "archiv"))
os.environ.setdefault("SVJ_BACKUP_DIR", os.path.join(PROJECT_DIR, "zalohy"))
LOG_DIR = os.path.join(PROJECT_DIR, "logs")
APP_TITLE = "SVJ Správce"

# pythonw.exe nemá konzoli → stdout/stderr jsou None; přesměrovat do logu,
# jinak by uvicorn/logging při prvním zápisu spadl.
os.makedirs(LOG_DIR, exist_ok=True)
_log_file = open(os.path.join(LOG_DIR, "aplikace.log"), "a", encoding="utf-8", buffering=1)
if sys.stdout is None:
    sys.stdout = _log_file
if sys.stderr is None:
    sys.stderr = _log_file
logging.basicConfig(
    stream=_log_file, level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("svj.desktop")

# pywebview odvozuje základní cestu ze sys.argv[0] – musí být absolutní, než změníme pracovní složku
sys.argv[0] = os.path.abspath(sys.argv[0] or __file__)
os.chdir(BACKEND_DIR)
sys.path.insert(0, BACKEND_DIR)


def _message_box(text: str, title: str = APP_TITLE, error: bool = True):
    flags = 0x10 if error else 0x40  # MB_ICONERROR / MB_ICONINFORMATION
    try:
        ctypes.windll.user32.MessageBoxW(None, text, title, flags)
    except Exception:
        pass


def _single_instance() -> bool:
    """Zabrání dvojímu spuštění nad stejnou databází (zámek je vázaný na složku s daty)."""
    try:
        import hashlib
        # Pevný název hlídá instalátor (AppMutex), aby nepřepisoval běžící aplikaci
        ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\SVJSpravceBezi")
        key = hashlib.sha1(os.path.normcase(os.path.abspath(PROJECT_DIR)).encode("utf-8")).hexdigest()[:16]
        ctypes.windll.kernel32.CreateMutexW(None, False, f"Local\\SVJSpravceDesktop-{key}")
        return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS
    except Exception:
        return True


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _print_to_pdf(window, path: str, timeout: float = 60.0) -> bool:
    """Vytiskne obsah okna pywebview (Edge WebView2) do PDF na A4. Volá se z vlákna js_api."""
    from threading import Event

    from System import Action, Boolean, Func, Object  # pythonnet – součást pywebview na Windows
    from System.Threading.Tasks import Task

    control = window.native.browser.webview  # Microsoft.Web.WebView2.WinForms.WebView2
    done = Event()
    outcome = {"ok": False, "error": None}

    def _finished(task):
        try:
            outcome["ok"] = bool(task.Result)
        except Exception as e:  # noqa: BLE001
            outcome["error"] = e
        finally:
            done.set()

    def _start():
        core = control.CoreWebView2
        settings = core.Environment.CreatePrintSettings()
        settings.PageWidth = 8.27    # A4 v palcích
        settings.PageHeight = 11.69
        settings.MarginTop = settings.MarginBottom = 0.4
        settings.MarginLeft = settings.MarginRight = 0.4
        settings.ShouldPrintBackgrounds = True
        settings.ShouldPrintHeaderAndFooter = False
        core.PrintToPdfAsync(path, settings).ContinueWith(Action[Task[Boolean]](_finished))
        return None

    control.Invoke(Func[Object](_start))  # CoreWebView2 jen z UI vlákna
    if not done.wait(timeout):
        log.error("PrintToPdf: vypršel časový limit")
        return False
    if outcome["error"] is not None:
        log.error("PrintToPdf selhal: %s", outcome["error"])
        return False
    return outcome["ok"] and os.path.isfile(path)


class DesktopApi:
    """Funkce volatelné z frontendu přes `window.pywebview.api.*`."""

    def __init__(self, base_url: str):
        self._base_url = base_url
        self._window = None

    def save_file(self, filename: str, content: str):
        """Uloží textový soubor (záloha JSON, CSV) přes nativní dialog „Uložit jako“."""
        name = os.path.basename(filename or "soubor.txt")
        ext = os.path.splitext(name)[1].lstrip(".") or "txt"
        path = self._ask_save_path(name, ext, f"Soubor .{ext}")
        if not path:
            return None
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(content)
        return path

    def _ask_save_path(self, name: str, ext: str, label: str):
        import webview
        result = self._window.create_file_dialog(
            webview.FileDialog.SAVE,
            directory=os.path.join(os.path.expanduser("~"), "Documents"),
            save_filename=name,
            file_types=(f"{label} (*.{ext})", "Všechny soubory (*.*)"),
        )
        if not result:
            return None
        return result if isinstance(result, str) else result[0]

    def choose_folder(self, current: str = ""):
        """Dialog pro výběr složky (druhá záloha). None = zrušeno."""
        import webview
        start = current if current and os.path.isdir(current) else os.path.expanduser("~")
        result = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=start)
        if not result:
            return None
        return result if isinstance(result, str) else result[0]

    def save_file_base64(self, filename: str, b64: str):
        """Uloží binární soubor (obrázek QR kódu PNG …) předaný jako base64 přes dialog „Uložit jako“."""
        import base64
        name = os.path.basename(filename or "soubor.bin")
        ext = os.path.splitext(name)[1].lstrip(".") or "bin"
        path = self._ask_save_path(name, ext, f"Soubor .{ext}")
        if not path:
            return None
        data = base64.b64decode((b64 or "").split(",", 1)[-1])
        with open(path, "wb") as f:
            f.write(data)
        return path

    def save_pdf(self, filename: str):
        """Uloží AKTUÁLNĚ zobrazenou stránku jako PDF (A4, tiskové styly @media print).

        Používá vestavěné CoreWebView2.PrintToPdfAsync z WebView2 – žádná další knihovna.
        Frontend před voláním zobrazí tiskovou sestavu (ostatní obsah má třídu no-print).
        """
        name = os.path.basename(filename or "dokument.pdf")
        if not name.lower().endswith(".pdf"):
            name += ".pdf"
        path = self._ask_save_path(name, "pdf", "Dokument PDF")
        if not path:
            return None
        ok = _print_to_pdf(self._window, path)
        if not ok:
            raise RuntimeError("PDF se nepodařilo vytvořit (WebView2 PrintToPdf selhal).")
        return path

    def open_mailto(self, uri: str):
        """Otevře předvyplněný e-mail ve výchozím poštovním programu Windows (jen odkazy mailto:)."""
        uri = str(uri or "")
        if not uri.lower().startswith("mailto:"):
            raise ValueError("Povoleny jsou jen odkazy mailto:")
        os.startfile(uri)
        return True

    def open_attachment(self, att_id: int):
        """Stáhne přílohu do dočasné složky a otevře ji ve výchozím programu (PDF, foto)."""
        url = f"{self._base_url}/api/attachments/{int(att_id)}/download?inline=false"
        with urllib.request.urlopen(url, timeout=30) as resp:
            data = resp.read()
            disp = resp.headers.get("Content-Disposition", "")
        m = re.search(r"filename\*=utf-8''([^;]+)", disp, re.I) or re.search(r'filename="?([^";]+)"?', disp)
        name = urllib.parse.unquote(m.group(1)) if m else f"priloha-{att_id}"
        name = re.sub(r'[\\/:*?"<>|]', "_", os.path.basename(name))
        folder = os.path.join(tempfile.gettempdir(), "svj-spravce-prilohy")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{int(att_id)}_{name}")
        with open(path, "wb") as f:
            f.write(data)
        os.startfile(path)
        return path


# ==========================================
# STAV OKNA (maximalizace, velikost, pozice) MEZI SPUŠTĚNÍMI
# ==========================================
# Ukládá se přes Win32 GetWindowPlacement: ten vrací i „obnovenou“ velikost okna,
# když je zavřené maximalizované, a funguje správně s různým DPI monitorů.
from ctypes import wintypes  # noqa: E402

WINDOW_STATE_FILE = os.path.join(os.environ.get("LOCALAPPDATA", PROJECT_DIR), "SVJ Spravce", "window.json")
SW_SHOWNORMAL, SW_SHOWMINIMIZED, SW_SHOWMAXIMIZED = 1, 2, 3
WPF_RESTORETOMAXIMIZED = 0x0002


class _WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [
        ("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
        ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
        ("rcNormalPosition", wintypes.RECT),
    ]


def _find_own_window(title: str):
    """HWND hlavního okna této aplikace (podle titulku a ID procesu)."""
    user32 = ctypes.windll.user32
    pid = os.getpid()
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _cb(hwnd, _lparam):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if buf.value == title:
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(_cb, 0)
    return found[0] if found else None


def load_window_state() -> dict:
    """Uložený stav okna; při prvním spuštění (nebo chybě) maximalizované okno."""
    try:
        import json
        with open(WINDOW_STATE_FILE, encoding="utf-8") as f:
            st = json.load(f)
        if isinstance(st, dict):
            return st
    except Exception:
        pass
    return {"maximized": True}


def save_window_state(title: str):
    try:
        import json
        hwnd = _find_own_window(title)
        if not hwnd:
            return
        wp = _WINDOWPLACEMENT()
        wp.length = ctypes.sizeof(_WINDOWPLACEMENT)
        if not ctypes.windll.user32.GetWindowPlacement(hwnd, ctypes.byref(wp)):
            return
        if wp.showCmd == SW_SHOWMINIMIZED:
            maximized = bool(wp.flags & WPF_RESTORETOMAXIMIZED)  # minimalizované → stav před minimalizací
        else:
            maximized = wp.showCmd == SW_SHOWMAXIMIZED
        r = wp.rcNormalPosition
        st = {"maximized": maximized, "left": r.left, "top": r.top, "right": r.right, "bottom": r.bottom}
        os.makedirs(os.path.dirname(WINDOW_STATE_FILE), exist_ok=True)
        with open(WINDOW_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(st, f)
        log.info("Stav okna uložen: %s", st)
    except Exception:
        log.exception("Stav okna se nepodařilo uložit")


def apply_window_state(title: str, st: dict):
    """Obnoví velikost/pozici (jen pokud leží na připojeném monitoru) a maximalizaci."""
    try:
        user32 = ctypes.windll.user32
        hwnd = _find_own_window(title)
        if not hwnd:
            return
        wp = _WINDOWPLACEMENT()
        wp.length = ctypes.sizeof(_WINDOWPLACEMENT)
        user32.GetWindowPlacement(hwnd, ctypes.byref(wp))
        keys = ("left", "top", "right", "bottom")
        if all(isinstance(st.get(k), int) for k in keys):
            rect = wintypes.RECT(*(st[k] for k in keys))
            w, h = rect.right - rect.left, rect.bottom - rect.top
            on_monitor = user32.MonitorFromRect(ctypes.byref(rect), 0)  # MONITOR_DEFAULTTONULL
            if w >= 600 and h >= 400 and on_monitor:
                wp.rcNormalPosition = rect
        wp.showCmd = SW_SHOWMAXIMIZED if st.get("maximized") else SW_SHOWNORMAL
        wp.flags = 0
        user32.SetWindowPlacement(hwnd, ctypes.byref(wp))
    except Exception:
        log.exception("Stav okna se nepodařilo obnovit")


def main():
    if not _single_instance():
        _message_box("SVJ Správce už je spuštěný.", error=False)
        return

    try:
        import uvicorn
        import webview
        from main import app
    except Exception:
        log.exception("Import selhal")
        _message_box("Aplikaci se nepodařilo spustit (chybí knihovny?).\n\n"
                     + traceback.format_exc(limit=3) + "\nPodrobnosti: logs\\aplikace.log")
        return

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                            log_config=None, access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="svj-backend", daemon=True)
    thread.start()

    # Počkat, až backend naběhne (lifespan = záloha DB + migrace)
    deadline = time.time() + 60
    while not server.started:
        if not thread.is_alive() or time.time() > deadline:
            log.error("Backend nenaběhl")
            _message_box("Backend aplikace se nepodařilo spustit.\nPodrobnosti: logs\\aplikace.log")
            return
        time.sleep(0.05)
    log.info("Backend běží na %s", base_url)

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SVJ.Spravce")
    except Exception:
        pass

    api = DesktopApi(base_url)
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    win_state = load_window_state()
    window = webview.create_window(
        APP_TITLE, base_url, js_api=api,
        width=1440, height=920, min_size=(1000, 650),
        maximized=bool(win_state.get("maximized")),
        background_color="#f3f5f9", text_select=True,
    )
    api._window = window
    # Obnovit uloženou velikost/pozici po zobrazení, uložit stav těsně před zavřením
    window.events.shown += lambda: apply_window_state(APP_TITLE, win_state)
    window.events.closing += lambda: save_window_state(APP_TITLE)

    storage = os.path.join(os.environ.get("LOCALAPPDATA", PROJECT_DIR), "SVJ Spravce", "webview")
    try:
        # private_mode=False → nastavení vzhledu (tmavý režim) se pamatuje mezi spuštěními
        webview.start(gui="edgechromium", private_mode=False, storage_path=storage)
    except Exception:
        log.exception("Okno aplikace selhalo")
        _message_box("Okno aplikace se nepodařilo otevřít. Je nainstalovaný Microsoft Edge WebView2?\n"
                     "Podrobnosti: logs\\aplikace.log")
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        log.info("Aplikace ukončena")


if __name__ == "__main__":
    main()
