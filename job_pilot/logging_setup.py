"""Rotating file logging setup for debugging portal failures and engine fallback events."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from job_pilot.config import AppConfig, load_config

_CONFIGURED = False


def setup_logging(config: AppConfig | None = None, log_file: Path | None = None) -> logging.Logger:
    """Configure a rotating file logger under data/logs/job_pilot.log (2 MB x 3 backups)."""
    global _CONFIGURED
    logger = logging.getLogger("job_pilot")
    if _CONFIGURED and log_file is None:
        return logger

    cfg = config or load_config()
    target = log_file or (cfg.logs_dir() / "job_pilot.log")
    target.parent.mkdir(parents=True, exist_ok=True)

    logger.setLevel(logging.INFO)
    if log_file is not None:
        for h in list(logger.handlers):
            logger.removeHandler(h)
            try:
                h.close()
            except Exception:
                pass

    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")
        file_handler = RotatingFileHandler(
            str(target),
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(fmt)
        logger.addHandler(file_handler)

    if log_file is None:
        _CONFIGURED = True
    return logger


def get_logger(name: str) -> logging.Logger:
    setup_logging()
    return logging.getLogger(name)
