"""Offline MockTransport tests for the zero-auth official ATS feeds and parallel JD hydration."""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from job_pilot.config import AppConfig, load_config, save_config
from job_pilot.http_cache import CachedHttpClient, SQLiteHttpCache
from job_pilot.models import CandidateProfile, JobOpportunity, SearchQueryPlan
from job_pilot.portals import (
    ArbeitnowAdapter,
    GreenhouseAdapter,
    HimalayasAdapter,
    LeverAdapter,
    PortalAdapter,
    WebJobSearchService,
)

_ARBEITNOW_JSON = json.dumps(
    {
        "data": [
            {
                "slug": "remote-python-india",
                "title": "Remote Python Engineer",
                "company_name": "IndiaCloud",
                "description": "<p>Remote Python, FastAPI role open to India.</p>",
                "remote": True,
                "url": "https://arbeitnow.test/jobs/1",
                "tags": ["Python", "FastAPI"],
                "job_types": ["full_time"],
                "location": "Remote, India",
                "created_at": 1797244252,
            },
            {
                "slug": "berlin-marketing",
                "title": "Marketing Manager",
                "company_name": "BerlinCorp",
                "description": "<p>On-site marketing role in Berlin.</p>",
                "remote": False,
                "url": "https://arbeitnow.test/jobs/2",
                "tags": ["Marketing"],
                "job_types": ["full_time"],
                "location": "Berlin",
                "created_at": 1797244252,
            },
        ]
    }
)

_HIMALAYAS_JSON = json.dumps(
    {
        "jobs": [
            {
                "title": "Backend Developer",
                "companyName": "GlobalTech",
                "description": "<p>Python and PostgreSQL backend role.</p>",
                "locationRestrictions": ["India"],
                "parentCategories": ["Engineering"],
                "employmentType": "Full Time",
                "pubDate": 1797248079,
                "applicationLink": "https://himalayas.test/jobs/1",
                "guid": "himalayas-1",
            },
            {
                "title": "Sales Lead",
                "companyName": "EuroSales",
                "description": "<p>Sales role.</p>",
                "locationRestrictions": ["Germany"],
                "parentCategories": ["Sales"],
                "employmentType": "Full Time",
                "pubDate": 1797248079,
                "applicationLink": "https://himalayas.test/jobs/2",
                "guid": "himalayas-2",
            },
        ]
    }
)

_GREENHOUSE_JSON = json.dumps(
    {
        "jobs": [
            {
                "title": "Senior Python Developer",
                "absolute_url": "https://boards.greenhouse.io/groww/jobs/501",
                "location": {"name": "Bengaluru, India"},
                "content": "&lt;p&gt;Build Python APIs with FastAPI.&lt;/p&gt;",
                "updated_at": "2026-12-10T09:00:00-05:00",
                "departments": [{"name": "Engineering"}],
            },
            {
                "title": "Account Executive",
                "absolute_url": "https://boards.greenhouse.io/groww/jobs/502",
                "location": {"name": "Mumbai, India"},
                "content": "&lt;p&gt;Sell our products.&lt;/p&gt;",
                "updated_at": "2026-12-09T09:00:00-05:00",
                "departments": [{"name": "Sales"}],
            },
        ]
    }
)

_LEVER_JSON = json.dumps(
    [
        {
            "text": "Python Platform Engineer",
            "hostedUrl": "https://jobs.lever.co/acme/abc-123",
            "categories": {"location": "Pune, India", "team": "Platform", "commitment": "Full-time"},
            "createdAt": 1797248079000,
            "descriptionPlain": "Python platform engineering role in Pune.",
        }
    ]
)


def _transport(routes: dict[str, httpx.Response]) -> httpx.MockTransport:
    def handler(req: httpx.Request) -> httpx.Response:
        for fragment, response in routes.items():
            if fragment in str(req.url):
                return response
        return httpx.Response(404, text="")

    return httpx.MockTransport(handler)


def _client(transport: httpx.MockTransport) -> CachedHttpClient:
    return CachedHttpClient(retries=0, rate_limit_seconds=0.0, backoff_base=0.0, transport=transport)


def test_arbeitnow_adapter_filters_india_and_parses_fields() -> None:
    adapter = ArbeitnowAdapter()
    client = _client(_transport({"arbeitnow.com": httpx.Response(200, text=_ARBEITNOW_JSON)}))

    india_jobs = adapter.search(["Python"], ["India"], [], "All India", None, client, lambda _m: None)
    assert len(india_jobs) == 1
    job = india_jobs[0]
    assert job.company == "IndiaCloud"
    assert job.work_mode == "Remote"
    assert job.published_at == "2026-12-14"
    assert adapter.is_healthy()[0] is True

    global_jobs = adapter.search(
        ["Python"], ["India"], [], "All India", None, client, lambda _m: None, worldwide_remote=True
    )
    assert len(global_jobs) == 2


def test_himalayas_adapter_filters_and_parses_fields() -> None:
    adapter = HimalayasAdapter()
    client = _client(_transport({"himalayas.app": httpx.Response(200, text=_HIMALAYAS_JSON)}))

    jobs = adapter.search(["Python"], ["India"], [], "All India", None, client, lambda _m: None)
    assert len(jobs) == 1
    assert jobs[0].title == "Backend Developer"
    assert jobs[0].work_mode == "Remote"
    assert jobs[0].location == "India"

    all_jobs = adapter.search(
        ["Python"], ["India"], [], "All India", None, client, lambda _m: None, worldwide_remote=True
    )
    assert len(all_jobs) == 2


