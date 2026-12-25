"""Multi-portal search orchestrator with caching, health tracking, deduplication, hydration, and scoring."""

from __future__ import annotations

import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx

from job_pilot.config import AppConfig, load_config
from job_pilot.http_cache import CachedHttpClient, SQLiteHttpCache
from job_pilot.logging_setup import get_logger
from job_pilot.models import CandidateProfile, JobOpportunity, SearchQueryPlan
from job_pilot.portals.ats_boards import (
    AshbyAdapter,
    GreenhouseAdapter,
    LeverAdapter,
    SmartRecruitersAdapter,
    WorkableAdapter,
)
from job_pilot.portals.base import (
    PortalAdapter,
    Progress,
    _hydrate_generic_html,
    needs_full_jd,
)
from job_pilot.portals.dedup import deduplicate_jobs
from job_pilot.portals.india_scrapers import (
    FreshersworldAdapter,
    InternshalaAdapter,
    LinkedInIndiaAdapter,
)
from job_pilot.portals.remote_apis import (
    AdzunaAdapter,
    ArbeitnowAdapter,
    HimalayasAdapter,
    JobicyAdapter,
    JoobleAdapter,
    RemoteOKAdapter,
    RemotiveAdapter,
    WeWorkRemotelyAdapter,
)
from job_pilot.regions import (
    linkedin_locations_for_scope,
    matches_india_scope_or_global_remote,
    search_cities_for_scope,
)
from job_pilot.relevance import is_within_days
from job_pilot.scoring import score_job


