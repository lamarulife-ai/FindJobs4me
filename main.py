"""Entry point for the FindJobs4me standalone Windows desktop application."""

from __future__ import annotations

import ctypes
import sys
import threading
import traceback
from pathlib import Path

# Ensure package root is importable regardless of working directory
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

APP_USER_MODEL_ID = "FindJobs4me.Desktop.App"


def _enable_windows_desktop_integration() -> None:
    """Configure Windows HiDPI scaling and taskbar AppUserModelID before Tk initializes."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _show_fatal_dialog(title: str, message: str) -> None:
    """Display a native Windows error dialog (safe even in --windowed EXE builds with no console)."""
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(0, message, title, 0x00000010)  # MB_ICONERROR
            return
        except Exception:
            pass
    try:
        sys.stderr.write(f"{title}: {message}\n")
    except Exception:
        pass


def _install_crash_handlers() -> None:
    """Log uncaught main-thread and background-thread exceptions to data/logs/job_pilot.log."""
    from job_pilot.config import load_config
    from job_pilot.logging_setup import setup_logging

    def _log_and_report(exc_type, exc_value, exc_tb, *, show_dialog: bool) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        log_path = "data/logs/job_pilot.log"
        try:
            cfg = load_config()
            logger = setup_logging(cfg)
            logger.critical("Unhandled fatal exception:\n%s", tb_text)
            log_path = str(cfg.logs_dir() / "job_pilot.log")
        except Exception:
            pass
        if show_dialog:
            _show_fatal_dialog(
                "FindJobs4me — Startup / Runtime Error",
                f"FindJobs4me encountered an unexpected error:\n\n{exc_type.__name__}: {exc_value}\n\n"
                f"Diagnostic details were saved to:\n{log_path}",
            )

    def _sys_hook(exc_type, exc_value, exc_tb) -> None:
        _log_and_report(exc_type, exc_value, exc_tb, show_dialog=True)

    def _thread_hook(args: threading.ExceptHookArgs) -> None:
        _log_and_report(args.exc_type, args.exc_value, args.exc_traceback, show_dialog=False)

    sys.excepthook = _sys_hook
    threading.excepthook = _thread_hook


def run_self_check() -> int:
    """Headless standalone smoke check verifying config, SQLite DB, HTTP cache, and bundled assets."""
    from job_pilot import __version__
    from job_pilot.config import default_config_path, is_frozen, load_config, resolve_asset
    from job_pilot.database import JobPilotDatabase
    from job_pilot.http_cache import SQLiteHttpCache
    from job_pilot.logging_setup import setup_logging
    from job_pilot.needle_engine import Needle2Engine

    cfg = load_config()
    setup_logging(cfg)
    db = JobPilotDatabase(config=cfg)
    cache = SQLiteHttpCache(cfg.cache_db_path(), ttl_seconds=cfg.cache_ttl_seconds)
    engine = Needle2Engine(config=cfg)
    counts = db.get_counts()
    cache_stats = cache.stats()
    ico_ok = resolve_asset("assets/findjobs4me.ico").exists()
    guide_ok = resolve_asset("HOW_TO_USE.html").exists()

    print(
        f"FindJobs4me v{__version__} self-check OK | "
        f"frozen={is_frozen()} | config={default_config_path()} | "
        f"data={cfg.data_dir()} | jobs={counts['total']} | "
        f"cache_entries={cache_stats['entries']} | "
        f"icon={ico_ok} | guide={guide_ok} | engine_loaded={not engine.is_fallback}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--version" in args or "-V" in args:
        from job_pilot import __version__

        print(f"FindJobs4me {__version__}")
        return 0
    if "--check" in args:
        return run_self_check()

    _enable_windows_desktop_integration()
    _install_crash_handlers()
    from job_pilot.ui.app_window import FindJobs4meApp

    app = FindJobs4meApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
