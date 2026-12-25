"""Regression tests for the audit fixes: security/privacy, parsing/regions, adapters, and tailoring."""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from job_pilot.applicator import ApprovedApplicationExecutor, is_safe_web_url
from job_pilot.config import AppConfig, load_config, save_config
from job_pilot.database import JobPilotDatabase
from job_pilot.http_cache import CachedHttpClient, SQLiteHttpCache
from job_pilot.models import CandidateProfile, JobOpportunity, SearchQueryPlan
from job_pilot.needle_engine import Needle2Engine
from job_pilot.portals import (
    AdzunaAdapter,
    AshbyAdapter,
    InternshalaAdapter,
    JoobleAdapter,
    PortalAdapter,
    RemoteOKAdapter,
    SmartRecruitersAdapter,
    WebJobSearchService,
    WeWorkRemotelyAdapter,
    WorkableAdapter,
    _keyword_tokens,
    _matches_any_keyword,
    canonical_dedup_key,
    deduplicate_jobs,
)
from job_pilot.regions import (
    classify_indian_region,
    is_global_remote_location,
    matches_india_scope_or_global_remote,
)
from job_pilot.relevance import classify_job_category
from job_pilot.resume_parser import (
    _PORTFOLIO_RE,
    chunk_resume_for_needle2,
    extract_deterministic_anchors,
    extract_resume_text,
)
from job_pilot.resume_tailor import ResumeTailorService, TailoredResumePlan, _pdf_safe
from job_pilot.scoring import extract_jd_experience_range, score_job


def _client(transport: httpx.BaseTransport, **kwargs) -> CachedHttpClient:
    return CachedHttpClient(
        retries=kwargs.pop("retries", 0),
        rate_limit_seconds=0.0,
        backoff_base=0.0,
        transport=transport,
        **kwargs,
    )


def _job(job_id: str = "j1", **overrides) -> JobOpportunity:
    data = dict(
        job_id=job_id,
        title="Python Developer",
        company="Acme",
        location="Bengaluru, India",
        work_mode="On-site",
        source="Test",
        ats_type="Test",
        apply_url=f"https://example.test/{job_id}",
        full_description="Python FastAPI role in Bengaluru.",
    )
    data.update(overrides)
    return JobOpportunity(**data)


# ---------------------------------------------------------------------------
# HTTP client & cache
# ---------------------------------------------------------------------------


def test_http_post_caches_by_key_and_redacts_secret_on_error(tmp_path: Path) -> None:
    calls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if "fail" in str(req.url):
            raise httpx.ConnectError("boom secret-key-123")
        return httpx.Response(200, text=json.dumps({"jobs": [], "method": req.method}))

    client = _client(httpx.MockTransport(handler), cache=SQLiteHttpCache(tmp_path / "c.db", 60))
    r1 = client.post(
        "https://api.test/jobs/secret-key-123",
        body="{}",
        cache_key="test://post?q=1",
        redact="secret-key-123",
    )
    assert r1.status_code == 200 and '"method": "POST"' in r1.text
    r2 = client.post(
        "https://api.test/jobs/secret-key-123",
        body="{}",
        cache_key="test://post?q=1",
        redact="secret-key-123",
    )
    assert r2.from_cache is True
    assert calls["n"] == 1

    failed = client.post(
        "https://api.test/fail/secret-key-123",
        body="{}",
        cache_key="test://fail",
        redact="secret-key-123",
    )
    assert failed.status_code == 0
    assert "secret-key-123" not in failed.error
    assert "***" in failed.error


def test_http_retry_delay_honors_retry_after_with_cap() -> None:
    client = CachedHttpClient(retries=1, rate_limit_seconds=0.0, backoff_base=0.5)
    assert client._retry_delay(httpx.Response(429, headers={"retry-after": "3"}), 0) == 3.0
    assert client._retry_delay(httpx.Response(429, headers={"retry-after": "999"}), 0) == 10.0
    assert client._retry_delay(httpx.Response(503), 1) == 1.0


