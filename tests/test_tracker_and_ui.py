"""Tests for portable config, rotating logs, rich application tracker, privacy wipe, and CustomTkinter UI."""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from job_pilot.config import AppConfig, load_config, save_config
from job_pilot.database import JobPilotDatabase
from job_pilot.logging_setup import setup_logging
from job_pilot.models import CandidateProfile, JobOpportunity


def test_portable_config_and_rotating_file_logs(tmp_path: Path, monkeypatch) -> None:
    cfg_file = tmp_path / "config.toml"
    cfg = AppConfig(home_state="Karnataka", cache_ttl_seconds=900, page_size=15)
    save_config(cfg, cfg_file)
    reloaded = load_config(cfg_file)
    assert reloaded.home_state == "Karnataka"
    assert reloaded.cache_ttl_seconds == 900
    assert reloaded.page_size == 15

    monkeypatch.setenv("FINDJOBS4ME_DATA_DIR", str(tmp_path / "portable_data"))
    assert reloaded.data_dir() == tmp_path / "portable_data"

    monkeypatch.delenv("FINDJOBS4ME_DATA_DIR")
    monkeypatch.setenv("NEEDLE_JOB_PILOT_DATA_DIR", str(tmp_path / "legacy_data"))
    assert reloaded.data_dir() == tmp_path / "legacy_data"

    log_file = tmp_path / "logs" / "test_pilot.log"
    logger = setup_logging(reloaded, log_file=log_file)
    logger.info("Test log entry for Batch 3 verification")
    assert log_file.exists()
    assert "Batch 3 verification" in log_file.read_text(encoding="utf-8")


def test_rich_application_tracker_saved_searches_and_privacy_wipe(tmp_path: Path) -> None:
    db = JobPilotDatabase(db_path=tmp_path / "tracker.db")
    db.save_profile(CandidateProfile(full_name="Test User", home_state="Bihar", skills=["Python"]))

    j1 = JobOpportunity(
        job_id="app1",
        title="Python Engineer",
        company="AlphaTech",
        location="Patna, Bihar",
        work_mode="On-site",
        source="LinkedIn + Internshala",
        ats_type="LinkedIn",
        apply_url="https://example.test/a",
        source_links={"LinkedIn": "https://li.test/1", "Internshala": "https://is.test/1"},
        score_breakdown={"role": 28, "skills": 34, "exp": 15, "region": 15, "history": 0},
        match_score=92,
        matched_skills=["Python", "FastAPI"],
    )
    ins, _ = db.upsert_jobs([j1])
    assert ins == 1
    assert db.list_jobs("queued")[0].is_new is True

    # Mark existing seen, then add new job -> only new job carries is_new=True
    db.mark_existing_jobs_seen()
    j2 = JobOpportunity(
        job_id="app2",
        title="Backend Developer",
        company="BetaSoft",
        location="Ranchi, Jharkhand",
        work_mode="Hybrid",
        source="Internshala",
        ats_type="Internshala",
        apply_url="https://example.test/b",
        match_score=78,
    )
    db.upsert_jobs([j1, j2])
    by_id = {j.job_id: j for j in db.list_jobs("queued")}
    assert by_id["app1"].is_new is False
    assert by_id["app2"].is_new is True

    # Apply with automatic +7d follow-up, then advance to interviewing with overdue follow-up
    db.update_job_status("app1", "applied", notes="Sent CV", auto_followup_days=7)
    tracked = db.list_jobs("tracked")
    assert len(tracked) == 1
    assert tracked[0].follow_up_date == (date.today() + timedelta(days=7)).isoformat()

    yesterday = (date.today() - timedelta(days=1)).isoformat()
    db.update_job_status("app1", "interviewing", notes="Round 1 scheduled", follow_up_date=yesterday)
    assert len(db.get_due_followups()) == 1
    assert db.get_counts()["interviewing"] == 1
    assert db.get_counts()["tracked"] == 1

    # Link tailored resume file
    tailored_dir = tmp_path / "tailored"
    tailored_dir.mkdir()
    tailored_pdf = tailored_dir / "Tailored_AlphaTech.pdf"
    tailored_pdf.write_bytes(b"%PDF-1.4 dummy")
    db.link_tailored_resume("app1", tailored_pdf)
    assert db.list_jobs("tracked")[0].tailored_resume_path == str(tailored_pdf)

    # Saved searches
    s = db.save_search("Patna Python", "Python Engineer", "Bihar")
    assert len(db.list_saved_searches()) == 1
    db.delete_saved_search(s.search_id)
    assert len(db.list_saved_searches()) == 0

    # History skill preferences
    prefs = db.get_history_skill_preferences()
    assert "Python" in prefs["applied_skills"]

    # CSV export
    csv_out = tmp_path / "out.csv"
    assert db.export_history_csv(csv_out) == 1
    csv_text = csv_out.read_text(encoding="utf-8")
    assert "INTERVIEWING" in csv_text and "Tailored_AlphaTech.pdf" in csv_text

    # Privacy wipe deletes DB data + tailored resumes
    wipe = db.delete_all_user_data(tailored_dir=tailored_dir)
    assert wipe["tailored_files_deleted"] == 1
    assert db.load_profile() is None
    assert db.list_jobs("all") == []
    assert not tailored_pdf.exists()


