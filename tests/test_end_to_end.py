"""Tests: regions, IT/Non-IT relevance, date filters, scoring, portal parsing (offline) and the UI."""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from job_pilot.database import JobPilotDatabase
from job_pilot.models import CandidateProfile, JobOpportunity, SearchQueryPlan
from job_pilot.portals import WebJobSearchService, portal_links
from job_pilot.regions import (
    ALL_STATES,
    INDIA_REGION_SCOPES,
    classify_indian_region,
    matches_region_scope,
)
from job_pilot.relevance import classify_job_category, is_within_days, parse_relative_date


def test_all_states_loaded_and_classified() -> None:
    assert len(ALL_STATES) == 36  # 28 states + 8 union territories
    assert INDIA_REGION_SCOPES[0] == "All India"
    assert "Bihar & Nearby States" not in INDIA_REGION_SCOPES
    for state in ALL_STATES:
        assert state in INDIA_REGION_SCOPES
        assert classify_indian_region(f"{state}, India") == state
    assert classify_indian_region("Patna") == "Bihar"
    assert classify_indian_region("Bengaluru, Karnataka, India") == "Karnataka"
    assert classify_indian_region("Hyderabad") == "Telangana"
    assert classify_indian_region("Guwahati, Assam") == "Assam"
    assert classify_indian_region("Remote - India") == "Other India"
    assert classify_indian_region("Berlin, Germany") is None
    assert matches_region_scope("Pune, Maharashtra", "Maharashtra")
    assert matches_region_scope("Pune, Maharashtra", "All India")
    assert matches_region_scope("Patna, Bihar", "All India")
    assert not matches_region_scope("Pune, Maharashtra", "Kerala")


def test_it_first_classification() -> None:
    assert classify_job_category("Python Backend Developer", "FastAPI Django AWS") == "IT"
    assert classify_job_category("Senior Software Engineer") == "IT"
    assert classify_job_category("Civil Engineer", "Site execution, RCC, AutoCAD") == "NON_IT"
    assert classify_job_category("Site Engineer - Construction") == "NON_IT"
    assert classify_job_category("Business Development Executive") == "NON_IT"
    assert classify_job_category("Mechanical Design Engineer", "SolidWorks") == "NON_IT"
    assert classify_job_category("Engineer", "Build Python and Docker microservices on AWS with SQL") == "IT"
    assert classify_job_category("Data Entry Operator") == "NON_IT"


def test_civil_job_never_scores_high_for_it_candidate() -> None:
    prof = CandidateProfile(
        primary_role="Senior Python Backend Engineer",
        skills=["Python", "FastAPI", "Django", "AWS", "Docker", "SQL"],
        location="Patna, Bihar, India",
    )
    plan = SearchQueryPlan(role_query="Python Engineer")
    civil = JobOpportunity(
        job_id="c1", title="Civil Engineer", company="BuildCo", location="Patna, Bihar", work_mode="On-site",
        source="LinkedIn", ats_type="LinkedIn", apply_url="https://x/1", full_description="Site work, RCC, AutoCAD",
    )
    py = JobOpportunity(
        job_id="p1", title="Python Backend Developer", company="TechCo", location="Patna, Bihar", work_mode="On-site",
        source="LinkedIn", ats_type="LinkedIn", apply_url="https://x/2",
        full_description="Build FastAPI and Django services on AWS using Docker and SQL.",
    )
    WebJobSearchService._score_job_against_profile(civil, prof, plan)
    WebJobSearchService._score_job_against_profile(py, prof, plan)
    assert civil.category == "NON_IT" and civil.match_score <= 38
    assert py.category == "IT" and py.match_score >= 70


def test_date_filters() -> None:
    today = date(2026, 12, 10)
    assert is_within_days((today - timedelta(days=20)).isoformat(), 30, today)
    assert not is_within_days((today - timedelta(days=45)).isoformat(), 30, today)
    assert is_within_days((today - timedelta(days=45)).isoformat(), 90, today)
    assert is_within_days("", 30, today)  # unknown date is kept
    assert parse_relative_date("3 weeks ago", today) == (today - timedelta(days=21)).isoformat()
    assert parse_relative_date("Just now", today) == today.isoformat()


def test_database_category_roundtrip(tmp_path: Path) -> None:
    db = JobPilotDatabase(tmp_path / "t.db")
    job = JobOpportunity(
        job_id="j1", title="Civil Engineer", company="A", location="Patna, Bihar", work_mode="On-site",
        source="LinkedIn", ats_type="LinkedIn", apply_url="https://x", category="NON_IT", match_score=30,
    )
    db.upsert_jobs([job])
    assert db.list_jobs("queued")[0].category == "NON_IT"