# ---------------------------------------------------------------------------
# Database privacy / CSV / connection hygiene
# ---------------------------------------------------------------------------


def test_database_csv_formula_safety_and_delete_queued_by_ids(tmp_path: Path) -> None:
    db = JobPilotDatabase(db_path=tmp_path / "app.db")
    db.upsert_jobs(
        [
            _job("q1", status="queued"),
            _job("q2", status="queued"),
            _job("t1", status="applied", title="=cmd|' /C calc'!A0"),
        ]
    )
    removed = db.delete_queued_jobs_by_ids(["q1", "q2", "t1"])
    assert removed == 2  # tracked job is never deleted
    remaining = {j.job_id: j.status for j in db.list_jobs("all")}
    assert remaining == {"t1": "applied"}

    db.update_job_status("t1", "applied", notes="+SUM(A1:A2)")
    csv_path = tmp_path / "history.csv"
    count = db.export_history_csv(csv_path)
    assert count == 1
    csv_text = csv_path.read_text(encoding="utf-8")
    assert "'=cmd" in csv_text
    assert "'+SUM" in csv_text


def test_database_privacy_wipe_vacuums_and_clears_cache(tmp_path: Path) -> None:
    db = JobPilotDatabase(db_path=tmp_path / "app.db")
    db.save_profile(CandidateProfile(full_name="Aarav Sharma", primary_role="Python Developer"))
    db.upsert_jobs([_job("q1")])
    cache_path = tmp_path / "http.db"
    cache = SQLiteHttpCache(cache_path, ttl_seconds=60)
    cache.set("https://example.test/x", 200, "cached body")
    assert cache.get("https://example.test/x") is not None

    result = db.delete_all_user_data(tailored_dir=tmp_path / "none", cache_db_path=cache_path)
    assert result["tailored_files_deleted"] == 0
    assert db.list_jobs("all") == []
    assert db.load_profile() is None
    assert cache.get("https://example.test/x") is None


# ---------------------------------------------------------------------------
# Config TOML escaping / logging
# ---------------------------------------------------------------------------


