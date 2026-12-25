"""Tests for v1.3.0 high-impact job-seeker features: non-IT skills, 404 caching, bookmarks, manual jobs, ATS audit, outreach templates, platypus PDF, and UI filters."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from job_pilot.database import JobPilotDatabase
from job_pilot.http_cache import CachedHttpClient, SQLiteHttpCache
from job_pilot.job_search import detect_skills_in_text
from job_pilot.models import CandidateProfile, JobOpportunity
from job_pilot.relevance import classify_job_category
from job_pilot.resume_audit import audit_resume, build_grounded_outreach
from job_pilot.resume_tailor import ResumeTailorService
from job_pilot.scoring import profile_is_it, score_job
from job_pilot.ui.career_tools import AddApplicationModal, OutreachTemplatesModal, ResumeAuditModal


def test_non_it_skills_detected_without_breaking_it_classification() -> None:
    acc_text = "Senior Accountant skilled in Tally Prime, GST filing, Taxation, Accounting, MIS Reporting and Excel."
    skills = detect_skills_in_text(acc_text)
    assert {"Tally", "GST", "Taxation", "Accounting", "MIS Reporting", "Excel"}.issubset(set(skills))
    # Must still be classified as NON_IT even with many detected business skills
    assert classify_job_category("Senior Associate", acc_text) == "NON_IT"
    assert classify_job_category("Digital Marketing Executive", "SEO, Google Ads, Meta Ads, Content Writing") == "NON_IT"

    non_it_prof = CandidateProfile(
        primary_role="Accounts Executive",
        skills=["Tally", "GST", "Accounting", "MIS Reporting", "Excel"],
    )
    assert profile_is_it(non_it_prof) is False

    # Non-IT candidate matching a Non-IT role gets full uncapped score!
    non_it_job = JobOpportunity(
        job_id="acc1",
        title="Accounts Executive",
        company="FinCorp India",
        location="Pune, Maharashtra, India",
        work_mode="On-site",
        source="External",
        ats_type="External",
        apply_url="https://example.test/acc1",
        full_description="Looking for Accounts Executive with Tally, GST, Accounting and MIS Reporting skills.",
    )
    score, _ = score_job(non_it_job, non_it_prof)
    assert non_it_job.category == "NON_IT"
    assert score >= 75


def test_http_cache_negative_404_caching_and_expiry(tmp_path: Path) -> None:
    calls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if "missing" in str(req.url):
            return httpx.Response(404, text="Not Found")
        return httpx.Response(503, text="Busy")

    cache = SQLiteHttpCache(tmp_path / "neg.db", ttl_seconds=3600, negative_ttl_seconds=60)
    client = CachedHttpClient(
        cache=cache,
        retries=0,
        rate_limit_seconds=0.0,
        backoff_base=0.0,
        transport=httpx.MockTransport(handler),
    )

    r1 = client.get("https://boards-api.greenhouse.io/v1/boards/missing/jobs")
    assert r1.status_code == 404 and not r1.from_cache
    r2 = client.get("https://boards-api.greenhouse.io/v1/boards/missing/jobs")
    assert r2.status_code == 404 and r2.from_cache is True
    assert calls["n"] == 1  # served from negative cache!

    # Expired negative entry is evicted
    assert cache.get("https://boards-api.greenhouse.io/v1/boards/missing/jobs", now=time.time() + 120) is None

    # Transient 503 must NEVER be cached
    r3 = client.get("https://example.test/busy")
    r4 = client.get("https://example.test/busy")
    assert r3.status_code == 503 and not r4.from_cache
    assert calls["n"] == 3


def test_bookmarks_preserved_across_clear_and_manual_job_creation(tmp_path: Path) -> None:
    db = JobPilotDatabase(tmp_path / "bm.db")
    j1 = JobOpportunity(
        job_id="bm1", title="Python Dev", company="KeepCo", location="Bengaluru, India",
        work_mode="Remote", source="Remotive", ats_type="Remotive API", apply_url="https://example.test/1",
    )
    j2 = JobOpportunity(
        job_id="bm2", title="Java Dev", company="DropCo", location="Pune, India",
        work_mode="On-site", source="Greenhouse", ats_type="Greenhouse API", apply_url="https://example.test/2",
    )
    db.upsert_jobs([j1, j2])
    assert db.toggle_bookmark("bm1") is True

    # Clearing queued jobs keeps bookmarked jobs!
    db.clear_queued_jobs()
    remaining = db.list_jobs("queued")
    assert [j.job_id for j in remaining] == ["bm1"]
    assert remaining[0].is_bookmarked is True

    # Manual external job creation (e.g. Naukri / referral)
    manual = db.add_manual_job(
        title="Backend Developer",
        company="NaukriCo",
        location="Hyderabad, Telangana, India",
        work_mode="Hybrid",
        source="Naukri",
        apply_url="https://www.naukri.com/job/123",
        salary="₹12L",
        status="applied",
        notes="Referred by Amit",
    )
    assert manual.job_id.startswith("manual_")
    loaded = db.get_job(manual.job_id)
    assert loaded is not None and loaded.status == "applied" and loaded.notes == "Referred by Amit"


def test_offline_resume_audit_strong_vs_weak_and_grounded_outreach() -> None:
    strong_text = (
        "Aarav Sharma\nSenior Python Backend Engineer\n"
        "aarav@example.com | +91 98765 43210 | linkedin.com/in/aarav\n\n"
        "PROFESSIONAL SUMMARY\n"
        "Senior Python Backend Engineer with 6 years of experience delivering high-scale cloud APIs.\n\n"
        "TECHNICAL SKILLS\n"
        "Python, FastAPI, Django, PostgreSQL, Docker, Kubernetes, AWS, Redis, CI/CD, Pytest\n\n"
        "WORK EXPERIENCE\n"
        "- Architected async FastAPI services serving 45,000 requests per second with 99.95% uptime.\n"
        "- Reduced AWS infrastructure cost by 32% and cut deployment latency by 45%.\n"
        "- Automated 300+ regression tests with Pytest and GitHub Actions.\n"
        "- Led a team of 5 engineers delivering payment microservices handling ₹50 Cr monthly volume.\n\n"
        "EDUCATION\n"
        "B.Tech in Computer Science (2020)\n"
        + ("Built scalable backend systems and API integrations across microservices. " * 22)
    )
    strong_prof = CandidateProfile(
        full_name="Aarav Sharma",
        email="aarav@example.com",
        phone="+91 98765 43210",
        linkedin_url="https://linkedin.com/in/aarav",
        primary_role="Senior Python Backend Engineer",
        years_experience=6,
        skills=["Python", "FastAPI", "Django", "PostgreSQL", "Docker", "Kubernetes", "AWS", "Redis"],
        raw_text_preview=strong_text,
    )
    strong_rep = audit_resume(strong_prof, strong_text)
    assert strong_rep.score >= 85 and strong_rep.grade == "Strong"
    assert strong_rep.metrics_found >= 4
    assert "ATS RESUME HEALTH CHECK" in strong_rep.to_plain_text()

    weak_rep = audit_resume(CandidateProfile(), "worked on things responsible for tasks")
    assert weak_rep.score < 45 and weak_rep.grade == "Needs Polish"

    # Grounded outreach templates must never invent missing skills (e.g. Rust)
    job = JobOpportunity(
        job_id="o1",
        title="Backend Engineer",
        company="Razorpay",
        location="Bengaluru, India",
        work_mode="Hybrid",
        source="Greenhouse",
        ats_type="Greenhouse API",
        apply_url="https://boards.greenhouse.io/razorpay/jobs/1",
        matched_skills=["Python", "FastAPI", "PostgreSQL", "Rust"],  # Rust not in profile!
        missing_skills=["Rust"],
        applied_at="2026-12-20T10:00:00",
    )
    msgs = build_grounded_outreach(strong_prof, job)
    assert set(msgs.keys()) == {"cover_note", "application_email", "linkedin_dm", "follow_up"}
    for body in msgs.values():
        assert "Razorpay" in body and "Python" in body
        assert "Rust" not in body  # strictly grounded!
    assert "2026-12-20" in msgs["follow_up"]


def test_platypus_pdf_export_handles_xml_and_unicode_safely(tmp_path: Path) -> None:
    prof = CandidateProfile(
        full_name="Riya & Arjun <Test>",
        email="riya@example.com",
        phone="+91 98765 43210",
        location="Bengaluru, India",
        primary_role="Python & Cloud Engineer",
        years_experience=4,
        skills=["Python", "AWS", "Docker"],
        raw_text_preview="WORK EXPERIENCE\nBackend Engineer | R&D Corp | 2022 - Present\n- Reduced cost by ₹15L & latency < 50ms -> 99.9% SLA.\n",
        education_summary="B.Tech CSE — IIT Patna",
    )
    job = JobOpportunity(
        job_id="pdf1",
        title="Python & Cloud Engineer",
        company="R&D <India> Pvt Ltd",
        location="Bengaluru, India",
        work_mode="Remote",
        source="Test",
        ats_type="Test",
        apply_url="https://example.test/1",
        matched_skills=["Python", "AWS", "Docker"],
        full_description="Python AWS Docker role.",
    )
    svc = ResumeTailorService(output_dir=tmp_path)
    plan = svc.build_plan(prof, job)
    pdf = svc.export_pdf(prof, job, plan)
    assert pdf.exists() and pdf.stat().st_size > 1200


def test_ui_career_modals_bookmarks_work_mode_and_fresher_filters(ctk_app, tmp_path: Path) -> None:
    app = ctk_app
    app.db = JobPilotDatabase(tmp_path / "v13_ui.db")
    app._page_size = 10
    app._visible_limit = 10
    app.profile = CandidateProfile(
        full_name="Aarav Sharma",
        email="aarav@example.com",
        phone="+91 98765 43210",
        primary_role="Python Developer",
        years_experience=1,
        skills=["Python", "FastAPI", "SQL"],
    )
    app._populate_sidebar_from_profile()

    jobs = [
        JobOpportunity(
            job_id="f1",
            title="Junior Python Developer",
            company="StartCo",
            location="Bengaluru, Karnataka, India",
            work_mode="Remote",
            source="Remotive",
            ats_type="Remotive API",
            apply_url="https://example.test/f1",
            match_score=85,
            matched_skills=["Python", "FastAPI"],
            full_description="Fresher friendly 0-1 years Python FastAPI role.",
        ),
        JobOpportunity(
            job_id="s1",
            title="Senior Staff Python Architect",
            company="BigCo",
            location="Pune, Maharashtra, India",
            work_mode="On-site",
            source="Greenhouse",
            ats_type="Greenhouse API",
            apply_url="https://example.test/s1",
            match_score=80,
            matched_skills=["Python"],
            full_description="Minimum 8 years experience building distributed systems.",
        ),
    ]
    app.db.upsert_jobs(jobs)
    app.db.set_bookmark("f1", True)

    app._switch_tab("Job Queue")
    app._on_clear_filters_clicked()
    app.update_idletasks()
    assert len(app.feed_scroll.winfo_children()) == 2

    # Work mode filter: Remote -> only f1
    app.work_mode_menu.set("Remote")
    app._refresh_main_view()
    app.update_idletasks()
    assert len(app.feed_scroll.winfo_children()) == 1
    app.work_mode_menu.set("All Modes")

    # Fresher filter -> hides Senior Staff 8+ yrs role
    app.fresher_only_var.set(True)
    app._refresh_main_view()
    app.update_idletasks()
    assert len(app.feed_scroll.winfo_children()) == 1
    assert app.feed_scroll.winfo_children()[0].job.job_id == "f1"
    app.fresher_only_var.set(False)

    # Bookmarked filter -> only f1
    app.bookmarked_only_var.set(True)
    app._refresh_main_view()
    app.update_idletasks()
    assert len(app.feed_scroll.winfo_children()) == 1
    app.bookmarked_only_var.set(False)

    # Smoke-test all 3 new modals
    am = ResumeAuditModal(app, app.profile)
    app.update_idletasks()
    am.destroy()

    om = OutreachTemplatesModal(app, app.profile, jobs[0])
    app.update_idletasks()
    om.destroy()

    submitted: list[dict[str, str]] = []
    add_m = AddApplicationModal(app, default_followup_days=7, on_submit=lambda d: submitted.append(d))
    add_m.title_ent.insert(0, "Python Intern")
    add_m.company_ent.insert(0, "NaukriTest")
    add_m.submit()
    assert len(submitted) == 1 and submitted[0]["company"] == "NaukriTest"
