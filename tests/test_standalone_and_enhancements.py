"""Regression tests for standalone packaging, cache compression, adapter health fixes, and workstation UI modals."""

from __future__ import annotations

import json
import sqlite3
import sys
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import main as app_main
from job_pilot import __version__
from job_pilot.config import AppConfig, default_config_path, load_config, resolve_asset, save_config
from job_pilot.database import JobPilotDatabase
from job_pilot.http_cache import CachedHttpClient, SQLiteHttpCache
from job_pilot.job_search import build_extractive_tldr
from job_pilot.models import CandidateProfile, JobOpportunity
from job_pilot.portals import (
    AdzunaAdapter,
    HimalayasAdapter,
    LinkedInIndiaAdapter,
    PortalAdapter,
    RemotiveAdapter,
    WebJobSearchService,
)
from job_pilot.ui.paste_job import PasteJobModal, analyze


def _client(transport: httpx.BaseTransport, **kwargs) -> CachedHttpClient:
    return CachedHttpClient(
        retries=kwargs.pop("retries", 0),
        rate_limit_seconds=0.0,
        backoff_base=0.0,
        transport=transport,
        **kwargs,
    )


# ---------------------------------------------------------------------------
# 1. Standalone / Frozen Runtime, Icon, Geometry, CLI
# ---------------------------------------------------------------------------


def test_frozen_exe_paths_portable_vs_appdata_and_config_seeding(tmp_path: Path, monkeypatch) -> None:
    bundle_dir = tmp_path / "_internal"
    bundle_dir.mkdir()
    (bundle_dir / "config.toml").write_text('[general]\nhome_state = "Karnataka"\n', encoding="utf-8")

    exe_dir = tmp_path / "install_dir"
    exe_dir.mkdir()
    fake_exe = exe_dir / "FindJobs4me.exe"
    fake_exe.write_bytes(b"")

    appdata = tmp_path / "AppData"
    appdata.mkdir()

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle_dir), raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.delenv("FINDJOBS4ME_DATA_DIR", raising=False)
    monkeypatch.delenv("NEEDLE_JOB_PILOT_DATA_DIR", raising=False)
    monkeypatch.delenv("FINDJOBS4ME_CONFIG", raising=False)
    monkeypatch.delenv("NEEDLE_JOB_PILOT_CONFIG", raising=False)

    # Installed frozen mode: seeds %APPDATA%\FindJobs4me\config.toml and uses %APPDATA%\FindJobs4me for data
    cfg_path = default_config_path()
    assert cfg_path == appdata / "FindJobs4me" / "config.toml"
    assert cfg_path.exists()
    cfg = load_config(cfg_path)
    assert cfg.home_state == "Karnataka"
    assert cfg.data_dir() == appdata / "FindJobs4me"

    # Portable frozen mode: adding portable.flag next to EXE switches data_dir to exe_dir/data
    (exe_dir / "portable.flag").write_text("", encoding="utf-8")
    assert cfg.data_dir() == exe_dir / "data"


def test_window_geometry_roundtrip_and_assets_and_cli_check(tmp_path: Path, monkeypatch, capsys) -> None:
    cfg_file = tmp_path / "config.toml"
    cfg = AppConfig(window_geometry="1360x820+40+30")
    save_config(cfg, cfg_file)
    reloaded = load_config(cfg_file)
    assert reloaded.window_geometry == "1360x820+40+30"

    ico = resolve_asset("assets/findjobs4me.ico")
    assert ico.exists() and ico.stat().st_size > 1000

    assert app_main.main(["--version"]) == 0
    out = capsys.readouterr().out
    assert __version__ in out

    monkeypatch.setenv("FINDJOBS4ME_DATA_DIR", str(tmp_path / "check_data"))
    assert app_main.main(["--check"]) == 0
    check_out = capsys.readouterr().out
    assert "self-check OK" in check_out and "icon=True" in check_out


# ---------------------------------------------------------------------------
# 2. Compressed HTTP Cache, Legacy Compatibility, Stats, Cancellation & Redaction
# ---------------------------------------------------------------------------