def test_portal_links_cover_major_sites() -> None:
    names = [n for n, _ in portal_links("Python Developer", "Patna, Bihar")]
    for expected in ("Naukri", "Indeed India", "Foundit (Monster)", "Shine", "TimesJobs", "Apna"):
        assert expected in names


def test_ui_filters(ctk_app, tmp_path: Path) -> None:
    app = ctk_app
    app.db = JobPilotDatabase(tmp_path / "ui.db")
    app._page_size = 10
    app._visible_limit = 10
    today = date.today()

    def mk(i, title, loc, cat, score, days_ago):
        return JobOpportunity(
            job_id=f"j{i}", title=title, company=f"Co{i}", location=loc, work_mode="On-site", source="LinkedIn",
            ats_type="LinkedIn", apply_url=f"https://x/{i}", category=cat, match_score=score,
            published_at=(today - timedelta(days=days_ago)).isoformat(), full_description="x" * 300,
        )

    app.db.upsert_jobs([
        mk(1, "Python Developer", "Patna, Bihar", "IT", 80, 3),
        mk(2, "Civil Engineer", "Patna, Bihar", "NON_IT", 38, 5),
        mk(3, "Java Developer", "Pune, Maharashtra", "IT", 70, 60),
        mk(4, "Software Engineer", "Ranchi, Jharkhand", "IT", 60, 80),
    ])

    def count():
        app._refresh_main_view()
        app.update_idletasks()
        return len(app.feed_scroll.winfo_children())

    app.tab_selector.set("Job Queue")
    app._active_tab = "Job Queue"
    app.filter_entry.delete(0, "end")
    app.min_score_menu.set("All Matches")
    app.date_filter_menu.set("Any time")
    app.job_type_menu.set("IT first, then Non-IT")

    app.location_filter_menu.set("All India")
    assert count() == 4
    app.job_type_menu.set("IT only")
    assert count() == 3
    app.job_type_menu.set("Non-IT only")
    assert count() == 1
    app.job_type_menu.set("IT first, then Non-IT")
    app.date_filter_menu.set("This month (30 days)")
    assert count() == 2  # jobs 1 and 2 (<=30 days)
    app.date_filter_menu.set("Last 3 months")
    assert count() == 4
    app.date_filter_menu.set("Any time")
    app.location_filter_menu.set("Maharashtra")
    assert count() == 1
    app.location_filter_menu.set("Bihar")
    assert count() == 2
    app.location_filter_menu.set("All India")
    assert count() == 4


def test_tailor_resume_pdf_and_docx(tmp_path: Path) -> None:
    from job_pilot.resume_tailor import ResumeTailorService

    prof = CandidateProfile(
        full_name="Aarav Sharma",
        email="aarav@example.com",
        phone="+91 98765 43210",
        location="Patna, Bihar, India",
        primary_role="Python Backend Engineer",
        seniority="Senior",
        years_experience=5,
        skills=["React", "Python", "Docker", "FastAPI", "PostgreSQL"],
        raw_text_preview=(
            "- Built React admin dashboards for internal teams.\n"
            "- Architected async FastAPI and PostgreSQL microservices on AWS with Docker.\n"
        ),
    )
    job = JobOpportunity(
        job_id="t1",
        title="Python Backend Developer",
        company="Patna Cloud",
        location="Patna, Bihar, India",
        work_mode="On-site",
        source="LinkedIn",
        ats_type="LinkedIn",
        apply_url="https://in.linkedin.com/jobs/view/1",
        matched_skills=["Python", "FastAPI", "PostgreSQL"],
        missing_skills=["Kubernetes"],
        full_description="Looking for Python, FastAPI, PostgreSQL and Docker experience.",
    )
    svc = ResumeTailorService(output_dir=tmp_path)
    plan = svc.build_plan(prof, job)
    assert plan.prioritized_skills[:3] == ["Python", "FastAPI", "PostgreSQL"]
    assert "FastAPI" in plan.ranked_bullets[0]

    pdf_path = svc.export_pdf(prof, job, plan)
    docx_path = svc.export_docx(prof, job, plan)
    assert pdf_path.exists() and pdf_path.stat().st_size > 500
    assert docx_path.exists() and docx_path.stat().st_size > 500