def test_config_roundtrip_escapes_special_characters(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.toml"
    cfg = AppConfig(
        home_state='Bihar "North" \\ path\nline2',
        adzuna_app_key='key"with\\slash\tand\ttab',
        jooble_api_key="multi\nline",
        greenhouse_boards=['board"quoted', "back\\slash"],
    )
    save_config(cfg, cfg_file)
    reloaded = load_config(cfg_file)
    assert reloaded.home_state == cfg.home_state
    assert reloaded.adzuna_app_key == cfg.adzuna_app_key
    assert reloaded.jooble_api_key == cfg.jooble_api_key
    assert reloaded.greenhouse_boards == cfg.greenhouse_boards


def test_config_invalid_toml_warns_and_falls_back(tmp_path: Path, caplog) -> None:
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text("not = [valid toml", encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="job_pilot.config"):
        cfg = load_config(cfg_file)
    assert cfg.home_state
    assert any("Could not parse config" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# Applicator URL safety
# ---------------------------------------------------------------------------


def test_apply_url_scheme_validation_blocks_unsafe_urls(monkeypatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr("job_pilot.applicator.webbrowser.open", lambda url: opened.append(url))
    executor = ApprovedApplicationExecutor()
    profile = CandidateProfile(full_name="Aarav Sharma")

    unsafe = executor.open_portal(_job(apply_url="javascript:alert(1)"), profile)
    assert unsafe.success is False
    assert unsafe.mode_used == "Blocked"
    file_launch = executor.open_portal(_job(apply_url="file:///C:/Windows/win.ini"), profile)
    assert file_launch.success is False
    assert opened == []

    safe = executor.open_portal(_job(apply_url="https://boards.greenhouse.io/acme/jobs/1"), profile)
    assert safe.success is True
    assert opened == ["https://boards.greenhouse.io/acme/jobs/1"]
    assert is_safe_web_url("http://example.test") and not is_safe_web_url("ftp://example.test")


# ---------------------------------------------------------------------------
# Regions, relevance, scoring
# ---------------------------------------------------------------------------


def test_regions_mixed_locations_foreign_rejection_and_global_remote() -> None:
    assert classify_indian_region("New York, NY / Bengaluru") == "Karnataka"
    assert classify_indian_region("Pune | Mumbai") == "Maharashtra"
    assert classify_indian_region("Salt Lake City, UT") is None
    assert classify_indian_region("Berlin, Germany") is None
    assert classify_indian_region("Toronto, Canada") is None
    assert classify_indian_region("Kochi, Kerala") == "Kerala"
    assert classify_indian_region("Madhapur, Telangana") == "Telangana"
    assert classify_indian_region("Remote - India") == "Other India"

    assert is_global_remote_location("Worldwide")
    assert is_global_remote_location("Anywhere in the world")
    assert is_global_remote_location("APAC")
    assert is_global_remote_location("IST-friendly")
    assert not is_global_remote_location("christmas holiday")
    assert not is_global_remote_location("New York, NY")

    assert matches_india_scope_or_global_remote("Worldwide Remote", "Remote", "Karnataka")
    assert matches_india_scope_or_global_remote("Bengaluru, India", "Remote", "Karnataka")
    assert not matches_india_scope_or_global_remote("New York, NY", "Remote", "All India")


def test_relevance_catches_modern_it_titles() -> None:
    for title in (
        "Test Automation Engineer",
        "Platform Engineer",
        "Analytics Engineer",
        "Security Engineer",
        "BI Developer",
        "SDET - Playwright",
        "Web Developer",
        "Kubernetes Engineer",
    ):
        assert classify_job_category(title) == "IT", title
    assert classify_job_category("Web Marketing Manager") == "NON_IT"


def test_jd_experience_parsing_supports_yrs_and_colon_forms() -> None:
    assert extract_jd_experience_range("3 yrs of experience required") == (3, None)
    assert extract_jd_experience_range("Experience: 4 yrs") == (4, None)
    assert extract_jd_experience_range("2-4 yrs") == (2, 4)
    assert extract_jd_experience_range("minimum 5 years") == (5, None)
    assert extract_jd_experience_range("fresher friendly") == (0, 1)


def test_scoring_does_not_hard_cap_cross_family_software_titles() -> None:
    cfg = AppConfig()
    capped_role_pts = int(round(0.34 * cfg.weights.role_max))
    profile = CandidateProfile(
        primary_role="Software Developer",
        skills=["Python", "FastAPI", "Docker", "PostgreSQL"],
        years_experience=4,
        home_state="Karnataka",
        region_scope="All India",
    )
    backend = _job("b1", title="Backend Developer")
    civil = _job("c1", title="Civil Engineer")
    score_job(backend, profile, config=cfg)
    score_job(civil, profile, config=cfg)
    assert backend.score_breakdown["role"] > capped_role_pts
    assert civil.score_breakdown["role"] <= capped_role_pts

    data_profile = CandidateProfile(
        primary_role="Data Engineer", skills=["Python", "SQL"], home_state="Karnataka"
    )
    civil_data = _job("c2", title="Civil Engineer")
    score_job(civil_data, data_profile, config=cfg)
    assert civil_data.score_breakdown["role"] <= capped_role_pts


# ---------------------------------------------------------------------------
# Needle fallback heuristics
# ---------------------------------------------------------------------------


def test_needle_fallback_skips_headings_and_action_verbs(tmp_path: Path) -> None:
    resume = tmp_path / "resume.txt"
    resume.write_text(
        "RESUME\n"
        "WORK EXPERIENCE\n"
        "Built Python FastAPI services for payments.\n"
        "- Developed Django tooling for internal teams.\n"
        "ANANYA SHARMA\n"
        "Senior Python Developer\n"
        "ananya@example.com | +91 98765 43210\n"
        "Experience: 4 yrs\n"
        "SKILLS\n"
        "Python, FastAPI, PostgreSQL, Docker\n",
        encoding="utf-8",
    )
    engine = Needle2Engine(AppConfig())
    engine._warmed_up = True
    engine._native_available = False
    profile = engine.analyze_resume(resume)
    assert profile.full_name == "ANANYA SHARMA"
    assert profile.primary_role == "Senior Python Developer"
    assert profile.years_experience == 4

    role = Needle2Engine._infer_role_fallback(
        "- Built a Python Developer platform\nDeveloped Backend Engineer tools\nSoftware Engineer\n"
    )
    assert role == "Software Engineer"

    plan = engine.plan_web_search(CandidateProfile(primary_role="Python Developer", worldwide_remote=True))
    assert plan.worldwide_remote is True


# ---------------------------------------------------------------------------
# Resume parser & tailor
# ---------------------------------------------------------------------------


def test_resume_parser_phone_portfolio_doc_and_chunk_boundaries(tmp_path: Path) -> None:
    anchors = extract_deterministic_anchors(
        "Ananya Sharma\n+91 98765 43210 | ananya@startup.io | github.com/ananya\n"
    )
    assert anchors["phone"] == "+91 98765 43210"
    assert "startup.io" not in anchors["portfolio_url"]
    assert anchors["portfolio_url"] == "https://github.com/ananya"
    assert _PORTFOLIO_RE.findall("mail me at ananya@startup.io") == []

    legacy = tmp_path / "old.doc"
    legacy.write_bytes(b"not really a doc")
    with pytest.raises(ValueError, match="docx"):
        extract_resume_text(legacy)

    line = " ".join(["python"] * 60)
    chunks = chunk_resume_for_needle2(line, max_chars=100, overlap_chars=10)
    assert chunks
    for chunk in chunks:
        assert chunk.text.split()[-1] in line.split()


def test_tailor_avoids_seniority_duplicate_uses_word_boundaries_and_safe_pdf(tmp_path: Path) -> None:
    resume = tmp_path / "resume.txt"
    resume.write_text(
        "WORK EXPERIENCE\n"
        "- Built JavaScript dashboards for clients.\n"
        "- Built Java backend services with Spring.\n"
        "SKILLS\n"
        "Java, JavaScript, Spring\n",
        encoding="utf-8",
    )
    profile = CandidateProfile(
        full_name="Ananya Sharma",
        primary_role="Senior Java Developer",
        seniority="Senior",
        years_experience=5,
        skills=["Java", "JavaScript", "Spring"],
        resume_path=str(resume),
    )
    job = _job(
        title="Java Developer",
        matched_skills=["Java", "Spring"],
        full_description="Need Java and Spring experience.",
    )
    svc = ResumeTailorService(output_dir=tmp_path / "out")
    plan = svc.build_plan(profile, job)
    assert "Senior Senior" not in plan.summary
    assert not plan.summary.startswith("Experienced Senior")
    bullets = [b for b in plan.ranked_bullets if not (b.startswith("[") and b.endswith("]"))]
    assert bullets[0].startswith("Built Java backend")
    assert bullets[1].startswith("Built JavaScript")

    plan.headline = "Java Developer | ₹ 12 LPA → ★ Top Rated"
    plan.summary = "Summary with ✓ and — dashes…"
    plan.education = "B.Tech in CSE"
    pdf_path = svc.export_pdf(profile, job, plan)
    assert pdf_path.exists() and pdf_path.stat().st_size > 500
    safe = _pdf_safe("₹ 12 LPA → ★ ✓ — “quoted”")
    assert "INR " in safe and "->" in safe and "[x]" in safe
    assert safe.encode("cp1252")

    plan2 = TailoredResumePlan(
        headline="Python Developer | Python",
        summary="Experienced Python Developer.",
        prioritized_skills=["Python"],
        ranked_bullets=["[EXPERIENCE]", "Built Python APIs"],
        source_resume_text="Python APIs built here",
    )
    plain_profile = CandidateProfile(full_name="X", primary_role="Python Developer", skills=["Python"])
    assert svc.export_pdf(plain_profile, job, plan2).exists()


# ---------------------------------------------------------------------------
# Portal adapters
# ---------------------------------------------------------------------------


def test_keyword_tokens_and_city_alias_dedup() -> None:
    tokens = _keyword_tokens(["Senior Python Backend Engineer"])
    assert "python" in tokens and "backend" in tokens
    assert "senior" not in tokens and "engineer" not in tokens
    assert _matches_any_keyword("Senior Python Developer", tokens)
    assert not _matches_any_keyword("Account Manager", tokens)
    assert _keyword_tokens(["Software Developer"])  # fallback when all tokens are generic

    j1 = _job("a", title="Python Developer", company="Beta Technologies", location="Bangalore, India")
    j2 = _job("b", title="Python Developer", company="Beta Technologies Pvt Ltd", location="Bengaluru")
    assert canonical_dedup_key(j1) == canonical_dedup_key(j2)
    merged = deduplicate_jobs([j1, j2])
    assert len(merged) == 1
    assert set(merged[0].source_links.keys()) >= {"Test"}


def test_smartrecruiters_parses_country_in_and_nested_jobad() -> None:
    payload = {
        "content": [
            {
                "name": "Python Developer",
                "id": "1",
                "location": {"city": "Bengaluru", "country": "in"},
                "department": {"label": "Engineering"},
                "jobAd": {"sections": {"jobDescription": {"text": "<p>Python FastAPI role.</p>"}}},
            },
            {
                "name": "Accountant",
                "id": "2",
                "location": {"city": "Pune", "country": "in"},
                "department": {"label": "Finance"},
                "jobAd": [],
            },
        ]
    }
    seen_urls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen_urls.append(str(req.url))
        return httpx.Response(200, text=json.dumps(payload))

    adapter = SmartRecruitersAdapter(companies=("BoschGroup",))
    client = _client(httpx.MockTransport(handler))
    jobs = adapter.search(["Python Developer"], ["India"], [], "All India", None, client, lambda _m: None)
    assert len(jobs) == 1
    assert jobs[0].location == "Bengaluru, India"
    assert "Python FastAPI role." in jobs[0].full_description
    assert "country=in" in seen_urls[0] and "limit=100" in seen_urls[0]

    adapter.search(
        ["Python Developer"], ["India"], [], "All India", None, client, lambda _m: None, worldwide_remote=True
    )
    assert "country=in" not in seen_urls[-1] and "limit=100" in seen_urls[-1]


def test_ashby_workable_and_wwr_hardened_parsing() -> None:
    ashby_payload = {
        "jobs": [
            {
                "title": "Python Engineer",
                "jobUrl": "https://jobs.ashbyhq.com/acme/1",
                "teamName": ["Backend", "Platform"],
                "location": {"city": "Pune", "country": "India"},
                "descriptionHtml": "<p>Python role</p>",
            },
            {
                "title": "Sales Manager",
                "jobUrl": "https://jobs.ashbyhq.com/acme/2",
                "teamName": "Sales",
                "location": "Berlin, Germany",
            },
        ]
    }
    ashby = AshbyAdapter(companies=("acme",))
    client = _client(httpx.MockTransport(lambda r: httpx.Response(200, text=json.dumps(ashby_payload))))
    jobs = ashby.search(["Python Developer"], ["India"], [], "All India", None, client, lambda _m: None)
    assert len(jobs) == 1
    assert jobs[0].tags == ["Backend Platform"]

    workable_payload = {
        "total": 1,
        "results": [
            {
                "title": "Python Developer",
                "shortcode": "ABC123",
                "location": {"city": "Hyderabad", "region": "Telangana", "country": "India"},
                "department": ["Engineering", "Backend"],
                "workplace": "remote",
                "published": "2026-12-01",
                "description": "<p>Python backend</p>",
            }
        ],
    }
    workable_methods: list[str] = []

    def workable_handler(req: httpx.Request) -> httpx.Response:
        workable_methods.append(req.method)
        return httpx.Response(200, text=json.dumps(workable_payload))

    workable = WorkableAdapter(companies=("apna",))
    wclient = _client(httpx.MockTransport(workable_handler))
    wjobs = workable.search(["Python Developer"], ["India"], [], "All India", None, wclient, lambda _m: None)
    assert workable_methods == ["POST"]
    assert len(wjobs) == 1
    assert wjobs[0].location == "Hyderabad, Telangana, India"
    assert wjobs[0].work_mode == "Remote"
    assert wjobs[0].published_at == "2026-12-01"
    assert wjobs[0].tags == ["Engineering, Backend"]

    rss = (
        "<rss><channel><item>"
        "<title>Acme Corp: Senior Python Engineer</title>"
        "<link>https://weworkremotely.test/jobs/1</link>"
        "<description>&lt;p&gt;Worldwide Python role&lt;/p&gt;</description>"
        "<pubDate>Mon, 14 Dec 2026 08:00:00 +0000</pubDate>"
        "<region>Anywhere in the World</region>"
        "</item></channel></rss>"
    )
    wwr = WeWorkRemotelyAdapter()
    rclient = _client(httpx.MockTransport(lambda r: httpx.Response(200, text=rss)))
    rjobs = wwr.search(["Python Developer"], ["India"], [], "All India", None, rclient, lambda _m: None)
    assert len(rjobs) == 1
    assert rjobs[0].company == "Acme Corp"
    assert rjobs[0].title == "Senior Python Engineer"
    assert rjobs[0].published_at == "2026-12-14"
    assert "Worldwide Python role" in rjobs[0].full_description
    assert "&lt;" not in rjobs[0].full_description


def test_remoteok_himalayas_adzuna_jooble_and_internshala_fixes(tmp_path: Path) -> None:
    remoteok_payload = [
        {"legal": "notice"},
        {
            "id": "1",
            "position": "Senior Python Engineer",
            "url": "https://remoteok.test/1",
            "company": "Acme",
            "tags": ["python"],
            "description": "<p>Python role</p>",
        },
        {
            "id": "2",
            "position": "Marketing Lead",
            "url": "https://remoteok.test/2",
            "company": "Acme",
            "tags": ["marketing"],
            "description": "<p>Marketing role</p>",
        },
    ]
    rok = RemoteOKAdapter()
    rok_client = _client(httpx.MockTransport(lambda r: httpx.Response(200, text=json.dumps(remoteok_payload))))
    rok_jobs = rok.search(["Python Developer"], ["India"], [], "All India", None, rok_client, lambda _m: None)
    assert [j.title for j in rok_jobs] == ["Senior Python Engineer"]

    from job_pilot.portals import HimalayasAdapter

    himalayas_payload = {
        "jobs": [
            {
                "title": "Python Developer",
                "companyName": "Acme",
                "description": "<p>Python role</p>",
                "locationRestrictions": ["India"],
                "applicationLink": "https://himalayas.test/1",
                "salaryMin": "not-a-number",
                "salaryMax": "150000.5",
                "salaryCurrency": "INR",
            }
        ]
    }
    him = HimalayasAdapter()
    him_client = _client(httpx.MockTransport(lambda r: httpx.Response(200, text=json.dumps(himalayas_payload))))
    him_jobs = him.search(["Python Developer"], ["India"], [], "All India", None, him_client, lambda _m: None)
    assert len(him_jobs) == 1
    assert him_jobs[0].salary == "150,000"

    seen_urls: list[str] = []

    def adzuna_handler(req: httpx.Request) -> httpx.Response:
        seen_urls.append(str(req.url))
        payload = {
            "results": [
                {
                    "title": "Python Developer",
                    "redirect_url": "https://adzuna.test/1",
                    "company": {"display_name": "Acme"},
                    "location": {"display_name": "Austin, TX"},
                    "description": "Python role",
                    "salary_min": 100000,
                    "salary_max": 150000,
                }
            ]
        }
        return httpx.Response(200, text=json.dumps(payload))

    adzuna = AdzunaAdapter(app_id="id+1", app_key="key&2")
    az_client = _client(httpx.MockTransport(adzuna_handler))
    az_jobs = adzuna.search(
        ["Python Developer"], ["India"], [], "All India", None, az_client, lambda _m: None, worldwide_remote=True
    )
    assert len(az_jobs) == 1
    assert az_jobs[0].salary == "$100,000–$150,000"
    assert "id%2B1" in seen_urls[0] and "key%262" in seen_urls[0]

    calls = {"n": 0}
    methods: list[str] = []

    def jooble_handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        methods.append(req.method)
        return httpx.Response(
            200,
            text=json.dumps(
                {
                    "jobs": [
                        {
                            "title": "Python Developer",
                            "link": "https://jooble.test/1",
                            "company": "Acme",
                            "location": "Pune",
                            "snippet": "Python role",
                        }
                    ]
                }
            ),
        )

    jooble = JoobleAdapter(api_key="secret-key-123")
    cache = SQLiteHttpCache(tmp_path / "jooble.db", 60)
    jclient = _client(httpx.MockTransport(jooble_handler), cache=cache)
    jjobs1 = jooble.search(["Python Developer"], ["India"], ["Pune"], "Maharashtra", None, jclient, lambda _m: None)
    v = jooble.search(["Python Developer"], ["India"], ["Pune"], "Maharashtra", None, jclient, lambda _m: None)
    assert len(jjobs1) == 1 and len(v) == 1
    assert methods == ["POST"]
    assert calls["n"] == 1
    assert "secret-key-123" not in jooble.is_healthy()[1]

    def failing_jooble(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("cannot reach secret-key-123")

    bad = JoobleAdapter(api_key="secret-key-123")
    bclient = _client(httpx.MockTransport(failing_jooble))
    assert bad.search(["Python Developer"], ["India"], [], "All India", None, bclient, lambda _m: None) == []
    assert "secret-key-123" not in bad.is_healthy()[1]
    assert "***" in bad.is_healthy()[1]

    intern_html = (
        '<div class="individual_internship" data-href="job/detail/python-1">'
        '<a id="job_title">Python Developer</a>'
        '<p class="company-name">Acme</p>'
        '<p class="locations"><a>Pune</a></p>'
        '<div class="about_job"><div class="text">Python role in Pune.</div></div>'
        "</div>"
    )
    intern = InternshalaAdapter()
    iclient = _client(httpx.MockTransport(lambda r: httpx.Response(200, text=intern_html)))
    ijobs = intern.search(["Python Developer"], ["India"], ["Pune"], "Maharashtra", None, iclient, lambda _m: None)
    assert len(ijobs) == 1
    assert ijobs[0].apply_url == "https://internshala.com/job/detail/python-1"


def test_search_jobs_keeps_global_remote_for_india_scope_and_synonym_terms(tmp_path: Path) -> None:
    class GlobalRemoteAdapter(PortalAdapter):
        name = "GlobalRemote"

        def search(self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False):
            jobs = [
                _job("g1", location="Worldwide Remote", work_mode="Remote", full_description="x" * 200),
                _job("g2", location="New York, NY", work_mode="Remote", full_description="y" * 200),
                _job("g3", location="Kolkata, India", work_mode="On-site", full_description="z" * 200),
            ]
            self._mark_ok(len(jobs))
            return jobs

    svc = WebJobSearchService(
        config=AppConfig(),
        cache=SQLiteHttpCache(tmp_path / "scope.db", 60),
        adapters=[GlobalRemoteAdapter()],
        transport=httpx.MockTransport(lambda _r: httpx.Response(404)),
    )
    profile = CandidateProfile(primary_role="Python Developer", region_scope="West Bengal", skills=["Python"])
    plan = SearchQueryPlan(role_query="Python Developer", region_scope="West Bengal")
    jobs = svc.search_jobs(plan, profile)
    assert {j.job_id for j in jobs} == {"g1", "g3"}

    terms = WebJobSearchService._build_search_terms(
        SearchQueryPlan(role_query="UI/UX Designer"), CandidateProfile(primary_role="UI/UX Designer")
    )
    assert "Product Designer" in terms
