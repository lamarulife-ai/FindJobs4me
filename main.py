"""Entry point for the FindJobs4me Windows desktop application."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

# Ensure package root is importable regardless of working directory
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _enable_windows_hidpi() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


def main() -> None:
    _enable_windows_hidpi()
    from job_pilot.ui.app_window import FindJobs4meApp

    app = FindJobs4meApp()
    app.mainloop()


if __name__ == "__main__":
    main()
