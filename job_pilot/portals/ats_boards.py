"""Zero-auth official ATS company board adapters (Greenhouse, Lever, Ashby, Workable, SmartRecruiters)."""

from __future__ import annotations

import json
from html import unescape as html_unescape
from urllib.parse import quote_plus

from job_pilot.job_search import build_extractive_tldr, clean_html_to_readable_text
from job_pilot.models import JobOpportunity
from job_pilot.portals.base import (
    _COUNTRY_NAMES,
    PortalAdapter,
    _epoch_to_date,
    _keyword_tokens,
    _make_id,
    _matches_any_keyword,
    _mentions_india,
    _run_boards_concurrently,
)


class GreenhouseAdapter(PortalAdapter):
    """Official Greenhouse public board JSON API for configured company boards."""

    name = "Greenhouse"
    is_official_api = True
    DEFAULT_BOARDS = (
        # Live-verified high-hiring India & remote-open Greenhouse boards
        "okta", "mongodb", "zscaler", "databricks", "stripe",
        "rubrik", "gitlab", "hackerrank", "fivetran", "twilio",
        "elastic", "turing", "groww", "datadog",
    )

    def __init__(self, boards: tuple[str, ...] | list[str] | None = None) -> None:
        super().__init__()
        self.boards = tuple(boards) if boards is not None else self.DEFAULT_BOARDS

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        if not self.boards:
            self._healthy = True
            self._health_detail = "not configured"
            return []

        def _fetch_board(board: str) -> tuple[list[JobOpportunity], str | None]:
            if client.is_cancelled():
                return [], None
            url = f"https://boards-api.greenhouse.io/v1/boards/{quote_plus(board)}/jobs?content=true"
            res = client.get(url, bypass_cache=bypass_cache)
            if res.status_code != 200:
                return [], f"{board}: {res.error or f'HTTP {res.status_code}'}"
            try:
                payload = json.loads(res.text)
            except Exception:
                return [], f"{board}: bad JSON"
            company = board.replace("-", " ").replace("_", " ").title()
            batch: list[JobOpportunity] = []
            for item in payload.get("jobs") or []:
                title = str(item.get("title") or "").strip()
                job_url = str(item.get("absolute_url") or "").strip()
                if not title or not job_url:
                    continue
                loc_obj = item.get("location")
                if isinstance(loc_obj, dict):
                    loc_name = str(loc_obj.get("name") or "").strip()
                else:
                    loc_name = str(loc_obj or "").strip()
                location = loc_name or "India"
                if not worldwide_remote and not _mentions_india(location):
                    continue
                jd = clean_html_to_readable_text(html_unescape(str(item.get("content") or "")))
                tags = [
                    str(d.get("name"))
                    for d in (item.get("departments") or [])
                    if isinstance(d, dict) and d.get("name")
                ][:5]
                remote = "remote" in location.lower() or "remote" in title.lower()
                batch.append(
                    JobOpportunity(
                        job_id=_make_id("greenhouse", board, title, job_url),
                        title=title,
                        company=company,
                        location=location,
                        work_mode="Remote" if remote else "On-site / Hybrid",
                        source=self.name,
                        ats_type="Greenhouse API",
                        apply_url=job_url,
                        source_links={self.name: job_url},
                        published_at=str(item.get("updated_at") or "")[:10],
                        tags=tags,
                        brief_note=build_extractive_tldr(jd),
                        full_description=jd,
                    )
                )
            return batch, None

        results, failures = _run_boards_concurrently(self.boards, _fetch_board, client)
        if failures and len(failures) == len(self.boards):
            self._mark_unhealthy("all boards failed")
        else:
            self._mark_ok(len(results))
        return results


