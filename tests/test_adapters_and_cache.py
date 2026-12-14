"""Recorded HTTP fixture tests for portal adapters, health checks, SQLite TTL caching, retries, and deduplication."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from job_pilot.config import AppConfig
from job_pilot.http_cache import CachedHttpClient, SQLiteHttpCache
from job_pilot.models import CandidateProfile, JobOpportunity, SearchQueryPlan
from job_pilot.portals import (
    InternshalaAdapter,
    LinkedInIndiaAdapter,
    WebJobSearchService,
    deduplicate_jobs,
)

# Recorded synthetic HTML/JSON fixtures matching real portal DOM structures
_LINKEDIN_HTML = """
<div class="base-search-card" data-entity-urn="urn:li:jobPosting:990011">
  <h3 class="base-search-card__title">Python Backend Developer</h3>
  <h4 class="base-search-card__subtitle">Acme Tech Pvt Ltd</h4>
  <span class="job-search-card__location">Patna, Bihar, India</span>
  <a class="base-card__full-link" href="https://in.linkedin.com/jobs/view/990011?trk=foo">View</a>
  <time datetime="2026-12-08"></time>
</div>
"""

_LINKEDIN_DETAIL_HTML = """
<div class="show-more-less-html__markup">
  <p>We need a Python Backend Developer with 3+ years experience in FastAPI, PostgreSQL, and Docker.</p>
  <p>Nice to have: Kubernetes.</p>
</div>
"""

_INTERNSHALA_HTML = """
<div class="individual_internship" data-href="/job/detail/python-backend-developer-patna-123">
  <a id="job_title" href="/job/detail/python-backend-developer-patna-123">Python Backend Developer</a>
  <p class="company-name">Acme Tech</p>
  <p class="locations"><a>Patna</a></p>
  <div class="row-1-item"><span class="desktop">₹ 8,00,000</span></div>
  <div class="about_job"><div class="text">Build Python FastAPI APIs in Patna.</div></div>
  <div class="job_skill">Python</div><div class="job_skill">FastAPI</div>
  <span>2 days ago</span>
</div>
"""

_FRESHERSWORLD_HTML = """
<div class="job-container" job_id="5544" job_display_url="https://www.freshersworld.com/jobs/python-ranchi-5544">
  <span class="seo_title">Django Developer Job Opening in Ranchi</span>
  <h3 class="company-name">Jharkhand Soft</h3>
  <span class="job-location"><a>Ranchi</a></span>
  <span class="experience">1 to 3 Years</span>
  <div class="qualification-block"><span class="qualifications">40000 - 60000 Monthly</span></div>
  <span>3 days ago</span>