def test_http_cache_compresses_bodies_reads_legacy_text_and_caps_entries(tmp_path: Path) -> None:
    db_path = tmp_path / "cache.db"
    cache = SQLiteHttpCache(db_path, ttl_seconds=3600, max_entries=25)

    # Large repetitive payload should compress dramatically on disk
    big_json = json.dumps({"jobs": [{"title": "Python Developer", "desc": "FastAPI AWS Docker " * 20}] * 200})
    cache.set("https://example.test/big", 200, big_json)
    got = cache.get("https://example.test/big")
    assert got is not None and got.from_cache is True and got.text == big_json

    st = cache.stats()
    assert st["entries"] == 1
    assert st["size_bytes"] < len(big_json) // 3  # >3x smaller even including SQLite page overhead

    # Legacy uncompressed TEXT row written directly must still decode cleanly
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO http_cache (url, status_code, body, fetched_at) VALUES (?, ?, ?, ?)",
            ("https://example.test/legacy", 200, "plain-legacy-body", time.time()),
        )
    legacy = cache.get("https://example.test/legacy")
    assert legacy is not None and legacy.text == "plain-legacy-body"

    # Entry cap evicts oldest rows
    for i in range(30):
        cache.set(f"https://example.test/item/{i}", 200, f"body-{i}", now=time.time() + i)
    assert cache.stats()["entries"] <= 25

    cache.clear()
    assert cache.stats()["entries"] == 0


def test_http_client_get_redacts_secrets_and_honors_cancel_event(tmp_path: Path) -> None:
    calls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        raise httpx.ConnectError(f"failed hitting {req.url}")

    cache = SQLiteHttpCache(tmp_path / "c.db", ttl_seconds=60)
    client = _client(httpx.MockTransport(handler), cache=cache)
    res = client.get(
        "https://api.test/jobs?app_id=MYID&app_key=MYSECRET",
        cache_key="adzuna://clean",
        redact=("MYID", "MYSECRET"),
    )
    assert res.status_code == 0
    assert "MYID" not in res.error and "MYSECRET" not in res.error
    assert "***" in res.error

    # Cancellation stops immediately without touching transport
    ev = threading.Event()
    ev.set()
    client.set_cancel_event(ev)
    before = calls["n"]
    cancelled = client.get("https://api.test/never-called")
    assert cancelled.error == "Cancelled"
    assert calls["n"] == before
    assert client.sleep(5.0) is False


# ---------------------------------------------------------------------------
# 3. Database Note/Follow-Up Clearing & Saved Search Deduplication
# ---------------------------------------------------------------------------


def test_database_clear_notes_and_followup_and_saved_search_dedup(tmp_path: Path) -> None:
    db = JobPilotDatabase(db_path=tmp_path / "tracker.db")
    job = JobOpportunity(
        job_id="j_clear",
        title="Python Engineer",
        company="ClearCo",
        location="Bengaluru, India",
        work_mode="Remote",
        source="Remotive",
        ats_type="Remotive API",
        apply_url="https://example.test/j",
    )
    db.upsert_jobs([job])
    db.update_job_status("j_clear", "applied", notes="Initial note", follow_up_date="2026-12-31")

    # Updating status without clear flags preserves existing note and follow-up
    db.update_job_status("j_clear", "interviewing")
    cur = db.get_job("j_clear")
    assert cur is not None and cur.notes == "Initial note" and cur.follow_up_date == "2026-12-31"

    # Explicit clear flags wipe notes and follow-up date
    db.update_job_status("j_clear", "interviewing", notes="", follow_up_date="", clear_notes=True, clear_follow_up=True)
    cleared = db.get_job("j_clear")
    assert cleared is not None and cleared.notes == "" and cleared.follow_up_date == ""

    # Saved searches with same name overwrite instead of duplicating
    db.save_search("Bengaluru Python", "Python Dev", "Karnataka")
    db.save_search("bengaluru python", "Senior Python Dev", "All India")
    presets = db.list_saved_searches()
    assert len(presets) == 1
    assert presets[0].role_query == "Senior Python Dev"
    assert db.delete_job("j_clear") is True
    assert db.get_job("j_clear") is None


# ---------------------------------------------------------------------------
# 4. Portal Adapter Health Reporting, Adzuna Redaction, Boilerplate TLDR & Live Config Reload
# ---------------------------------------------------------------------------


def test_remotive_himalayas_adzuna_report_unhealthy_on_failure_and_adzuna_hides_keys(tmp_path: Path) -> None:
    err_client = _client(httpx.MockTransport(lambda _r: httpx.Response(503, text="down")))

    rem = RemotiveAdapter()
    assert rem.search(["Python"], ["India"], [], "All India", None, err_client, lambda _m: None) == []
    assert rem.is_healthy()[0] is False

    him = HimalayasAdapter()
    assert him.search(["Python"], ["India"], [], "All India", None, err_client, lambda _m: None) == []
    assert him.is_healthy()[0] is False

    adz = AdzunaAdapter(app_id="secret-id-42", app_key="secret-key-99")
    assert adz.search(["Python"], ["India"], ["Pune"], "Maharashtra", None, err_client, lambda _m: None) == []
    assert adz.is_healthy()[0] is False

    # Verify Adzuna caches under clean key (credentials never written into http_cache.db)
    cache_db = tmp_path / "adz_cache.db"
    cache = SQLiteHttpCache(cache_db, ttl_seconds=300)
    ok_payload = json.dumps({"results": []})
    ok_client = _client(httpx.MockTransport(lambda _r: httpx.Response(200, text=ok_payload)), cache=cache)
    adz.search(["Python"], ["India"], ["Pune"], "Maharashtra", None, ok_client, lambda _m: None)
    with sqlite3.connect(str(cache_db)) as conn:
        keys = [r[0] for r in conn.execute("SELECT url FROM http_cache").fetchall()]
    assert keys and all("secret-id-42" not in k and "secret-key-99" not in k for k in keys)