class WebJobSearchService:
    """Orchestrates official + best-effort PortalAdapters with caching, health reporting, dedup, and scoring."""

    def __init__(
        self,
        config: AppConfig | None = None,
        cache: SQLiteHttpCache | None = None,
        adapters: list[PortalAdapter] | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config or load_config()
        self._logger = get_logger("job_pilot.portals")
        self._custom_adapters = adapters is not None
        self.cache = cache or SQLiteHttpCache(
            self.config.cache_db_path(),
            ttl_seconds=self.config.cache_ttl_seconds,
        )
        host_limits = (
            {"www.linkedin.com": 1.0, "in.linkedin.com": 1.0} if transport is None else None
        )
        self.http = CachedHttpClient(
            cache=self.cache,
            retries=self.config.http_retries,
            rate_limit_seconds=0.0 if transport is not None else 0.18,
            backoff_base=0.0 if transport is not None else 0.5,
            transport=transport,
            host_rate_limits=host_limits,
        )
        self.adapters: list[PortalAdapter] = adapters if adapters is not None else self._build_default_adapters()
        self.last_portal_counts: dict[str, int] = {}
        self.last_portal_health: dict[str, tuple[bool, str]] = {}
        self.last_had_healthy_portal: bool = True
        self.last_was_cancelled: bool = False

    def _build_default_adapters(self) -> list[PortalAdapter]:
        adapters: list[PortalAdapter] = [
            # Zero-auth official remote APIs
            RemotiveAdapter(),
            JobicyAdapter(),
            ArbeitnowAdapter(),
            HimalayasAdapter(),
            RemoteOKAdapter(),
            WeWorkRemotelyAdapter(),
            # Zero-auth ATS company boards
            GreenhouseAdapter(boards=tuple(self.config.greenhouse_boards)),
            AshbyAdapter(companies=tuple(self.config.ashby_companies)),
            WorkableAdapter(companies=tuple(self.config.workable_companies)),
            SmartRecruitersAdapter(companies=tuple(self.config.smartrecruiters_companies)),
        ]
        if self.config.lever_companies:
            adapters.append(LeverAdapter(companies=tuple(self.config.lever_companies)))
        if self.config.adzuna_app_id and self.config.adzuna_app_key:
            adapters.append(
                AdzunaAdapter(app_id=self.config.adzuna_app_id, app_key=self.config.adzuna_app_key)
            )
        if self.config.jooble_api_key:
            adapters.append(JoobleAdapter(api_key=self.config.jooble_api_key))
        adapters.extend(
            [
                LinkedInIndiaAdapter(),
                InternshalaAdapter(),
                FreshersworldAdapter(),
            ]
        )
        return adapters

    def update_config(self, config: AppConfig) -> None:
        """Apply updated settings live (rebuilds adapters, refreshes cache TTL and HTTP retries)."""
        self.config = config
        self.cache.ttl_seconds = max(0, int(config.cache_ttl_seconds))
        self.http.retries = max(0, int(config.http_retries))
        if not self._custom_adapters:
            self.adapters = self._build_default_adapters()

    def close(self) -> None:
        self.http.close()

    def format_health_summary(self) -> str:
        """Human-readable portal health strip for UI status bar."""
        if not self.last_portal_health:
            return ""
        parts = [f"{name}: {detail}" for name, (_, detail) in self.last_portal_health.items()]
        return " · ".join(parts)

    def search_jobs(
        self,
        plan: SearchQueryPlan,
        profile: CandidateProfile,
        progress_cb: Progress = None,
        limit: int = 120,
        bypass_cache: bool = False,
        history_prefs: dict[str, set[str]] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> list[JobOpportunity]:
        scope = plan.region_scope or profile.region_scope
        queries = self._build_search_terms(plan, profile)
        locations = linkedin_locations_for_scope(scope, profile.location)
        cities = search_cities_for_scope(scope)
        days = plan.posted_within_days

        def say(msg: str) -> None:
            if progress_cb:
                progress_cb(msg)

        if plan.worldwide_remote:
            active_adapters = [a for a in self.adapters if a.is_official_api] or list(self.adapters)
            say(f"Searching worldwide remote portals for '{queries[0]}'…")
        else:
            active_adapters = list(self.adapters)
            say(f"Searching {len(active_adapters)} portals [{scope}] for '{queries[0]}'…")

        raw: list[JobOpportunity] = []
        counts: dict[str, int] = {}
        health: dict[str, tuple[bool, str]] = {}
        self.last_was_cancelled = False
        self.http.set_cancel_event(cancel_event)

        try:
            with ThreadPoolExecutor(max_workers=max(1, len(active_adapters))) as pool:
                futures = {
                    pool.submit(
                        adapter.search,
                        queries,
                        locations,
                        cities,
                        scope,
                        days,
                        self.http,
                        say,
                        bypass_cache,
                        plan.worldwide_remote,
                    ): adapter
                    for adapter in active_adapters
                }
                for fut in as_completed(futures):
                    adapter = futures[fut]
                    try:
                        batch = fut.result()
                    except Exception as exc:
                        adapter._mark_unhealthy(type(exc).__name__)
                        self._logger.exception("Portal adapter %s crashed", adapter.name)
                        batch = []
                    counts[adapter.name] = len(batch)
                    health[adapter.name] = adapter.is_healthy()
                    raw.extend(batch)
                    _, detail = health[adapter.name]
                    say(f"{adapter.name}: {detail}")

            self.last_portal_counts = counts
            self.last_portal_health = health
            self.last_had_healthy_portal = any(ok for ok, _ in health.values()) if health else False
            if cancel_event is not None and cancel_event.is_set():
                self.last_was_cancelled = True

            eligible: list[JobOpportunity] = []
            for job in raw:
                if plan.worldwide_remote:
                    if "remote" not in job.work_mode.lower() and "remote" not in job.location.lower():
                        continue
                else:
                    if not matches_india_scope_or_global_remote(job.location, job.work_mode, scope):
                        continue
                    if plan.remote_only and "remote" not in job.work_mode.lower():
                        continue
                if not is_within_days(job.published_at, days):
                    continue
                eligible.append(job)

            jobs = deduplicate_jobs(eligible)
            for job in jobs:
                self._score_job_against_profile(job, profile, plan, config=self.config, history_prefs=history_prefs)
            jobs.sort(key=lambda j: (j.category != "IT", -j.match_score))

            to_hydrate = [j for j in jobs if needs_full_jd(j)][:12]
            if to_hydrate and not self.last_was_cancelled:
                total = len(to_hydrate)
                say(f"Loading full JDs for {total} job(s) in parallel…")
                with ThreadPoolExecutor(max_workers=min(4, total)) as pool:
                    hydrate_futures = {pool.submit(self.fetch_full_jd_if_needed, j): j for j in to_hydrate}
                    for done, hfut in enumerate(as_completed(hydrate_futures), start=1):
                        job = hydrate_futures[hfut]
                        try:
                            hfut.result()
                        except Exception as exc:
                            self._logger.warning("Full JD hydration failed for %s: %s", job.job_id, exc)
                        self._score_job_against_profile(
                            job, profile, plan, config=self.config, history_prefs=history_prefs
                        )
                        say(f"Full JD {done}/{total}: {job.title[:30]} ({job.source})")

            jobs.sort(key=lambda j: (j.category != "IT", -j.match_score))
            return jobs[:limit]
        finally:
            self.http.set_cancel_event(None)

    def fetch_full_jd_if_needed(self, job: JobOpportunity) -> JobOpportunity:
        """On-demand full JD hydration via matching PortalAdapter(s) across all source links."""
        if not needs_full_jd(job) or self.http.is_cancelled():
            return job
        adapter_map = {a.name: a for a in self.adapters}
        candidates: list[PortalAdapter] = []
        if job.job_id.startswith("li_india_") and "LinkedIn" in adapter_map:
            candidates.append(adapter_map["LinkedIn"])
        for src_name in (job.source_links or {job.source: job.apply_url}).keys():
            adapter = adapter_map.get(src_name.strip())
            if adapter is not None and adapter not in candidates:
                candidates.append(adapter)

        for adapter in candidates:
            if self.http.is_cancelled():
                return job
            try:
                if adapter.hydrate(job, self.http):
                    return job
            except Exception as exc:
                self._logger.warning("Adapter %s failed to hydrate %s: %s", adapter.name, job.job_id, exc)
        if "linkedin.com" in (job.apply_url or "").lower():
            return job
        try:
            _hydrate_generic_html(self.http, job)
        except Exception as exc:
            self._logger.warning("Generic hydration failed for %s: %s", job.job_id, exc)
        return job

    @staticmethod
    def _build_search_terms(plan: SearchQueryPlan, profile: CandidateProfile) -> list[str]:
        from job_pilot.job_search import normalize_skill_list

        terms: list[str] = []
        role_synonyms: dict[str, list[str]] = {
            "backend": ["Backend Developer", "Python Developer", "API Engineer"],
            "python": ["Python Developer", "Python Backend Engineer", "Software Engineer"],
            "full stack": ["Full Stack Developer", "Software Engineer"],
            "frontend": ["Frontend Developer", "React Developer", "UI Engineer"],
            "react": ["React Developer", "Frontend Engineer", "UI Developer"],
            "angular": ["Angular Developer", "Frontend Engineer"],
            "vue": ["Vue.js Developer", "Frontend Developer"],
            "data scien": ["Data Scientist", "ML Engineer", "AI Engineer"],
            "data engineer": ["Data Engineer", "Big Data Engineer", "ETL Developer"],
            "data analyst": ["Data Analyst", "Business Analyst", "Analytics Engineer"],
            "machine learn": ["Machine Learning Engineer", "AI Engineer", "Data Scientist"],
            "mlops": ["MLOps Engineer", "ML Platform Engineer", "Data Engineer"],
            "llm": ["LLM Engineer", "Generative AI Engineer", "AI Engineer"],
            "genai": ["Generative AI Engineer", "LLM Engineer", "AI Engineer"],
            "nlp": ["NLP Engineer", "ML Engineer", "Data Scientist"],
            "devops": ["DevOps Engineer", "Cloud Engineer", "SRE"],
            "sre": ["Site Reliability Engineer", "DevOps Engineer", "Cloud Engineer"],
            "cloud": ["Cloud Engineer", "AWS Engineer", "DevOps Engineer"],
            "aws": ["AWS Cloud Engineer", "DevOps Engineer", "Cloud Architect"],
            "azure": ["Azure Cloud Engineer", "DevOps Engineer", "Cloud Engineer"],
            "kubernetes": ["DevOps Engineer", "Platform Engineer", "Cloud Engineer"],
            "qa": ["QA Automation Engineer", "Software Tester", "SDET"],
            "sdet": ["SDET", "QA Automation Engineer", "Test Engineer"],
            "automation test": ["Automation Test Engineer", "QA Engineer"],
            "android": ["Android Developer", "Kotlin Developer", "Mobile Developer"],
            "ios": ["iOS Developer", "Swift Developer", "Mobile Developer"],
            "flutter": ["Flutter Developer", "Mobile Developer", "Dart Developer"],
            "react native": ["React Native Developer", "Mobile Developer"],
            "embedded": ["Embedded Software Engineer", "Firmware Engineer", "IoT Developer"],
            "firmware": ["Firmware Engineer", "Embedded Developer"],
            "data": ["Data Analyst", "Data Engineer", "Python Developer"],
            "product manager": ["Product Manager", "Technical Product Manager", "PM"],
            "ui ux": ["UI/UX Designer", "Product Designer", "UX Engineer"],
            "scrum": ["Scrum Master", "Agile Coach", "Project Manager"],
        }

        for t in (plan.role_query, profile.primary_role):
            t = (t or "").strip()
            if t and t.lower() not in {x.lower() for x in terms}:
                terms.append(t)

        lower_role = re.sub(
            r"[^a-z0-9+#.]+", " ", (profile.primary_role or plan.role_query or "").lower()
        )
        for key, syns in role_synonyms.items():
            if key in lower_role:
                for s in syns:
                    if s.lower() not in {x.lower() for x in terms}:
                        terms.append(s)
                break

        norm_skills = normalize_skill_list(profile.skills[:6])
        if len(norm_skills) >= 2:
            pair = f"{norm_skills[0]} {norm_skills[1]}"
            if pair.lower() not in {x.lower() for x in terms}:
                terms.append(pair)
        elif norm_skills:
            broad = f"{norm_skills[0]} Developer"
            if broad.lower() not in {x.lower() for x in terms}:
                terms.append(broad)

        if "software engineer" not in {x.lower() for x in terms}:
            terms.append("Software Engineer")
        return terms[:6]

    @staticmethod
    def _score_job_against_profile(
        job: JobOpportunity,
        profile: CandidateProfile,
        plan: SearchQueryPlan | None = None,
        config: AppConfig | None = None,
        history_prefs: dict[str, set[str]] | None = None,
    ) -> None:
        """Delegate to the explainable 4-pillar scoring engine."""
        score_job(job, profile, plan, config=config, history_prefs=history_prefs)