</div>
"""

_REMOTIVE_JSON = json.dumps(
    {
        "jobs": [
            {
                "title": "Remote Python Engineer",
                "company_name": "GlobalCloud",
                "candidate_required_location": "India",
                "url": "https://remotive.com/remote-jobs/software-dev/123",
                "publication_date": "2026-12-09",
                "salary": "$40k-$60k",
                "tags": ["Python", "AWS"],
                "description": "<p>Remote Python, FastAPI, AWS engineer in India with 3+ years experience.</p>",
            }
        ]
    }
)

_JOBICY_JSON = json.dumps(
    {
        "jobs": [
            {
                "jobTitle": "Senior Backend Python Developer",
                "companyName": "CloudWave",
                "jobGeo": "India",
                "url": "https://jobicy.com/jobs/7788",
                "pubDate": "2026-12-09",
                "jobDescription": "<p>Python, PostgreSQL, Docker remote role in India.</p>",
            }
        ]
    }
)


def test_sqlite_http_cache_ttl_and_retry_backoff(tmp_path: Path) -> None:
    calls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, text="Service Unavailable")
        return httpx.Response(200, text=f"payload-{calls['n']}")

    cache = SQLiteHttpCache(tmp_path / "cache.db", ttl_seconds=60)
    client = CachedHttpClient(
        cache=cache,
        retries=2,
        rate_limit_seconds=0.0,
        backoff_base=0.0,
        transport=httpx.MockTransport(handler),
    )

    # First call retries after 503 and succeeds on attempt 2
    r1 = client.get("https://example.test/api")
    assert r1.status_code == 200 and r1.text == "payload-2" and not r1.from_cache
    assert calls["n"] == 2

    # Second call hits SQLite cache without invoking transport
    r2 = client.get("https://example.test/api")
    assert r2.from_cache and r2.text == "payload-2"
    assert calls["n"] == 2

    # Explicit bypass_cache hits live transport again
    r3 = client.get("https://example.test/api", bypass_cache=True)
    assert not r3.from_cache and r3.text == "payload-3"
    assert calls["n"] == 3

    # Simulated TTL expiry clears entry
    assert cache.get("https://example.test/api", now=9999999999.0) is None


def test_recorded_fixtures_cross_portal_dedup_and_health_reporting(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings" in url:
            return httpx.Response(200, text=_LINKEDIN_HTML)
        if "linkedin.com/jobs-guest/jobs/api/jobPosting/990011" in url:
            return httpx.Response(200, text=_LINKEDIN_DETAIL_HTML)
        if "internshala.com" in url:
            return httpx.Response(200, text=_INTERNSHALA_HTML)
        if "freshersworld.com" in url:
            return httpx.Response(200, text=_FRESHERSWORLD_HTML)
        if "remotive.com" in url:
            return httpx.Response(200, text=_REMOTIVE_JSON)
        if "jobicy.com" in url:
            return httpx.Response(200, text=_JOBICY_JSON)
        return httpx.Response(404, text="")

    cfg = AppConfig(home_state="Bihar")
    cache = SQLiteHttpCache(tmp_path / "http.db", ttl_seconds=300)
    svc = WebJobSearchService(
        config=cfg,
        cache=cache,
        transport=httpx.MockTransport(handler),
    )
    prof = CandidateProfile(
        primary_role="Python Backend Developer",
        years_experience=4,
        home_state="Bihar",
        region_scope="All India",
        skills=["Python", "FastAPI", "PostgreSQL", "Docker", "AWS"],
    )
    plan = SearchQueryPlan(role_query="Python Backend Developer", region_scope="All India")

    jobs = svc.search_jobs(plan, prof)
    # LinkedIn + Internshala both returned "Python Backend Developer" @ "Acme Tech" in Patna -> merged into 1 card!
    acme_cards = [j for j in jobs if "acme" in j.company.lower()]
    assert len(acme_cards) == 1
    assert set(acme_cards[0].source_links.keys()) == {"LinkedIn", "Internshala"}
    assert "FastAPI" in acme_cards[0].full_description  # hydrated from LinkedIn detail!

    # Official APIs Remotive + Jobicy and Freshersworld all healthy and returned jobs
    for name in ("Remotive", "Jobicy", "LinkedIn", "Internshala", "Freshersworld"):
        healthy, _ = svc.last_portal_health[name]
        assert healthy is True
    assert len(jobs) == 4  # 1 merged Acme + 1 Ranchi Freshersworld + 1 Remotive + 1 Jobicy


def test_unhealthy_portal_surfaces_unavailable_in_health_summary(tmp_path: Path) -> None:
    def failing_linkedin(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "linkedin.com" in url:
            return httpx.Response(429, text="Rate limited")
        if "internshala.com" in url:
            return httpx.Response(200, text=_INTERNSHALA_HTML)
        return httpx.Response(200, text="")

    cfg = AppConfig(home_state="Bihar")
    svc = WebJobSearchService(
        config=cfg,
        cache=SQLiteHttpCache(tmp_path / "http2.db", ttl_seconds=60),
        adapters=[LinkedInIndiaAdapter(), InternshalaAdapter()],
        transport=httpx.MockTransport(failing_linkedin),
    )
    prof = CandidateProfile(primary_role="Python Backend Developer", region_scope="All India")
    jobs = svc.search_jobs(SearchQueryPlan(role_query="Python Backend Developer", region_scope="All India"), prof)

    assert len(jobs) == 1  # Internshala still succeeded
    li_ok, li_msg = svc.last_portal_health["LinkedIn"]
    assert li_ok is False
    assert "unavailable" in li_msg
    assert "LinkedIn: unavailable" in svc.format_health_summary()


def test_deduplicate_jobs_unit() -> None:
    j1 = JobOpportunity(
        job_id="a", title="Python Developer", company="Beta Technologies Pvt Ltd",
        location="Patna, Bihar", work_mode="On-site", source="LinkedIn", ats_type="LinkedIn",
        apply_url="https://linkedin.test/1", full_description="Short",
    )
    j2 = JobOpportunity(
        job_id="b", title="Python Developer", company="Beta",
        location="Patna", work_mode="On-site", source="Internshala", ats_type="Internshala",
        apply_url="https://internshala.test/2", full_description="Long detailed Python FastAPI description here.",
    )
    merged = deduplicate_jobs([j1, j2])
    assert len(merged) == 1
    assert set(merged[0].source_links.keys()) == {"LinkedIn", "Internshala"}
    assert "Long detailed" in merged[0].full_description


def test_worldwide_remote_mode_fetches_global_remote_jobs_and_scores_proximity(tmp_path: Path) -> None:
    global_remotive = json.dumps(
        {
            "jobs": [
                {
                    "title": "Remote Python Engineer",
                    "company_name": "EuroTech",
                    "candidate_required_location": "Worldwide",
                    "url": "https://remotive.com/remote-jobs/software-dev/999",
                    "publication_date": "2026-12-09",
                    "tags": ["Python", "FastAPI"],
                    "description": "<p>Worldwide remote Python and FastAPI backend role.</p>",
                }
            ]
        }
    )
    global_jobicy = json.dumps(
        {
            "jobs": [
                {
                    "jobTitle": "Global Remote Backend Developer",
                    "companyName": "AmeriCloud",
                    "jobGeo": "Anywhere",
                    "url": "https://jobicy.com/jobs/8899",
                    "pubDate": "2026-12-09",
                    "jobDescription": "<p>Python, Docker, AWS remote anywhere in the world.</p>",
                }
            ]
        }
    )

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "remotive.com" in url:
            return httpx.Response(200, text=global_remotive)
        if "jobicy.com" in url:
            assert "geo=india" not in url  # global query must not lock geo=india
            return httpx.Response(200, text=global_jobicy)
        return httpx.Response(404, text="")

    cfg = AppConfig(home_state="Bihar")
    svc = WebJobSearchService(
        config=cfg,
        cache=SQLiteHttpCache(tmp_path / "ww_http.db", ttl_seconds=60),
        transport=httpx.MockTransport(handler),
    )
    prof = CandidateProfile(
        primary_role="Python Backend Engineer",
        years_experience=4,
        home_state="Bihar",
        skills=["Python", "FastAPI", "Docker", "AWS"],
        worldwide_remote=True,
    )
    plan = SearchQueryPlan(role_query="Python Backend Engineer", worldwide_remote=True)
    jobs = svc.search_jobs(plan, prof)
    assert len(jobs) == 2
    assert all(j.score_breakdown["region"] == cfg.weights.remote_proximity_points for j in jobs)