class LeverAdapter(PortalAdapter):
    """Official Lever public postings JSON API for configured company tokens."""

    name = "Lever"
    is_official_api = True

    def __init__(self, companies: tuple[str, ...] | list[str] | None = None) -> None:
        super().__init__()
        self.companies = tuple(companies or ())

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        if not self.companies:
            self._healthy = True
            self._health_detail = "not configured"
            return []

        def _fetch_company(company_slug: str) -> tuple[list[JobOpportunity], str | None]:
            if client.is_cancelled():
                return [], None
            url = f"https://api.lever.co/v0/postings/{quote_plus(company_slug)}?mode=json"
            res = client.get(url, bypass_cache=bypass_cache)
            if res.status_code != 200:
                return [], f"{company_slug}: {res.error or f'HTTP {res.status_code}'}"
            try:
                payload = json.loads(res.text)
            except Exception:
                return [], f"{company_slug}: bad JSON"
            if not isinstance(payload, list):
                return [], None
            company = str(company_slug).replace("-", " ").replace("_", " ").title()
            batch: list[JobOpportunity] = []
            for item in payload:
                if not isinstance(item, dict):
                    continue
                title = str(item.get("text") or "").strip()
                job_url = str(item.get("hostedUrl") or "").strip()
                if not title or not job_url:
                    continue
                categories = item.get("categories") or {}
                loc_name = str(categories.get("location") or "").strip() if isinstance(categories, dict) else ""
                location = loc_name or "India"
                if not worldwide_remote and not _mentions_india(location):
                    continue
                jd_parts = [str(item.get("descriptionPlain") or "")]
                for block in item.get("lists") or []:
                    if isinstance(block, dict):
                        jd_parts.append(str(block.get("text") or ""))
                        jd_parts.append(str(block.get("content") or ""))
                jd = clean_html_to_readable_text(html_unescape("\n".join(jd_parts)))
                tags: list[str] = []
                if isinstance(categories, dict):
                    for key in ("team", "commitment"):
                        val = str(categories.get(key) or "").strip()
                        if val:
                            tags.append(val)
                remote = "remote" in location.lower() or "remote" in title.lower()
                batch.append(
                    JobOpportunity(
                        job_id=_make_id("lever", company_slug, title, job_url),
                        title=title,
                        company=company,
                        location=location,
                        work_mode="Remote" if remote else "On-site / Hybrid",
                        source=self.name,
                        ats_type="Lever API",
                        apply_url=job_url,
                        source_links={self.name: job_url},
                        published_at=_epoch_to_date(item.get("createdAt")),
                        tags=tags[:6],
                        brief_note=build_extractive_tldr(jd),
                        full_description=jd,
                    )
                )
            return batch, None

        results, failures = _run_boards_concurrently(self.companies, _fetch_company, client)
        if failures and len(failures) == len(self.companies):
            self._mark_unhealthy("all companies failed")
        else:
            self._mark_ok(len(results))
        return results


class AshbyAdapter(PortalAdapter):
    """Official Ashby public job board API for configured company slugs."""

    name = "Ashby"
    is_official_api = True
    DEFAULT_COMPANIES = (
        # Live-verified active Ashby company boards (remote & global/India-open roles)
        "openai", "ramp", "plaid", "notion", "supabase",
        "perplexity", "elevenlabs", "ashby", "render", "langchain",
        "sentry", "vanta", "linear", "livekit", "resend",
    )

    def __init__(self, companies: tuple[str, ...] | list[str] | None = None) -> None:
        super().__init__()
        self.companies = tuple(companies) if companies is not None else self.DEFAULT_COMPANIES

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        if not self.companies:
            self._healthy = True
            self._health_detail = "not configured"
            return []

        keywords = _keyword_tokens(queries)

        def _fetch_company(slug: str) -> tuple[list[JobOpportunity], str | None]:
            if client.is_cancelled():
                return [], None
            url = f"https://api.ashbyhq.com/posting-api/job-board/{quote_plus(slug)}"
            res = client.get(url, bypass_cache=bypass_cache)
            if res.status_code != 200:
                return [], f"{slug}: {res.error or f'HTTP {res.status_code}'}"
            try:
                payload = json.loads(res.text)
            except Exception:
                return [], f"{slug}: bad JSON"

            company = slug.replace("-", " ").replace("_", " ").title()
            batch: list[JobOpportunity] = []
            for item in payload.get("jobs") or []:
                title = str(item.get("title") or "").strip()
                job_url = str(item.get("jobUrl") or item.get("applyUrl") or "").strip()
                if not title or not job_url:
                    continue
                team_raw = item.get("teamName")
                team = " ".join(str(t) for t in team_raw if t) if isinstance(team_raw, list) else str(team_raw or "")
                dept = str(item.get("departmentName") or team or "").strip()
                combined = f"{title} {team} {dept}".lower()
                if keywords and not _matches_any_keyword(combined, keywords):
                    continue
                loc_obj = item.get("location")
                if isinstance(loc_obj, dict):
                    location = str(loc_obj.get("city") or loc_obj.get("country") or "").strip()
                elif isinstance(loc_obj, str):
                    location = loc_obj.strip()
                else:
                    location = ""
                if not location:
                    location = "India / Remote"
                if not worldwide_remote and not _mentions_india(location) and "remote" not in location.lower():
                    continue
                jd = clean_html_to_readable_text(str(item.get("descriptionHtml") or item.get("description") or ""))
                is_remote = bool(item.get("isRemote")) or "remote" in location.lower()
                batch.append(
                    JobOpportunity(
                        job_id=_make_id("ashby", slug, title, job_url),
                        title=title,
                        company=company,
                        location=location,
                        work_mode="Remote" if is_remote else "On-site / Hybrid",
                        source=self.name,
                        ats_type="Ashby API",
                        apply_url=job_url,
                        source_links={self.name: job_url},
                        published_at=str(item.get("publishedAt") or item.get("updatedAt") or "")[:10],
                        tags=[dept] if dept else [],
                        brief_note=build_extractive_tldr(jd) if jd else f"{title} at {company}.",
                        full_description=jd or f"{title} at {company}.",
                    )
                )
            return batch, None

        results, failures = _run_boards_concurrently(self.companies, _fetch_company, client)
        if failures and len(failures) == len(self.companies):
            self._mark_unhealthy("all boards failed")
        else:
            self._mark_ok(len(results))
        return results