def test_ui_smoke_with_breakdown_modals_and_tracker(ctk_app, tmp_path: Path) -> None:
    from job_pilot.ui.components import FullJDModal, ReviewProfileModal, TailorResumeModal

    app = ctk_app
    app.db = JobPilotDatabase(tmp_path / "ui_smoke.db")
    app._page_size = 2
    app._visible_limit = 2
    app.tab_selector.set("Job Queue")
    app._active_tab = "Job Queue"
    app.location_filter_menu.set("All India")
    app.date_filter_menu.set("Any time")
    app.job_type_menu.set("IT first, then Non-IT")
    app.min_score_menu.set("All Matches")
    app.filter_entry.delete(0, "end")

    jobs = [
        JobOpportunity(
            job_id=f"ui_{i}",
            title=f"Python Engineer {i}",
            company=f"Company {i}",
            location="Patna, Bihar, India",
            work_mode="On-site",
            source="LinkedIn + Internshala",
            ats_type="LinkedIn",
            apply_url=f"https://example.test/{i}",
            source_links={"LinkedIn": f"https://li.test/{i}", "Internshala": f"https://is.test/{i}"},
            score_breakdown={"role": 26, "skills": 32, "exp": 15, "region": 15, "history": 0},
            match_score=88 - i,
            matched_skills=["Python", "FastAPI"],
            missing_skills=["Kubernetes"],
            must_have_skills=["Python", "FastAPI", "Kubernetes"],
            full_description="Full JD content " * 30,
        )
        for i in range(3)
    ]
    app.db.upsert_jobs(jobs)
    app._refresh_main_view()
    app.update_idletasks()
    # Page size is 2 -> 2 JobCards + 1 "Load More" button = 3 children
    assert len(app.feed_scroll.winfo_children()) == 3

    # Smoke test ReviewProfileModal, FullJDModal, and TailorResumeModal
    rm = ReviewProfileModal(app, app.profile, "Needle 2 Active", False, lambda *_: None)
    app.update_idletasks()
    rm.destroy()

    fm = FullJDModal(app, jobs[0], lambda *_: None, lambda *_: None, config=app.config)
    app.update_idletasks()
    fm.destroy()

    tm = TailorResumeModal(app, jobs[0], app.profile, app.tailor_service)
    app.update_idletasks()
    tm.destroy()

    # Switch to Applied History & Trace tabs
    app.db.update_job_status("ui_0", "interviewing", notes="Phone screen")
    for tab in ("Applied History", "Skipped", "Needle 2 Trace", "Job Queue"):
        app._switch_tab(tab)
        app.update_idletasks()

    # Verify "Remote job around the world" checkbox exists and filters worldwide remote roles
    assert app.worldwide_remote_chk.cget("text") == "Remote job around the world"
    global_remote = JobOpportunity(
        job_id="ww_1",
        title="Worldwide Python Engineer",
        company="RemoteCo",
        location="Worldwide",
        work_mode="Remote",
        source="Remotive",
        ats_type="Remotive API",
        apply_url="https://remotive.test/1",
        score_breakdown={"role": 28, "skills": 36, "exp": 15, "region": 12, "history": 0},
        match_score=91,
        full_description="Worldwide remote Python engineer role " * 12,
    )
    app.db.upsert_jobs([global_remote])
    app.worldwide_remote_var.set(True)
    app._on_worldwide_remote_toggled()
    app.update_idletasks()
    # Only the 1 global remote job shows (local on-site Patna cards hidden while checked)
    assert len(app.feed_scroll.winfo_children()) == 1
    app.worldwide_remote_var.set(False)
    app._on_worldwide_remote_toggled()

    # Verify live Dark / White (Light) theme switching works cleanly
    import customtkinter as ctk

    app.theme_selector.set("White")
    app._on_theme_changed("White")
    app.update_idletasks()
    assert app.config.theme == "light"
    assert ctk.get_appearance_mode().lower() == "light"

    app.theme_selector.set("Dark")
    app._on_theme_changed("Dark")
    app.update_idletasks()
    assert app.config.theme == "dark"
    assert ctk.get_appearance_mode().lower() == "dark"


def test_apply_kit_toggle_is_persisted_and_wired_into_apply(ctk_app, monkeypatch) -> None:
    from job_pilot.applicator import ApplicationLaunchResult

    app = ctk_app
    calls: dict[str, bool] = {}

    def fake_open_portal(job, profile, copy_kit: bool = False) -> ApplicationLaunchResult:
        calls["copy_kit"] = copy_kit
        return ApplicationLaunchResult(True, "Test Mode", "Portal opened in test mode.")

    monkeypatch.setattr(app.applicator, "open_portal", fake_open_portal)

    app.copy_kit_var.set(True)
    app._on_copy_kit_toggled()
    app.update_idletasks()
    assert app.config.copy_apply_kit is True
    assert "enabled" in app.status_lbl.cget("text")

    job = JobOpportunity(
        job_id="copykit_1",
        title="Python Developer",
        company="KitCo",
        location="Patna, Bihar, India",
        work_mode="On-site",
        source="Test",
        ats_type="Test",
        apply_url="https://example.test/apply",
    )
    app._apply_to_job(job)
    assert calls["copy_kit"] is True

    app.copy_kit_var.set(False)
    app._on_copy_kit_toggled()
    app._apply_to_job(job)
    assert calls["copy_kit"] is False