def test_linkedin_429_does_not_hammer_generic_html_and_service_updates_config(tmp_path: Path) -> None:
    seen_urls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen_urls.append(str(req.url))
        return httpx.Response(429, text="Too Many Requests")

    svc = WebJobSearchService(
        config=AppConfig(),
        cache=SQLiteHttpCache(tmp_path / "li.db", ttl_seconds=60),
        adapters=[LinkedInIndiaAdapter()],
        transport=httpx.MockTransport(handler),
    )
    li_job = JobOpportunity(
        job_id="li_india_12345",
        title="QA Engineer",
        company="Acme",
        location="Bengaluru, India",
        work_mode="On-site",
        source="LinkedIn",
        ats_type="LinkedIn",
        apply_url="https://in.linkedin.com/jobs/view/12345",
        full_description="Short. Click 'View Full JD' for details.",
    )
    svc.fetch_full_jd_if_needed(li_job)
    # Only the guest API endpoint should be called — NOT in.linkedin.com/jobs/view/...
    assert all("jobs-guest/jobs/api/jobPosting" in u for u in seen_urls)

    # update_config dynamically adds Adzuna/Jooble/Lever without restart
    default_svc = WebJobSearchService(
        config=AppConfig(),
        cache=SQLiteHttpCache(tmp_path / "upd.db", ttl_seconds=60),
        transport=httpx.MockTransport(lambda _r: httpx.Response(404)),
    )
    assert "Adzuna" not in {a.name for a in default_svc.adapters}
    new_cfg = AppConfig(adzuna_app_id="id1", adzuna_app_key="key1", jooble_api_key="jkey", lever_companies=["acme"])
    default_svc.update_config(new_cfg)
    names = {a.name for a in default_svc.adapters}
    assert {"Adzuna", "Jooble", "Lever"} <= names


def test_extractive_tldr_skips_ats_language_and_cookie_boilerplate() -> None:
    noisy_jd = (
        "Before you apply to a job, select your language preference from the options available at the top right.\n"
        "We are an equal opportunity employer committed to workplace diversity and inclusion.\n"
        "Build resilient Python and FastAPI backend services serving millions of daily Indian users.\n"
        "Own PostgreSQL schema optimization, CI/CD pipelines, and cloud observability on AWS.\n"
    )
    tldr = build_extractive_tldr(noisy_jd)
    assert "language preference" not in tldr.lower()
    assert "equal opportunity" not in tldr.lower()
    assert "Python and FastAPI" in tldr


# ---------------------------------------------------------------------------
# 5. UI Modals, Stage Filtering, Sorting, Offline Safety & Layout Checks
# ---------------------------------------------------------------------------


def test_paste_job_whitespace_safety_and_save_to_queue(ctk_app, tmp_path: Path) -> None:
    report, job = analyze("   \n  ", CandidateProfile(skills=["Python"]))
    assert job is None and "Paste a job posting" in report

    app = ctk_app
    app.db = JobPilotDatabase(tmp_path / "paste_ui.db")
    app.profile = CandidateProfile(primary_role="Python Developer", skills=["Python", "FastAPI"])
    app._populate_sidebar_from_profile()

    modal = PasteJobModal(app)
    modal.input.insert("1.0", "Senior Python Developer\nBuild FastAPI microservices in Bengaluru.")
    modal.run_check()
    assert modal.job is not None
    modal._save_to_queue()
    saved = app.db.list_jobs("queued")
    assert len(saved) == 1 and saved[0].title == "Senior Python Developer"
    modal.destroy()