class WorkableAdapter(PortalAdapter):
    """Official Workable public board v3 POST API for configured company slugs."""

    name = "Workable"
    is_official_api = True
    DEFAULT_COMPANIES = (
        # Live-verified India Workable board (avoids 404 throttling on inactive slugs)
        "apna",
    )

    def __init__(self, companies: tuple[str, ...] | list[str] | None = None) -> None:
        super().__init__()
        self.companies = tuple(companies) if companies is not None else self.DEFAULT_COMPANIES

    @staticmethod
    def _extract_location(item: dict) -> str:
        loc_obj = item.get("location")
        if isinstance(loc_obj, dict):
            parts = [
                str(loc_obj.get("city") or "").strip(),
                str(loc_obj.get("region") or "").strip(),
                str(loc_obj.get("country") or "").strip(),
            ]
            joined = ", ".join(p for p in parts if p)
            if joined:
                return joined
        elif isinstance(loc_obj, str) and loc_obj.strip():
            return loc_obj.strip()
        city = str(item.get("city") or "").strip()
        country = str(item.get("country") or "").strip()
        return ", ".join(p for p in (city, country) if p) or "India"

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        if not self.companies:
            self._healthy = True
            self._health_detail = "not configured"
            return []

        keywords = _keyword_tokens(queries)
        post_body = json.dumps(
            {"query": "", "location": [], "department": [], "worktype": [], "remote": []}
        )

        def _fetch_company(slug: str) -> tuple[list[JobOpportunity], str | None]:
            if client.is_cancelled():
                return [], None
            url = f"https://apply.workable.com/api/v3/accounts/{quote_plus(slug)}/jobs"
            res = client.post(
                url,
                body=post_body,
                headers={"Content-Type": "application/json"},
                cache_key=f"workable://{slug}/jobs",
                bypass_cache=bypass_cache,
            )
            if res.status_code != 200:
                return [], f"{slug}: {res.error or f'HTTP {res.status_code}'}"
            try:
                payload = json.loads(res.text)
            except Exception:
                return [], f"{slug}: bad JSON"

            company = slug.replace("-", " ").replace("_", " ").title()
            if isinstance(payload, list):
                workable_items = payload
            elif isinstance(payload, dict):
                workable_items = payload.get("results") or payload.get("jobs") or []
            else:
                workable_items = []
            batch: list[JobOpportunity] = []
            for item in workable_items:
                if not isinstance(item, dict):
                    continue
                title = str(item.get("title") or "").strip()
                shortcode = str(item.get("shortcode") or item.get("id") or "").strip()
                job_url = f"https://apply.workable.com/{slug}/j/{shortcode}" if shortcode else ""
                if not title or not job_url:
                    continue
                dept_raw = item.get("department")
                if isinstance(dept_raw, list):
                    dept = ", ".join(str(d) for d in dept_raw if d)
                else:
                    dept = str(dept_raw or "").strip()
                combined = f"{title} {dept}".lower()
                if keywords and not _matches_any_keyword(combined, keywords):
                    continue
                location = self._extract_location(item)
                if not worldwide_remote and not _mentions_india(location) and "remote" not in location.lower():
                    continue
                is_remote = (
                    bool(item.get("remote"))
                    or str(item.get("workplace") or "").lower() == "remote"
                    or "remote" in location.lower()
                )
                jd = clean_html_to_readable_text(str(item.get("description") or ""))
                batch.append(
                    JobOpportunity(
                        job_id=_make_id("workable", slug, title, job_url),
                        title=title,
                        company=company,
                        location=location,
                        work_mode="Remote" if is_remote else "On-site / Hybrid",
                        source=self.name,
                        ats_type="Workable API",
                        apply_url=job_url,
                        source_links={self.name: job_url},
                        published_at=_epoch_to_date(
                            item.get("published") or item.get("published_on") or item.get("created_at")
                        ),
                        tags=[dept] if dept else [],
                        brief_note=build_extractive_tldr(jd) if jd else f"{title} at {company}.",
                        full_description=jd or f"{title} at {company}.",
                    )
                )
            return batch, None

        results, failures = _run_boards_concurrently(self.companies, _fetch_company, client)
        if failures and len(failures) == len(self.companies):
            self._mark_unhealthy("all companies failed")
        else:
            self._mark_ok(len(results))
        return results