def test_greenhouse_adapter_multiboard_partial_failure_and_escaped_html() -> None:
    adapter = GreenhouseAdapter(boards=("groww", "broken"))
    client = _client(_transport({"boards-api.greenhouse.io/v1/boards/groww": httpx.Response(200, text=_GREENHOUSE_JSON)}))

    jobs = adapter.search(["Python"], ["India"], [], "All India", None, client, lambda _m: None)
    assert len(jobs) == 2
    groww = next(j for j in jobs if j.title == "Senior Python Developer")
    assert groww.company == "Groww"
    assert "Build Python APIs with FastAPI." in groww.full_description
    assert "&lt;" not in groww.full_description and "<p>" not in groww.full_description
    assert adapter.is_healthy()[0] is True  # partial failure keeps adapter healthy

    all_fail = GreenhouseAdapter(boards=("broken",))
    all_fail.search(["Python"], ["India"], [], "All India", None, client, lambda _m: None)
    assert all_fail.is_healthy()[0] is False


def test_lever_adapter_configured_and_unconfigured() -> None:
    idle = LeverAdapter()
    assert idle.search(["Python"], ["India"], [], "All India", None, _client(_transport({})), lambda _m: None) == []
    assert idle.is_healthy() == (True, "not configured")

    adapter = LeverAdapter(companies=("acme",))
    client = _client(_transport({"api.lever.co/v0/postings/acme": httpx.Response(200, text=_LEVER_JSON)}))
    jobs = adapter.search(["Python"], ["India"], [], "All India", None, client, lambda _m: None)
    assert len(jobs) == 1
    assert jobs[0].company == "Acme"
    assert jobs[0].location == "Pune, India"
    assert jobs[0].published_at == "2026-12-14"
    assert jobs[0].tags == ["Platform", "Full-time"]


def test_config_persists_copy_kit_and_ats_board_lists(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.toml"
    cfg = AppConfig(copy_apply_kit=True, greenhouse_boards=["groww", "himalayas"], lever_companies=["acme"])
    save_config(cfg, cfg_file)
    reloaded = load_config(cfg_file)
    assert reloaded.copy_apply_kit is True
    assert reloaded.greenhouse_boards == ["groww", "himalayas"]
    assert reloaded.lever_companies == ["acme"]


def test_default_service_registers_new_ats_feeds(tmp_path: Path) -> None:
    svc = WebJobSearchService(
        config=AppConfig(),
        cache=SQLiteHttpCache(tmp_path / "svc.db", ttl_seconds=60),
        transport=httpx.MockTransport(lambda _r: httpx.Response(404)),
    )
    names = {a.name for a in svc.adapters}
    assert {"Arbeitnow", "Himalayas", "Greenhouse"} <= names
    assert "Lever" not in names  # unconfigured by default

    svc2 = WebJobSearchService(
        config=AppConfig(lever_companies=["acme"]),
        cache=SQLiteHttpCache(tmp_path / "svc2.db", ttl_seconds=60),
        transport=httpx.MockTransport(lambda _r: httpx.Response(404)),
    )
    assert "Lever" in {a.name for a in svc2.adapters}


def test_top_jd_hydration_runs_in_parallel(tmp_path: Path) -> None:
    class FakeAdapter(PortalAdapter):
        name = "FakeFeed"

        def search(self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False):
            jobs = [
                JobOpportunity(
                    job_id=f"fake_{i}",
                    title=f"Python Developer {i}",
                    company=f"Company {i}",
                    location="Patna, Bihar, India",
                    work_mode="On-site",
                    source=self.name,
                    ats_type="Fake",
                    apply_url=f"https://fake.test/{i}",
                    source_links={self.name: f"https://fake.test/{i}"},
                    full_description="Short",
                )
                for i in range(8)
            ]
            self._mark_ok(len(jobs))
            return jobs

    svc = WebJobSearchService(
        config=AppConfig(),
        cache=SQLiteHttpCache(tmp_path / "par.db", ttl_seconds=60),
        adapters=[FakeAdapter()],
        transport=httpx.MockTransport(lambda _r: httpx.Response(404)),
    )

    threads: set[str] = set()
    lock = threading.Lock()

    def tracked_fetch(job: JobOpportunity) -> JobOpportunity:
        with lock:
            threads.add(threading.current_thread().name)
        time.sleep(0.05)
        job.full_description = "Full detailed Python job description " * 12
        job.brief_note = "Detailed"
        return job

    svc.fetch_full_jd_if_needed = tracked_fetch  # type: ignore[method-assign]
    prof = CandidateProfile(primary_role="Python Developer", region_scope="All India", skills=["Python"])
    plan = SearchQueryPlan(role_query="Python Developer", region_scope="All India")
    jobs = svc.search_jobs(plan, prof)

    assert len(jobs) == 8
    assert len(threads) >= 2  # multiple worker threads performed hydration
    assert all("Full detailed" in j.full_description for j in jobs)
