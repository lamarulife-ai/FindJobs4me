"""Shared pytest fixtures (single CTk root per test session to avoid Windows Python 3.14 Tcl re-init issues)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def ctk_app(tmp_path_factory):
    """Single isolated CustomTkinter app instance shared cleanly across UI tests."""
    data_dir = tmp_path_factory.mktemp("ctk_session_data")
    os.environ["FINDJOBS4ME_DATA_DIR"] = str(data_dir)
    from job_pilot.config import AppConfig
    from job_pilot.ui.app_window import FindJobs4meApp

    cfg = AppConfig(page_size=10)
    app = FindJobs4meApp(config=cfg)
    yield app
    app.destroy()
