"""Portable configuration management (config.toml + %APPDATA% / project-relative / frozen EXE paths)."""

from __future__ import annotations

import logging
import os
import shutil
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def is_frozen() -> bool:
    """Return True when running inside a PyInstaller standalone executable."""
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """Read-only root containing bundled assets (icon, HOW_TO_USE.html, sample_data, default config)."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return PROJECT_ROOT


def app_dir() -> Path:
    """Directory holding the executable (when frozen) or the repository root (when running from source)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return PROJECT_ROOT


def resolve_asset(rel_path: str) -> Path:
    """Locate a bundled asset across resource_root() and app_dir()."""
    for base in (resource_root(), app_dir(), PROJECT_ROOT):
        cand = base / rel_path
        if cand.exists():
            return cand
    return resource_root() / rel_path


def _is_writable_dir(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_probe"
        probe.write_text("", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _appdata_base() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else (Path.home() / ".config")
    path = base / "FindJobs4me"
    legacy = base / "Needle2JobPilot"
    if not path.exists() and legacy.exists():
        return legacy
    return path


def _frozen_prefers_portable() -> bool:
    """Use portable folder next to the EXE when portable.flag or an existing data/ folder is present & writable."""
    exe_home = app_dir()
    if (exe_home / "portable.flag").exists() or (exe_home / "data").exists():
        return _is_writable_dir(exe_home / "data")
    return False


def _toml_str(value: str) -> str:
    """Return a TOML basic string with backslashes, quotes and control characters escaped."""
    escaped = (
        str(value)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


@dataclass
class ScoringWeights:
    """Configurable maximum point weights for the 4-pillar match score (sum = 100)."""

    role_max: int = 30
    skills_max: int = 40
    exp_max: int = 15
    region_max: int = 15
    remote_proximity_points: int = 12
    non_it_cap: int = 38


@dataclass
class AppConfig:
    """Application settings loaded from config.toml with safe defaults."""

    home_state: str = "All India (Equal)"
    theme: str = "dark"  # "dark" | "light"
    use_appdata: bool = False
    # 4-hour TTL — jobs don't change minute-to-minute; prevents hammering portals
    cache_ttl_seconds: int = 14400
    http_retries: int = 2
    chunk_max_chars: int = 540
    chunk_overlap_chars: int = 90
    page_size: int = 20
    followup_default_days: int = 7
    copy_apply_kit: bool = False
    window_geometry: str = ""
    greenhouse_boards: list[str] = field(
        default_factory=lambda: [
            # India-first companies
            "groww", "razorpay", "freshworks", "browserstack", "zepto",
            "meesho", "moengage", "innovaccer", "postman",
            # Global / open-to-India
            "hackerrank", "turing", "gitlab", "canonical",
        ]
    )
    lever_companies: list[str] = field(default_factory=list)
    # Ashby public board slugs (no key needed)
    ashby_companies: list[str] = field(
        default_factory=lambda: [
            "setu", "khatabook", "zepto-2", "slice", "cred", "darwinbox",
            "sprinklr", "postman", "moengage", "browserstack",
            "retool", "linear", "vercel", "dbt-labs", "supabase",
        ]
    )
    # Workable public board slugs (no key needed)
    workable_companies: list[str] = field(
        default_factory=lambda: [
            "swiggy", "dunzo", "razorpay", "chargebee", "freshworks",
            "clari", "hasura", "leadsquared", "niyo", "smallcase",
        ]
    )
    # Adzuna free API credentials — register free at https://developer.adzuna.com
    adzuna_app_id: str = ""
    adzuna_app_key: str = ""
    # Jooble free API key — register free at https://jooble.org/api/about
    jooble_api_key: str = ""
    # SmartRecruiters public board slugs (no key needed)
    smartrecruiters_companies: list[str] = field(
        default_factory=lambda: [
            # India-hiring companies
            "mphasis", "wipro", "hcltech", "hexaware", "ltimindtree",
            "persistent", "coforge", "infoedge", "makemytrip", "swiggy",
            # Global remote-first
            "contentful", "typeform", "algolia", "squarespace", "1password",
        ]
    )
    weights: ScoringWeights = field(default_factory=ScoringWeights)

    def data_dir(self) -> Path:
        env_override = (
            os.environ.get("FINDJOBS4ME_DATA_DIR", "").strip()
            or os.environ.get("NEEDLE_JOB_PILOT_DATA_DIR", "").strip()
        )
        if env_override:
            path = Path(env_override)
        elif self.use_appdata:
            path = _appdata_base()
        elif is_frozen():
            path = (app_dir() / "data") if _frozen_prefers_portable() else _appdata_base()
        else:
            path = PROJECT_ROOT / "data"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def db_path(self) -> Path:
        return self.data_dir() / "job_pilot.db"

    def cache_db_path(self) -> Path:
        return self.data_dir() / "http_cache.db"

    def tailored_dir(self) -> Path:
        path = self.data_dir() / "tailored_resumes"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def logs_dir(self) -> Path:
        path = self.data_dir() / "logs"
        path.mkdir(parents=True, exist_ok=True)
        return path


def default_config_path() -> Path:
    env_cfg = os.environ.get("FINDJOBS4ME_CONFIG", "").strip() or os.environ.get(
        "NEEDLE_JOB_PILOT_CONFIG", ""
    ).strip()
    if env_cfg:
        return Path(env_cfg)
    if is_frozen():
        exe_cfg = app_dir() / "config.toml"
        if exe_cfg.exists() and _is_writable_dir(app_dir()):
            return exe_cfg
        app_cfg = _appdata_base() / "config.toml"
        if not app_cfg.exists():
            bundled = resource_root() / "config.toml"
            if bundled.exists():
                try:
                    app_cfg.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(bundled, app_cfg)
                except OSError:
                    pass
        return app_cfg
    local_cfg = PROJECT_ROOT / "config.toml"
    if local_cfg.exists():
        return local_cfg
    appdata = os.environ.get("APPDATA")
    if appdata:
        for app_cfg in (
            Path(appdata) / "FindJobs4me" / "config.toml",
            Path(appdata) / "Needle2JobPilot" / "config.toml",
        ):
            if app_cfg.exists():
                return app_cfg
    return local_cfg


def load_config(path: Path | None = None) -> AppConfig:
    """Load AppConfig from TOML, falling back cleanly to defaults."""
    cfg_path = path or default_config_path()
    cfg = AppConfig()
    if not cfg_path.exists():
        return cfg

    try:
        raw = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    except Exception as exc:
        logging.getLogger(__name__).warning(
            "Could not parse config file %s; using defaults (%s)", cfg_path, exc
        )
        return cfg

    general = raw.get("general") or {}
    storage = raw.get("storage") or {}
    network = raw.get("network") or {}
    extraction = raw.get("extraction") or {}
    scoring = raw.get("scoring") or {}
    portals = raw.get("portals") or {}

    cfg.home_state = str(general.get("home_state") or cfg.home_state)
    raw_theme = str(general.get("theme") or cfg.theme).strip().lower()
    cfg.theme = "light" if raw_theme in ("light", "white") else "dark"
    cfg.page_size = max(5, int(general.get("page_size") or cfg.page_size))
    cfg.followup_default_days = max(1, int(general.get("followup_default_days") or cfg.followup_default_days))
    cfg.copy_apply_kit = bool(general.get("copy_apply_kit", cfg.copy_apply_kit))
    cfg.window_geometry = str(general.get("window_geometry") or "").strip()

    if isinstance(portals.get("greenhouse_boards"), list):
        cfg.greenhouse_boards = [str(b).strip() for b in portals["greenhouse_boards"] if str(b).strip()]
    if isinstance(portals.get("lever_companies"), list):
        cfg.lever_companies = [str(c).strip() for c in portals["lever_companies"] if str(c).strip()]
    if isinstance(portals.get("ashby_companies"), list):
        cfg.ashby_companies = [str(c).strip() for c in portals["ashby_companies"] if str(c).strip()]
    if isinstance(portals.get("workable_companies"), list):
        cfg.workable_companies = [str(c).strip() for c in portals["workable_companies"] if str(c).strip()]
    cfg.adzuna_app_id = str(portals.get("adzuna_app_id") or cfg.adzuna_app_id).strip()
    cfg.adzuna_app_key = str(portals.get("adzuna_app_key") or cfg.adzuna_app_key).strip()
    cfg.jooble_api_key = str(portals.get("jooble_api_key") or cfg.jooble_api_key).strip()
    if isinstance(portals.get("smartrecruiters_companies"), list):
        cfg.smartrecruiters_companies = [str(c).strip() for c in portals["smartrecruiters_companies"] if str(c).strip()]

    cfg.use_appdata = bool(storage.get("use_appdata", cfg.use_appdata))

    cfg.cache_ttl_seconds = max(0, int(network.get("cache_ttl_seconds", cfg.cache_ttl_seconds)))
    cfg.http_retries = max(0, int(network.get("http_retries", cfg.http_retries)))

    cfg.chunk_max_chars = max(240, int(extraction.get("chunk_max_chars", cfg.chunk_max_chars)))
    cfg.chunk_overlap_chars = max(0, min(180, int(extraction.get("chunk_overlap_chars", cfg.chunk_overlap_chars))))

    cfg.weights = ScoringWeights(
        role_max=int(scoring.get("role_max", cfg.weights.role_max)),
        skills_max=int(scoring.get("skills_max", cfg.weights.skills_max)),
        exp_max=int(scoring.get("exp_max", cfg.weights.exp_max)),
        region_max=int(scoring.get("region_max", cfg.weights.region_max)),
        remote_proximity_points=int(scoring.get("remote_proximity_points", cfg.weights.remote_proximity_points)),
        non_it_cap=int(scoring.get("non_it_cap", cfg.weights.non_it_cap)),
    )
    return cfg


def save_config(cfg: AppConfig, path: Path | None = None) -> Path:
    """Persist AppConfig to TOML using clean deterministic formatting."""
    cfg_path = path or default_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)

    def _list(items: list[str]) -> str:
        return ", ".join(_toml_str(b) for b in items)

    geom_line = f"window_geometry = {_toml_str(cfg.window_geometry)}\n" if cfg.window_geometry else ""

    content = (
        "[general]\n"
        f"home_state = {_toml_str(cfg.home_state)}\n"
        f"theme = {_toml_str(cfg.theme)}\n"
        f"page_size = {cfg.page_size}\n"
        f"followup_default_days = {cfg.followup_default_days}\n"
        f"copy_apply_kit = {'true' if cfg.copy_apply_kit else 'false'}\n"
        f"{geom_line}\n"
        "[storage]\n"
        f"use_appdata = {'true' if cfg.use_appdata else 'false'}\n\n"
        "[network]\n"
        f"cache_ttl_seconds = {cfg.cache_ttl_seconds}\n"
        f"http_retries = {cfg.http_retries}\n\n"
        "[extraction]\n"
        f"chunk_max_chars = {cfg.chunk_max_chars}\n"
        f"chunk_overlap_chars = {cfg.chunk_overlap_chars}\n\n"
        "[scoring]\n"
        f"role_max = {cfg.weights.role_max}\n"
        f"skills_max = {cfg.weights.skills_max}\n"
        f"exp_max = {cfg.weights.exp_max}\n"
        f"region_max = {cfg.weights.region_max}\n"
        f"remote_proximity_points = {cfg.weights.remote_proximity_points}\n"
        f"non_it_cap = {cfg.weights.non_it_cap}\n\n"
        "[portals]\n"
        f"greenhouse_boards = [{_list(cfg.greenhouse_boards)}]\n"
        f"lever_companies = [{_list(cfg.lever_companies)}]\n"
        f"ashby_companies = [{_list(cfg.ashby_companies)}]\n"
        f"workable_companies = [{_list(cfg.workable_companies)}]\n"
        f"smartrecruiters_companies = [{_list(cfg.smartrecruiters_companies)}]\n"
        f"adzuna_app_id = {_toml_str(cfg.adzuna_app_id)}\n"
        f"adzuna_app_key = {_toml_str(cfg.adzuna_app_key)}\n"
        f"jooble_api_key = {_toml_str(cfg.jooble_api_key)}\n"
    )
    cfg_path.write_text(content, encoding="utf-8")
    return cfg_path