def test_settings_portal_health_help_modals_stage_filter_sort_and_offline_safety(ctk_app, tmp_path: Path) -> None:
    from job_pilot.ui.settings_modal import HelpAboutModal, PortalHealthModal, SettingsModal

    app = ctk_app
    app.db = JobPilotDatabase(tmp_path / "workstation.db")
    app._page_size = 10
    app._visible_limit = 10

    # Verify filter_entry is cleanly laid out (non-zero width — regression check for main.png clipping bug!)
    app.update_idletasks()
    assert app.filter_entry.winfo_reqwidth() > 0

    # Seed tracked jobs across stages and queued jobs for sorting & safety warning check
    jobs = [
        JobOpportunity(
            job_id="q_old",
            title="Senior Python Backend Engineer — Distributed Systems & Cloud Infrastructure Platform",
            company="Zeta Systems",
            location="Bengaluru, Karnataka, India",
            work_mode="Hybrid",
            source="Greenhouse",
            ats_type="Greenhouse API",
            apply_url="https://example.test/1",
            published_at="2026-12-01",
            match_score=90,
            full_description="Direct joining, no interview. Pay Rs 1000 registration fee to apply.",
        ),
        JobOpportunity(
            job_id="q_new",
            title="Python Developer",
            company="Alpha Tech",
            location="Pune, Maharashtra, India",
            work_mode="Remote",
            source="Remotive",
            ats_type="Remotive API",
            apply_url="https://example.test/2",
            published_at="2026-12-20",
            match_score=75,
            full_description="Clean Python FastAPI remote role with competitive salary.",
        ),
        JobOpportunity(
            job_id="t_int",
            title="Backend Engineer",
            company="BetaCo",
            location="Hyderabad, Telangana, India",
            work_mode="On-site",
            source="Ashby",
            ats_type="Ashby API",
            apply_url="https://example.test/3",
            status="interviewing",
            match_score=85,
            full_description="Python engineering role.",
        ),
        JobOpportunity(
            job_id="t_off",
            title="Staff Engineer",
            company="GammaCo",
            location="Mumbai, Maharashtra, India",
            work_mode="Remote",
            source="Workable",
            ats_type="Workable API",
            apply_url="https://example.test/4",
            status="offer",
            match_score=92,
            full_description="Staff Python role.",
        ),
    ]
    app.db.upsert_jobs(jobs)
    app.db.update_job_status("t_int", "interviewing")
    app.db.update_job_status("t_off", "offer")

    # Sort check: Company A-Z puts Alpha Tech before Zeta Systems
    app._switch_tab("Job Queue")
    app.filter_entry.delete(0, "end")
    app.sort_menu.set("Company A-Z")
    app._refresh_main_view()
    app.update_idletasks()
    cards = app.feed_scroll.winfo_children()
    assert len(cards) == 2
    assert cards[0].job.company == "Alpha Tech"
    assert "2 jobs" in app.results_count_lbl.cget("text")

    # Contextual stage filter in Applied History
    app._switch_tab("Applied History")
    app.stage_filter_menu.set("Offer")
    app._refresh_main_view()
    app.update_idletasks()
    tracked_cards = app.feed_scroll.winfo_children()
    assert len(tracked_cards) == 1 and tracked_cards[0].job.job_id == "t_off"
    app.stage_filter_menu.set("All Stages")
    app.sort_menu.set("Best Match")

    # Smoke-test SettingsModal save + hot-reload of adapters
    saved_cfgs: list[AppConfig] = []
    sm = SettingsModal(
        app,
        config=app.config,
        cache_stats_fn=app.search_service.cache.stats,
        on_clear_cache=app._clear_http_cache,
        on_save=lambda c: saved_cfgs.append(c),
    )
    app.update_idletasks()
    sm.adzuna_id_ent.delete(0, "end")
    sm.adzuna_id_ent.insert(0, "demo_id")
    sm.adzuna_key_ent.delete(0, "end")
    sm.adzuna_key_ent.insert(0, "demo_key")
    sm.save_settings()
    assert len(saved_cfgs) == 1 and saved_cfgs[0].adzuna_app_id == "demo_id"

    # Smoke-test PortalHealthModal and HelpAboutModal
    ph = PortalHealthModal(app, app.search_service, app._clear_http_cache, lambda: None)
    app.update_idletasks()
    ph.destroy()

    hm = HelpAboutModal(app, app.config, app.needle.engine_status)
    app.update_idletasks()
    hm.destroy()

    # Offline safety: if all portals fail returning 0 jobs, existing queued jobs stay intact!
    class OfflineAdapter(PortalAdapter):
        name = "OfflinePortal"

        def search(self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False):
            self._mark_unhealthy("ConnectError")
            return []

    offline_svc = WebJobSearchService(
        config=app.config,
        cache=SQLiteHttpCache(tmp_path / "off.db", ttl_seconds=60),
        adapters=[OfflineAdapter()],
        transport=httpx.MockTransport(lambda _r: httpx.Response(503)),
    )
    orig_svc = app.search_service
    app.search_service = offline_svc
    try:
        app._cancel_search_event.clear()
        app._search_only_worker(app.profile, bypass_cache=True)
        # Drain queue without running mainloop
        while not app._ui_queue.empty():
            app._ui_queue.get_nowait()
        assert len(app.db.list_jobs("queued")) == 2  # NOT wiped!
    finally:
        app.search_service = orig_svc