class SmartRecruitersAdapter(PortalAdapter):
    """Official SmartRecruiters public postings API for configured company slugs.

    Company identifiers are case-sensitive (e.g. 'BoschGroup', 'Swiggy', 'Eurofins').
    """

    name = "SmartRecruiters"
    is_official_api = True
    DEFAULT_COMPANIES = (
        # Live-verified case-sensitive SmartRecruiters India employers (1,200+ live India jobs)
        "BoschGroup", "Eurofins", "Swiggy", "Sutherland", "NielsenIQ",
        "Experian", "AveryDennison", "Continental", "WesternDigital",
    )

    def __init__(self, companies: tuple[str, ...] | list[str] | None = None) -> None:
        super().__init__()
        self.companies = tuple(companies) if companies is not None else self.DEFAULT_COMPANIES

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        if not self.companies:
            self._healthy = True
            self._health_detail = "not configured"
            return []

        keywords = _keyword_tokens(queries)

        def _fetch_company(slug: str) -> tuple[list[JobOpportunity], str | None]:
            if client.is_cancelled():
                return [], None
            params = "limit=100" if worldwide_remote else "limit=100&country=in"
            url = f"https://api.smartrecruiters.com/v1/companies/{quote_plus(slug)}/postings?{params}"
            res = client.get(url, bypass_cache=bypass_cache)
            if res.status_code != 200:
                return [], f"{slug}: {res.error or f'HTTP {res.status_code}'}"
            try:
                payload = json.loads(res.text)
            except Exception:
                return [], f"{slug}: bad JSON"

            company = slug.replace("-", " ").replace("_", " ").title()
            batch: list[JobOpportunity] = []
            for item in payload.get("content") or []:
                if not isinstance(item, dict):
                    continue
                title = str(item.get("name") or "").strip()
                ref_num = str(item.get("refNumber") or item.get("id") or "").strip()
                job_url = (
                    str(item.get("applyUrl") or "").strip()
                    or f"https://careers.smartrecruiters.com/{slug}/{ref_num}"
                )
                if not title or not job_url:
                    continue
                dept_obj = item.get("department") or {}
                dept = str(dept_obj.get("label") or "").strip() if isinstance(dept_obj, dict) else ""
                combined = f"{title} {dept}".lower()
                if keywords and not _matches_any_keyword(combined, keywords):
                    continue
                raw_loc = item.get("location")
                loc_obj: dict[str, object] = raw_loc if isinstance(raw_loc, dict) else {}
                city = str(loc_obj.get("city") or "").strip()
                raw_country = str(loc_obj.get("country") or "").strip()
                country = _COUNTRY_NAMES.get(raw_country.lower(), raw_country)
                location = ", ".join(p for p in [city, country] if p) or "India"
                if not worldwide_remote and not _mentions_india(location) and "remote" not in location.lower():
                    continue
                is_remote = bool(loc_obj.get("remote")) or "remote" in location.lower()
                type_obj = item.get("typeOfEmployment") or {}
                emp_type = str(type_obj.get("label") or "").strip() if isinstance(type_obj, dict) else ""
                jd = ""
                job_ad = item.get("jobAd")
                if isinstance(job_ad, dict):
                    sections = job_ad.get("sections")
                    if isinstance(sections, dict):
                        desc = sections.get("jobDescription")
                        if isinstance(desc, dict):
                            jd = clean_html_to_readable_text(str(desc.get("text") or ""))
                batch.append(
                    JobOpportunity(
                        job_id=_make_id("sr", slug, title, job_url),
                        title=title,
                        company=company,
                        location=location,
                        work_mode="Remote" if is_remote else "On-site / Hybrid",
                        source=self.name,
                        ats_type="SmartRecruiters API",
                        apply_url=job_url,
                        source_links={self.name: job_url},
                        published_at=str(item.get("releasedDate") or item.get("createDate") or "")[:10],
                        tags=[t for t in [dept, emp_type] if t][:3],
                        brief_note=build_extractive_tldr(jd) if jd else f"{title} at {company} ({location}).",
                        full_description=jd or f"{title} at {company} ({location}).",
                    )
                )
            return batch, None

        results, failures = _run_boards_concurrently(self.companies, _fetch_company, client)
        if failures and len(failures) == len(self.companies):
            self._mark_unhealthy("all companies failed")
        else:
            self._mark_ok(len(results))
        return results
