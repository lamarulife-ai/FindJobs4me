"""Multi-portal India job discovery using pluggable PortalAdapters, health checks, SQLite TTL cache, and deduplication."""

from __future__ import annotations

import hashlib
import json
import re
import threading
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape as html_unescape
from typing import Callable
from urllib.parse import quote_plus

import httpx
from lxml import html as lhtml

from job_pilot.config import AppConfig, load_config
from job_pilot.http_cache import CachedHttpClient, SQLiteHttpCache
from job_pilot.job_search import build_extractive_tldr, clean_html_to_readable_text
from job_pilot.logging_setup import get_logger
from job_pilot.models import CandidateProfile, JobOpportunity, SearchQueryPlan
from job_pilot.regions import (
    SCOPE_ALL,
    classify_indian_region,
    linkedin_locations_for_scope,
    matches_india_scope_or_global_remote,
    search_cities_for_scope,
)
from job_pilot.relevance import is_within_days, parse_relative_date
from job_pilot.scoring import score_job

PLACEHOLDER_MARK = "Click 'View Full JD'"
Progress = Callable[[str], None] | None

# Seniority/noise tokens to skip when picking the best keyword for API tag params
_SENIORITY_NOISE = frozenset({
    "senior", "junior", "lead", "principal", "staff", "associate",
    "sr", "jr", "head", "chief",
})

_GENERIC_KEYWORD_TOKENS = frozenset({
    "developer", "engineer", "engineering", "software", "manager", "analyst",
    "intern", "internship", "specialist", "consultant", "executive", "officer",
    "fresher", "trainee", "remote", "jobs", "job",
})


def _keyword_tokens(queries: list[str]) -> set[str]:
    """Meaningful lowercase keyword tokens from role queries (drops seniority + generic titles)."""
    tokens: set[str] = set()
    fallback: set[str] = set()
    for q in queries[:6]:
        for raw in re.split(r"[^a-z0-9+#.]+", (q or "").lower()):
            tok = raw.strip(".")
            if len(tok) <= 2 or tok.isdigit():
                continue
            if not re.fullmatch(r"[a-z][a-z0-9+#.]*", tok):
                continue
            if tok in _SENIORITY_NOISE:
                continue
            fallback.add(tok)
            if tok not in _GENERIC_KEYWORD_TOKENS:
                tokens.add(tok)
    if not tokens:
        return fallback
    return tokens


def _matches_any_keyword(text: str, keywords: set[str]) -> bool:
    if not keywords:
        return True
    low = (text or "").lower()
    return any(
        re.search(r"(?<![a-z0-9+#])" + re.escape(kw) + r"(?![a-z0-9+#])", low)
        for kw in keywords
    )


def _rss_date_to_iso(value: str) -> str:
    """Convert RFC-2822 RSS pubDate (or ISO date) into YYYY-MM-DD."""
    raw = (value or "").strip()
    if not raw:
        return ""
    try:
        return parsedate_to_datetime(raw).strftime("%Y-%m-%d")
    except Exception:
        pass
    m = re.search(r"(\d{4}-\d{2}-\d{2})", raw)
    return m.group(1) if m else ""


def _safe_int(value: object) -> int | None:
    try:
        if value is None or value == "":
            return None
        return int(float(str(value).replace(",", "")))
    except (TypeError, ValueError):
        return None


_COUNTRY_NAMES = {
    "in": "India", "ind": "India", "us": "United States", "usa": "United States",
    "gb": "United Kingdom", "uk": "United Kingdom", "ca": "Canada", "au": "Australia",
    "de": "Germany", "sg": "Singapore", "ae": "United Arab Emirates",
}


def _best_api_tag(query: str) -> str:
    """Pick the most informative single-word tag from a role query for API calls.

    Strips seniority noise (Senior, Jr, Lead…) and returns the last remaining
    meaningful word so "Senior Python Backend Engineer" → "engineer", not "senior".
    Returns the whole first word as fallback.
    """
    words = [w.lower() for w in query.split() if w.isalpha() and len(w) > 2]
    meaningful = [w for w in words if w not in _SENIORITY_NOISE]
    return meaningful[-1] if meaningful else (words[0] if words else "developer")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _txt(nodes) -> str:
    parts: list[str] = []
    for n in nodes:
        parts.append(n if isinstance(n, str) else n.text_content())
    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def _make_id(prefix: str, *parts: str) -> str:
    digest = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:14]
    return f"{prefix}_{digest}"


def _epoch_to_date(value: object) -> str:
    """Normalize unix seconds/millis or ISO date strings into YYYY-MM-DD."""
    if value is None or value == "":
        return ""
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
        except (OverflowError, OSError, ValueError):
            return ""
    text = str(value).strip()
    if text.isdigit():
        return _epoch_to_date(int(text))
    return text[:10]


def _mentions_india(text: str) -> bool:
    return "india" in (text or "").lower() or classify_indian_region(text or "") is not None


def _run_boards_concurrently(
    slugs: tuple[str, ...],
    fetch_one: Callable[[str], tuple[list[JobOpportunity], str | None]],
    client: CachedHttpClient,
    max_workers: int = 4,
) -> tuple[list[JobOpportunity], list[str]]:
    """Fetch multiple ATS company boards with bounded concurrency to overlap HTTP latency."""
    results: list[JobOpportunity] = []
    failures: list[str] = []
    if len(slugs) <= 1:
        for slug in slugs:
            if client.is_cancelled():
                break
            jobs, err = fetch_one(slug)
            results.extend(jobs)
            if err:
                failures.append(err)
        return results, failures

    with ThreadPoolExecutor(max_workers=min(max_workers, len(slugs))) as pool:
        futures = {pool.submit(fetch_one, slug): slug for slug in slugs}
        for fut in as_completed(futures):
            try:
                jobs, err = fut.result()
            except Exception as exc:
                failures.append(f"{futures[fut]}: {type(exc).__name__}")
                continue
            results.extend(jobs)
            if err:
                failures.append(err)
    return results, failures


def needs_full_jd(job: JobOpportunity) -> bool:
    # Official JSON APIs always return the full JD — skip the extra hydration HTTP call.
    # For scrape-based sources use a lower 150-char threshold (not 260) to avoid
    # re-fetching already-rich descriptions.
    if PLACEHOLDER_MARK in job.full_description:
        return True
    if job.ats_type in (
        "Remotive API", "Jobicy API", "Arbeitnow API",
        "Himalayas API", "Greenhouse API", "Lever API",
        "Remote OK API", "WeWorkRemotely RSS", "Adzuna API",
        "Ashby API", "Workable API", "Jooble API", "SmartRecruiters API",
    ):
        return False
    return len(job.full_description) < 150


def portal_links(role: str, location: str) -> list[tuple[str, str]]:
    """Search-result deep links for portals that cannot be scraped (open in the browser)."""
    city = (location or "India").split(",")[0].strip() or "India"
    r, c = quote_plus(role), quote_plus(city)
    rs, cs = _slug(role), _slug(city)
    return [
        ("Naukri", f"https://www.naukri.com/{rs}-jobs-in-{cs}"),
        ("Indeed India", f"https://in.indeed.com/jobs?q={r}&l={c}"),
        ("Foundit (Monster)", f"https://www.foundit.in/srp/results?query={r}&locations={c}"),
        ("Shine", f"https://www.shine.com/job-search/{rs}-jobs-in-{cs}"),
        ("TimesJobs", f"https://www.timesjobs.com/candidate/job-search.html?txtKeywords={r}&txtLocation={c}"),
        ("Apna", f"https://apna.co/jobs/{rs}-jobs-in-{cs}"),
        ("Glassdoor India", f"https://www.glassdoor.co.in/Job/jobs.htm?sc.keyword={r}&locKeyword={c}"),
        ("Hirist (tech)", f"https://www.hirist.tech/search/{rs}.html"),
        ("Instahyre", f"https://www.instahyre.com/search-jobs/?search=true&skills={r}&location={c}"),
        ("Wellfound (startups)", f"https://wellfound.com/role/l/{rs}/india"),
        ("Google Jobs", f"https://www.google.com/search?q={r}+jobs+in+{c}&ibp=htl;jobs"),
        ("National Career Service (Govt)", "https://www.ncs.gov.in/"),
    ]


# ============================================================================
# Cross-Portal Deduplication
# ============================================================================

_CORP_SUFFIX_RX = re.compile(
    r"\b(?:pvt\.?|private|ltd\.?|limited|inc\.?|llc|llp|technologies|technology|solutions|services|india)\b",
    re.I,
)


_CITY_ALIASES = {
    "bangalore": "bengaluru", "bombay": "mumbai", "gurgaon": "gurugram",
    "calcutta": "kolkata", "madras": "chennai", "trivandrum": "thiruvananthapuram",
    "cochin": "kochi", "vizag": "visakhapatnam", "mysore": "mysuru",
    "mangalore": "mangaluru", "hubli": "hubballi", "belgaum": "belagavi",
    "baroda": "vadodara", "poona": "pune", "allahabad": "prayagraj",
    "banaras": "varanasi", "pondicherry": "puducherry",
}


def canonical_dedup_key(job: JobOpportunity) -> str:
    """Normalized hash key of (company + title + primary city) for cross-portal deduplication."""
    comp = _CORP_SUFFIX_RX.sub("", (job.company or "").lower())
    comp = re.sub(r"[^a-z0-9]+", " ", comp).strip()
    title = re.sub(r"[^a-z0-9]+", " ", (job.title or "").lower()).strip()
    city = (job.location or "").split(",")[0].lower()
    city = re.sub(r"[^a-z0-9]+", " ", city).strip()
    city = _CITY_ALIASES.get(city, city)
    return hashlib.sha1(f"{comp}|{title}|{city}".encode("utf-8")).hexdigest()[:16]


def deduplicate_jobs(jobs: list[JobOpportunity]) -> list[JobOpportunity]:
    """Merge duplicate jobs across portals into one card while preserving all source links."""
    merged: dict[str, JobOpportunity] = {}
    for job in jobs:
        key = canonical_dedup_key(job)
        if key not in merged:
            if not job.source_links and job.source and job.apply_url:
                job.source_links = {job.source: job.apply_url}
            merged[key] = job
            continue

        existing = merged[key]
        # Merge all source portal URLs
        combined_links = dict(existing.source_links)
        for src_name, url in (job.source_links or {job.source: job.apply_url}).items():
            if src_name and url and src_name not in combined_links:
                combined_links[src_name] = url

        # Pick the richer job description as the primary record
        winner, secondary = (
            (job, existing)
            if len(job.full_description) > len(existing.full_description)
            else (existing, job)
        )
        winner.source_links = combined_links
        winner.source = " + ".join(combined_links.keys())
        if not winner.salary and secondary.salary:
            winner.salary = secondary.salary
        if not winner.published_at and secondary.published_at:
            winner.published_at = secondary.published_at
        for tag in secondary.tags:
            if tag not in winner.tags:
                winner.tags.append(tag)
        merged[key] = winner

    return list(merged.values())


# ============================================================================
# Portal Adapter Interface & Implementations
# ============================================================================

class PortalAdapter(ABC):
    """Standard adapter contract with search(), hydrate(), and is_healthy()."""

    name: str = "Portal"
    is_official_api: bool = False

    def __init__(self) -> None:
        self._healthy: bool = True
        self._health_detail: str = "Ready"
        self._last_count: int = 0

    def is_healthy(self) -> tuple[bool, str]:
        """Return (healthy, short human status) from the adapter's latest interaction."""
        return self._healthy, self._health_detail

    def _mark_ok(self, count: int) -> None:
        self._healthy = True
        self._last_count = count
        self._health_detail = f"OK ({count})"

    def _mark_unhealthy(self, reason: str) -> None:
        self._healthy = False
        self._last_count = 0
        self._health_detail = f"unavailable ({reason})"

    @abstractmethod
    def search(
        self,
        queries: list[str],
        locations: list[str],
        cities: list[str],
        scope: str,
        days: int | None,
        client: CachedHttpClient,
        say: Callable[[str], None],
        bypass_cache: bool = False,
        worldwide_remote: bool = False,
    ) -> list[JobOpportunity]:
        """Return raw job opportunities from this portal."""

    def hydrate(self, job: JobOpportunity, client: CachedHttpClient) -> bool:
        """Fetch and attach full JD details for a job owned by this portal."""
        return _hydrate_generic_html(client, job)


class RemotiveAdapter(PortalAdapter):
    """Official Remotive public JSON API (India-eligible remote roles)."""

    name = "Remotive"
    is_official_api = True

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        # Run up to 2 queries (primary role + skill-pair) and deduplicate by URL.
        # This surfaces roles that the broad title query alone would miss.
        seen_urls: set[str] = set()
        results: list[JobOpportunity] = []
        any_ok = False
        for q in queries[:2]:
            if client.is_cancelled():
                break
            url = f"https://remotive.com/api/remote-jobs?search={quote_plus(q)}&limit=40"
            res = client.get(url, bypass_cache=bypass_cache)
            if res.status_code != 200:
                if not any_ok:
                    self._mark_unhealthy(res.error or f"HTTP {res.status_code}")
                break
            try:
                payload = json.loads(res.text)
            except Exception as exc:
                if not any_ok:
                    self._mark_unhealthy(f"JSON {type(exc).__name__}")
                break
            any_ok = True
            for item in payload.get("jobs") or []:
                loc = str(item.get("candidate_required_location") or "Worldwide").strip() or "Worldwide"
                loc_lower = loc.lower()
                # Accept India AND broader APAC/Worldwide/IST-friendly positions
                india_eligible = (
                    "india" in loc_lower
                    or "apac" in loc_lower
                    or "asia" in loc_lower
                    or "worldwide" in loc_lower
                    or "anywhere" in loc_lower
                    or "ist" in loc_lower
                )
                if not worldwide_remote and not india_eligible:
                    continue
                job_url = str(item.get("url") or "").strip()
                title = str(item.get("title") or "").strip()
                if not title or not job_url or job_url in seen_urls:
                    continue
                seen_urls.add(job_url)
                company = str(item.get("company_name") or "Unknown").strip()
                jd = clean_html_to_readable_text(str(item.get("description") or ""))
                results.append(
                    JobOpportunity(
                        job_id=_make_id("remotive_in", company, title, job_url),
                        title=title,
                        company=company,
                        location=loc,
                        work_mode="Remote",
                        source=self.name,
                        ats_type="Remotive API",
                        apply_url=job_url,
                        source_links={self.name: job_url},
                        published_at=str(item.get("publication_date") or "")[:10],
                        salary=str(item.get("salary") or "").strip(),
                        tags=[str(t) for t in (item.get("tags") or []) if t][:6],
                        brief_note=build_extractive_tldr(jd),
                        full_description=jd,
                    )
                )
        if any_ok:
            self._mark_ok(len(results))
        return results


class JobicyAdapter(PortalAdapter):
    """Official Jobicy public v2 remote jobs JSON API filtered for India."""

    name = "Jobicy"
    is_official_api = True

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        # Use _best_api_tag to pick the most informative word (not "senior" / "lead")
        tag = _best_api_tag(queries[0]) if queries else "developer"
        if worldwide_remote:
            url = f"https://jobicy.com/api/v2/remote-jobs?count=50&tag={quote_plus(tag)}"
        else:
            url = f"https://jobicy.com/api/v2/remote-jobs?count=50&geo=india&tag={quote_plus(tag)}"
        res = client.get(url, bypass_cache=bypass_cache)
        if res.status_code != 200:
            self._mark_unhealthy(res.error or f"HTTP {res.status_code}")
            return []
        try:
            payload = json.loads(res.text)
        except Exception as exc:
            self._mark_unhealthy(f"JSON {type(exc).__name__}")
            return []

        results: list[JobOpportunity] = []
        seen_urls: set[str] = set()
        for item in payload.get("jobs") or []:
            geo = str(item.get("jobGeo") or "Worldwide").strip() or "Worldwide"
            geo_lower = geo.lower()
            # Accept India, APAC, Asia, Worldwide, IST-friendly
            india_eligible = (
                "india" in geo_lower
                or "apac" in geo_lower
                or "asia" in geo_lower
                or "worldwide" in geo_lower
                or "anywhere" in geo_lower
                or "ist" in geo_lower
            )
            if not worldwide_remote and not india_eligible:
                continue
            title = str(item.get("jobTitle") or "").strip()
            job_url = str(item.get("url") or "").strip()
            if not title or not job_url or job_url in seen_urls:
                continue
            seen_urls.add(job_url)
            company = str(item.get("companyName") or "Unknown").strip()
            jd = clean_html_to_readable_text(str(item.get("jobDescription") or item.get("jobExcerpt") or ""))
            results.append(
                JobOpportunity(
                    job_id=_make_id("jobicy", company, title, job_url),
                    title=title,
                    company=company,
                    location=geo or "India",
                    work_mode="Remote",
                    source=self.name,
                    ats_type="Jobicy API",
                    apply_url=job_url,
                    source_links={self.name: job_url},
                    published_at=str(item.get("pubDate") or "")[:10],
                    brief_note=build_extractive_tldr(jd),
                    full_description=jd,
                )
            )
        self._mark_ok(len(results))
        return results


class ArbeitnowAdapter(PortalAdapter):
    """Official Arbeitnow public job-board JSON API (large remote-friendly board)."""

    name = "Arbeitnow"
    is_official_api = True

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        results: list[JobOpportunity] = []
        seen: set[str] = set()
        # Add keyword search to the API call so we only fetch relevant roles.
        # Arbeitnow supports ?search= and ?tags= — use the best role tag.
        search_term = quote_plus(_best_api_tag(queries[0])) if queries else "developer"
        for page in (1, 2):
            url = f"https://www.arbeitnow.com/api/job-board-api?page={page}&search={search_term}"
            res = client.get(url, bypass_cache=bypass_cache)
            if res.status_code != 200:
                if page == 1:
                    self._mark_unhealthy(res.error or f"HTTP {res.status_code}")
                    return []
                break
            try:
                payload = json.loads(res.text)
            except Exception as exc:
                self._mark_unhealthy(f"JSON {type(exc).__name__}")
                return []

            batch = payload.get("data") or []
            for item in batch:
                slug = str(item.get("slug") or "").strip()
                title = str(item.get("title") or "").strip()
                job_url = str(item.get("url") or "").strip()
                if not title or not job_url or slug in seen:
                    continue
                seen.add(slug)
                company = str(item.get("company_name") or "Unknown").strip()
                location = str(item.get("location") or "").strip() or "Remote"
                remote = bool(item.get("remote"))
                tags = [str(t) for t in (item.get("tags") or []) if t][:6]
                jd = clean_html_to_readable_text(str(item.get("description") or ""))
                blob = f"{location} {title} {' '.join(tags)} {location}"
                if not worldwide_remote and not _mentions_india(blob):
                    continue
                results.append(
                    JobOpportunity(
                        job_id=_make_id("arbeitnow", company, title, job_url),
                        title=title,
                        company=company,
                        location=location,
                        work_mode="Remote" if remote else "On-site / Hybrid",
                        source=self.name,
                        ats_type="Arbeitnow API",
                        apply_url=job_url,
                        source_links={self.name: job_url},
                        published_at=_epoch_to_date(item.get("created_at")),
                        tags=tags,
                        brief_note=build_extractive_tldr(jd),
                        full_description=jd,
                    )
                )
            if len(batch) < 100:
                break
        self._mark_ok(len(results))
        return results


class HimalayasAdapter(PortalAdapter):
    """Official Himalayas public remote-jobs JSON API filtered for India."""

    name = "Himalayas"
    is_official_api = True

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        search_kw = quote_plus(queries[0]) if queries else "developer"

        # Build URL list:
        # Pass 1 — keyword search (India location restriction or worldwide)
        # Pass 2 — same keyword with UTC+05:30 timezone filter to catch India-friendly
        #          remote roles that don't mention "India" explicitly in locationRestrictions
        urls: list[str] = []
        if worldwide_remote:
            urls.append(f"https://himalayas.app/jobs/api?limit=50&search={search_kw}")
        else:
            urls.append(
                f"https://himalayas.app/jobs/api?limit=50&search={search_kw}"
                f"&timezone={quote_plus('UTC+05:30')}"
            )
            # Also fetch unrestricted to catch roles tagged "Worldwide" that accept India
            urls.append(f"https://himalayas.app/jobs/api?limit=50&search={search_kw}")

        results: list[JobOpportunity] = []
        seen_urls: set[str] = set()
        any_ok = False

        for url in urls:
            if client.is_cancelled():
                break
            res = client.get(url, bypass_cache=bypass_cache)
            if res.status_code != 200:
                if not any_ok:
                    self._mark_unhealthy(res.error or f"HTTP {res.status_code}")
                break
            try:
                payload = json.loads(res.text)
            except Exception as exc:
                if not any_ok:
                    self._mark_unhealthy(f"JSON {type(exc).__name__}")
                break
            any_ok = True

            for item in payload.get("jobs") or []:
                title = str(item.get("title") or "").strip()
                job_url = str(item.get("applicationLink") or item.get("guid") or "").strip()
                if not title or not job_url or job_url in seen_urls:
                    continue
                restrictions = [str(r).strip() for r in (item.get("locationRestrictions") or []) if str(r).strip()]
                location = ", ".join(restrictions) or "Worldwide Remote"
                if not worldwide_remote and not _mentions_india(location):
                    # Still include India-time-zone-friendly roles tagged Worldwide/APAC
                    loc_lower = location.lower()
                    if not ("worldwide" in loc_lower or "anywhere" in loc_lower or "apac" in loc_lower):
                        continue
                seen_urls.add(job_url)
                company = str(item.get("companyName") or "Unknown").strip()
                jd = clean_html_to_readable_text(str(item.get("description") or item.get("excerpt") or ""))
                # Surface salary info from the richer Himalayas schema
                salary_parts: list[str] = []
                sal_min = _safe_int(item.get("salaryMin") or item.get("salary_min"))
                sal_max = _safe_int(item.get("salaryMax") or item.get("salary_max"))
                sal_cur = str(item.get("salaryCurrency") or "USD")
                if sal_min is not None:
                    salary_parts.append(f"{sal_cur} {sal_min:,}")
                if sal_max is not None:
                    salary_parts.append(f"{sal_max:,}")
                salary = "–".join(salary_parts)
                tags = [str(t) for t in (item.get("parentCategories") or item.get("categories") or []) if t][:5]
                employment = str(item.get("employmentType") or "").strip()
                seniority = str(item.get("seniority") or "").strip()
                for extra in (employment, seniority):
                    if extra and extra not in tags:
                        tags.append(extra)
                results.append(
                    JobOpportunity(
                        job_id=_make_id("himalayas", company, title, job_url),
                        title=title,
                        company=company,
                        location=location,
                        work_mode="Remote",
                        source=self.name,
                        ats_type="Himalayas API",
                        apply_url=job_url,
                        source_links={self.name: job_url},
                        published_at=_epoch_to_date(item.get("pubDate")),
                        salary=salary,
                        tags=tags[:6],
                        brief_note=build_extractive_tldr(jd),
                        full_description=jd,
                    )
                )
        if any_ok:
            self._mark_ok(len(results))
        return results


class GreenhouseAdapter(PortalAdapter):
    """Official Greenhouse public board JSON API for configured company boards."""

    name = "Greenhouse"
    is_official_api = True
    DEFAULT_BOARDS = (
        # India-first / heavy India hiring
        "groww", "razorpay", "freshworks", "browserstack", "zepto",
        "meesho", "moengage", "innovaccer", "postman",
        # Global / open-to-India tech companies
        "hackerrank", "turing", "gitlab", "canonical",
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
    """Official Lever public postings JSON API for configured company tokens (empty by default)."""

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
        results: list[JobOpportunity] = []
        failures: list[str] = []
        for company_slug in self.companies:
            if client.is_cancelled():
                break
            url = f"https://api.lever.co/v0/postings/{quote_plus(company_slug)}?mode=json"
            res = client.get(url, bypass_cache=bypass_cache)
            if res.status_code != 200:
                failures.append(f"{company_slug}: {res.error or f'HTTP {res.status_code}'}")
                continue
            try:
                payload = json.loads(res.text)
            except Exception:
                failures.append(f"{company_slug}: bad JSON")
                continue
            if not isinstance(payload, list):
                continue
            company = str(company_slug).replace("-", " ").replace("_", " ").title()
            for item in payload:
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
                results.append(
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
        if failures and len(failures) == len(self.companies):
            self._mark_unhealthy("all companies failed")
        else:
            self._mark_ok(len(results))
        return results


class LinkedInIndiaAdapter(PortalAdapter):
    """Best-effort LinkedIn India public guest listing adapter with health reporting."""

    name = "LinkedIn"
    is_official_api = False

    # Minimum gap between successive requests to linkedin.com (seconds).
    # LinkedIn's guest API triggers HTTP 429 when multiple requests arrive within
    # the same second from the same IP — which happens when the ThreadPoolExecutor
    # fires all 9 location queries simultaneously. Serializing with a small delay
    # prevents the block entirely and is still fast (9 × 1.2s = ~11s total).
    _LI_REQUEST_GAP = 1.2

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        # Only apply the inter-request delay when making real network calls.
        # When rate_limit_seconds == 0 (MockTransport in tests) we skip the sleep
        # so the test suite doesn't hang.
        throttle = self._LI_REQUEST_GAP if client.rate_limit_seconds > 0 else 0.0

        results: list[JobOpportunity] = []
        seen: set[str] = set()
        primary = queries[0] if queries else "Software Engineer"
        broad = queries[1] if len(queries) > 1 else primary
        any_success = False
        last_err = ""
        consecutive_429s = 0

        for loc in locations[:10]:
            if client.is_cancelled():
                break
            # Back off harder if we hit repeated 429s — LinkedIn is throttling us
            if throttle > 0 and consecutive_429s >= 2:
                say(f"LinkedIn: rate-limited, pausing {consecutive_429s * 2}s…")
                if not client.sleep(consecutive_429s * 2):
                    break

            ok, n, err = self._query_location(client, primary, loc, days, seen, results, bypass_cache)
            if ok:
                any_success = True
                consecutive_429s = 0
            else:
                if err:
                    last_err = err
                if "429" in str(err):
                    consecutive_429s += 1
                    say(f"LinkedIn ({loc}): rate-limited (skipping)")
                    if consecutive_429s >= 3:
                        break
                    continue

            if ok and n < 3 and broad.lower() != primary.lower():
                if throttle > 0 and not client.sleep(throttle):
                    break
                ok2, n2, err2 = self._query_location(client, broad, loc, days, seen, results, bypass_cache)
                if ok2:
                    n += n2
                elif err2:
                    last_err = err2
            say(f"LinkedIn ({loc}): {n} listings")
            # Throttle between location-level requests to stay under LinkedIn's rate limit
            if throttle > 0 and not client.sleep(throttle):
                break

        if not any_success and last_err:
            self._mark_unhealthy(last_err)
        else:
            self._mark_ok(len(results))
        return results

    def _query_location(
        self,
        client: CachedHttpClient,
        keyword: str,
        loc: str,
        days: int | None,
        seen: set[str],
        out: list[JobOpportunity],
        bypass_cache: bool,
    ) -> tuple[bool, int, str]:
        base_tpr = f"&f_TPR=r{int(days) * 86400}" if days else ""
        base_url = (
            "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
            f"?keywords={quote_plus(keyword)}&location={quote_plus(loc)}"
        )
        added = 0
        any_ok = False
        last_err = ""

        # Fetch up to 3 pages (start=0, 25, 50 → up to 75 results per location/keyword)
        for start in (0, 25, 50):
            if client.is_cancelled():
                break
            url = f"{base_url}&start={start}{base_tpr}"
            res = client.get(url, bypass_cache=bypass_cache)
            if res.status_code != 200 or not res.text.strip():
                last_err = res.error or f"HTTP {res.status_code}"
                break  # LinkedIn rate-limits aggressively; stop on first failure

            try:
                doc = lhtml.fromstring(res.text)
            except Exception as exc:
                last_err = f"Parse {type(exc).__name__}"
                break
            any_ok = True

            page_cards = doc.xpath("//div[contains(@class, 'base-search-card')]")
            if not page_cards:
                break  # No more results for this location/keyword

            for card in page_cards:
                urn = card.get("data-entity-urn") or ""
                li_id = urn.split(":")[-1].strip() if ":" in urn else ""
                if li_id and li_id in seen:
                    continue
                title = _txt(card.xpath(".//h3[contains(@class,'base-search-card__title')]"))
                company = _txt(card.xpath(".//h4[contains(@class,'base-search-card__subtitle')]"))
                location = _txt(card.xpath(".//span[contains(@class,'job-search-card__location')]"))
                link = (card.xpath(".//a[contains(@class,'base-card__full-link')]/@href") or [""])[0].split("?")[0]
                dates = card.xpath(".//time/@datetime")
                if not title or not link or classify_indian_region(location) is None:
                    continue
                if li_id:
                    seen.add(li_id)
                remote = "remote" in f"{location} {title}".lower()
                out.append(
                    JobOpportunity(
                        job_id=f"li_india_{li_id}" if li_id else _make_id("li_india", company, title, link),
                        title=title,
                        company=company or "Confidential",
                        location=location,
                        work_mode="Remote" if remote else "On-site / Hybrid",
                        source=self.name,
                        ats_type="LinkedIn",
                        apply_url=link,
                        source_links={self.name: link},
                        published_at=str(dates[0])[:10] if dates else "",
                        tags=[],
                        brief_note=f"{title} at {company} ({location}). {PLACEHOLDER_MARK} for details.",
                        full_description=f"{title} at {company} ({location}). {PLACEHOLDER_MARK} for details.",
                    )
                )
                added += 1

        return any_ok, added, last_err

    def hydrate(self, job: JobOpportunity, client: CachedHttpClient) -> bool:
        li_id = job.job_id.removeprefix("li_india_")
        if not li_id.isdigit():
            return _hydrate_generic_html(client, job)
        res = client.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{li_id}")
        if res.status_code != 200 or not res.text.strip():
            return False
        try:
            doc = lhtml.fromstring(res.text)
        except Exception:
            return False
        nodes = doc.xpath("//div[contains(@class,'show-more-less-html__markup')]")
        if nodes:
            jd = clean_html_to_readable_text(lhtml.tostring(nodes[0], encoding="unicode"))
            if len(jd) >= 60:
                job.full_description = jd
                job.brief_note = build_extractive_tldr(jd)
        for c in doc.xpath("//span[contains(@class,'description__job-criteria-text')]")[:4]:
            val = c.text_content().strip()
            if val and val not in job.tags:
                job.tags.append(val)
        return not needs_full_jd(job)


class InternshalaAdapter(PortalAdapter):
    """Best-effort Internshala jobs adapter."""

    name = "Internshala"
    is_official_api = False

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        results: list[JobOpportunity] = []
        seen: set[str] = set()
        urls: list[str] = []
        for q in queries[:2]:
            kw = _slug(q)
            if scope == SCOPE_ALL or not cities:
                urls.append(f"https://internshala.com/jobs/{kw}-jobs/")
            for c in cities[:8]:
                urls.append(f"https://internshala.com/jobs/{kw}-jobs-in-{_slug(c)}/")

        any_ok = False
        last_err = ""
        for url in urls[:10]:
            if client.is_cancelled():
                break
            res = client.get(url, bypass_cache=bypass_cache)
            if res.status_code != 200:
                last_err = res.error or f"HTTP {res.status_code}"
                continue
            any_ok = True
            html_text = res.text.split("No more results found", 1)[0]
            try:
                doc = lhtml.fromstring(html_text)
            except Exception:
                continue
            for card in doc.xpath("//div[contains(@class,'individual_internship') and @data-href]"):
                href = (card.get("data-href") or "").strip()
                if not href or href in seen:
                    continue
                seen.add(href)
                title = _txt(card.xpath(".//a[@id='job_title']"))
                company = _txt(card.xpath(".//p[contains(@class,'company-name')]"))
                locs = [_txt([a]) for a in card.xpath(".//p[contains(@class,'locations')]//a")]
                location = ", ".join(name for name in locs if name) or ""
                wfh = "work from home" in card.text_content().lower() or not location
                if wfh and not location:
                    location = "India (Work from home)"
                elif location and "india" not in location.lower() and classify_indian_region(location) is None:
                    location = f"{location}, India"
                salary = _txt(card.xpath(".//div[contains(@class,'row-1-item')]//span[contains(@class,'desktop')]"))
                exp = _txt(card.xpath(".//i[contains(@class,'ic-16-briefcase')]/following-sibling::span"))
                about = _txt(card.xpath(".//div[contains(@class,'about_job')]//div[contains(@class,'text')]"))
                skills = [_txt([s]) for s in card.xpath(".//div[contains(@class,'job_skill')]")]
                if href.startswith(("http://", "https://")):
                    full_url = href
                elif href.startswith("//"):
                    full_url = f"https:{href}"
                else:
                    full_url = f"https://internshala.com{'' if href.startswith('/') else '/'}{href}"
                results.append(
                    JobOpportunity(
                        job_id=f"internshala_{_make_id('x', href)[2:]}",
                        title=title or "Job",
                        company=company or "Unknown",
                        location=location,
                        work_mode="Remote" if wfh else "On-site / Hybrid",
                        source=self.name,
                        ats_type="Internshala",
                        apply_url=full_url,
                        source_links={self.name: full_url},
                        published_at=parse_relative_date(card.text_content()),
                        salary=salary,
                        tags=[s for s in skills if s][:6] + ([f"Exp: {exp}"] if exp else []),
                        brief_note=about or f"{title} at {company}. {PLACEHOLDER_MARK}.",
                        full_description=about or f"{title} at {company}. {PLACEHOLDER_MARK}.",
                    )
                )

        if not any_ok and last_err:
            self._mark_unhealthy(last_err)
        else:
            self._mark_ok(len(results))
        return results


class FreshersworldAdapter(PortalAdapter):
    """Best-effort Freshersworld India jobs adapter."""

    name = "Freshersworld"
    is_official_api = False

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        results: list[JobOpportunity] = []
        seen: set[str] = set()
        urls: list[str] = []
        for q in queries[:2]:
            kw = _slug(q)
            if scope == SCOPE_ALL or not cities:
                urls.append(f"https://www.freshersworld.com/jobs/jobsearch/{kw}-jobs")
            for c in cities[:8]:
                urls.append(f"https://www.freshersworld.com/jobs/jobsearch/{kw}-jobs-in-{_slug(c)}")

        any_ok = False
        last_err = ""
        for url in urls[:10]:
            if client.is_cancelled():
                break
            res = client.get(url, bypass_cache=bypass_cache)
            if res.status_code != 200:
                last_err = res.error or f"HTTP {res.status_code}"
                continue
            any_ok = True
            try:
                doc = lhtml.fromstring(res.text)
            except Exception:
                continue
            for card in doc.xpath("//div[contains(@class,'job-container') and @job_id]"):
                job_url = card.get("job_display_url") or ""
                jid = card.get("job_id") or ""
                if not job_url or jid in seen:
                    continue
                seen.add(jid)
                raw_title = _txt(card.xpath(".//span[contains(@class,'seo_title')]/text()"))
                title = re.split(r"\s+Job Opening", raw_title)[0].strip() or raw_title
                company = _txt(card.xpath(".//h3[contains(@class,'company-name')]"))
                location = _txt(card.xpath(".//span[contains(@class,'job-location')]//a"))
                if location and classify_indian_region(location) is None:
                    location = f"{location}, India"
                exp = _txt(card.xpath(".//span[contains(@class,'experience')]"))
                quals = [
                    _txt([q])
                    for q in card.xpath(".//div[contains(@class,'qualification-block')]//span[contains(@class,'qualifications')]")
                ]
                salary = quals[0] if quals and re.search(r"\d", quals[0]) else ""
                text_blob = card.text_content()
                brief = f"{title} at {company}, {location}. Experience: {exp or 'n/a'}. {PLACEHOLDER_MARK}."
                results.append(
                    JobOpportunity(
                        job_id=f"freshersworld_{jid}",
                        title=title,
                        company=company or "Unknown",
                        location=location,
                        work_mode="Remote" if "work from home" in text_blob.lower() else "On-site / Hybrid",
                        source=self.name,
                        ats_type="Freshersworld",
                        apply_url=job_url,
                        source_links={self.name: job_url},
                        published_at=parse_relative_date(text_blob),
                        salary=salary,
                        tags=[f"Exp: {exp}"] if exp else [],
                        brief_note=brief,
                        full_description=brief,
                    )
                )

        if not any_ok and last_err:
            self._mark_unhealthy(last_err)
        else:
            self._mark_ok(len(results))
        return results


# ============================================================================
# New Free Official API Adapters (zero-cost, zero-registration except Adzuna)
# ============================================================================

class RemoteOKAdapter(PortalAdapter):
    """Official Remote OK public JSON API — large remote board, India-open roles.

    Docs: https://remoteok.com/api  No authentication required.
    """

    name = "Remote OK"
    is_official_api = True

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        url = "https://remoteok.com/api"
        res = client.get(url, bypass_cache=bypass_cache)
        if res.status_code != 200:
            self._mark_unhealthy(res.error or f"HTTP {res.status_code}")
            return []
        try:
            raw = json.loads(res.text)
        except Exception as exc:
            self._mark_unhealthy(f"JSON {type(exc).__name__}")
            return []

        # First element is a legal notice dict, skip it
        items = [item for item in raw if isinstance(item, dict) and item.get("id")]
        keywords = _keyword_tokens(queries)
        results: list[JobOpportunity] = []
        seen: set[str] = set()

        for item in items:
            job_url = str(item.get("url") or "").strip()
            if not job_url or job_url in seen:
                continue
            title = str(item.get("position") or "").strip()
            if not title:
                continue
            # Filter by keyword relevance (title or tags must touch the search terms)
            tags_text = " ".join(str(t) for t in (item.get("tags") or [])).lower()
            combined = f"{title} {tags_text}".lower()
            if not _matches_any_keyword(combined, keywords):
                continue
            seen.add(job_url)
            company = str(item.get("company") or "Unknown").strip()
            location = str(item.get("location") or "Worldwide Remote").strip() or "Worldwide Remote"
            jd = clean_html_to_readable_text(str(item.get("description") or ""))
            salary = str(item.get("salary_min") or "")
            if salary and item.get("salary_max"):
                salary = f"${salary}–${item['salary_max']}"
            tags = [str(t) for t in (item.get("tags") or []) if t][:6]
            published = str(item.get("date") or "")[:10]
            results.append(
                JobOpportunity(
                    job_id=_make_id("remoteok", company, title, job_url),
                    title=title,
                    company=company,
                    location=location,
                    work_mode="Remote",
                    source=self.name,
                    ats_type="Remote OK API",
                    apply_url=job_url,
                    source_links={self.name: job_url},
                    published_at=published,
                    salary=salary,
                    tags=tags,
                    brief_note=build_extractive_tldr(jd) if jd else f"{title} at {company}. Remote.",
                    full_description=jd or f"{title} at {company}. Remote role.",
                )
            )
        self._mark_ok(len(results))
        return results


class WeWorkRemotelyAdapter(PortalAdapter):
    """We Work Remotely RSS feed — large remote board, no auth needed.

    Feed: https://weworkremotely.com/remote-jobs.rss
    """

    name = "We Work Remotely"
    is_official_api = True

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        url = "https://weworkremotely.com/remote-jobs.rss"
        res = client.get(url, bypass_cache=bypass_cache)
        if res.status_code != 200:
            self._mark_unhealthy(res.error or f"HTTP {res.status_code}")
            return []

        keywords = _keyword_tokens(queries)
        results: list[JobOpportunity] = []
        seen: set[str] = set()

        # Parse RSS with regex — avoids adding an xml dependency
        items_raw = re.findall(r"<item>(.*?)</item>", res.text, re.S | re.I)
        for raw_item in items_raw:
            def _tag(name: str) -> str:
                m = re.search(rf"<{name}[^>]*><!\[CDATA\[(.*?)\]\]></{name}>", raw_item, re.S | re.I)
                if m:
                    return m.group(1).strip()
                m2 = re.search(rf"<{name}[^>]*>(.*?)</{name}>", raw_item, re.S | re.I)
                return m2.group(1).strip() if m2 else ""

            title = _tag("title")
            job_url = _tag("link")
            company = _tag("company") or _tag("dc:creator")
            jd_raw = _tag("description")

            if not title or not job_url or job_url in seen:
                continue

            # WWR titles are often "Company: Job Title" — split/strip the company prefix
            if ":" in title:
                prefix, rest = title.split(":", 1)
                if prefix.strip() and rest.strip():
                    if not company:
                        company = prefix.strip()
                        title = rest.strip()
                    elif prefix.strip().lower() == company.strip().lower():
                        title = rest.strip()

            combined = title.lower()
            if not _matches_any_keyword(combined, keywords):
                continue
            seen.add(job_url)

            jd = clean_html_to_readable_text(html_unescape(jd_raw))
            pub_date = _rss_date_to_iso(_tag("pubDate"))
            region_raw = _tag("region") or "Worldwide Remote"

            results.append(
                JobOpportunity(
                    job_id=_make_id("wwr", company, title, job_url),
                    title=title,
                    company=company or "Unknown",
                    location=region_raw,
                    work_mode="Remote",
                    source=self.name,
                    ats_type="WeWorkRemotely RSS",
                    apply_url=job_url,
                    source_links={self.name: job_url},
                    published_at=pub_date,
                    tags=[],
                    brief_note=build_extractive_tldr(jd) if jd else f"{title} at {company}.",
                    full_description=jd or f"{title} at {company}. Remote role.",
                )
            )
        self._mark_ok(len(results))
        return results


class AdzunaAdapter(PortalAdapter):
    """Adzuna India official free API — 1000 calls/day free tier.

    Register at https://developer.adzuna.com to get app_id and app_key.
    Set adzuna_app_id and adzuna_app_key in config.toml [portals] section.
    Docs: https://api.adzuna.com/v1/api/jobs/in/search/1
    """

    name = "Adzuna"
    is_official_api = True

    def __init__(self, app_id: str = "", app_key: str = "") -> None:
        super().__init__()
        self.app_id = app_id.strip()
        self.app_key = app_key.strip()

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        if not self.app_id or not self.app_key:
            self._healthy = True
            self._health_detail = "not configured (add adzuna_app_id + adzuna_app_key to config.toml)"
            return []

        results: list[JobOpportunity] = []
        seen: set[str] = set()
        any_ok = False
        country = "us" if worldwide_remote else "in"  # Adzuna country code
        currency = "$" if worldwide_remote else "₹"
        default_location = "United States" if worldwide_remote else "India"

        for q in queries[:2]:
            if client.is_cancelled():
                break
            where_part = cities[0] if (not worldwide_remote and cities) else ""
            url = (
                f"https://api.adzuna.com/v1/api/jobs/{country}/search/1"
                f"?app_id={quote_plus(self.app_id)}&app_key={quote_plus(self.app_key)}"
                f"&what={quote_plus(q)}&results_per_page=50&content-type=application/json"
            )
            if where_part:
                url += f"&where={quote_plus(where_part)}"
            cache_key = f"adzuna://{country}/search?q={quote_plus(q)}&where={quote_plus(where_part)}"
            res = client.get(
                url,
                bypass_cache=bypass_cache,
                cache_key=cache_key,
                redact=(self.app_id, self.app_key, quote_plus(self.app_id), quote_plus(self.app_key)),
            )
            if res.status_code != 200:
                if not any_ok:
                    self._mark_unhealthy(res.error or f"HTTP {res.status_code}")
                break
            try:
                payload = json.loads(res.text)
            except Exception as exc:
                if not any_ok:
                    self._mark_unhealthy(f"JSON {type(exc).__name__}")
                break
            any_ok = True

            for item in payload.get("results") or []:
                job_url = str(item.get("redirect_url") or "").strip()
                if not job_url or job_url in seen:
                    continue
                title = str(item.get("title") or "").strip()
                if not title:
                    continue
                seen.add(job_url)
                company_obj = item.get("company") or {}
                company = str(company_obj.get("display_name") or "Unknown").strip()
                loc_obj = item.get("location") or {}
                location = str(loc_obj.get("display_name") or default_location).strip()
                jd = clean_html_to_readable_text(str(item.get("description") or ""))
                smin = _safe_int(item.get("salary_min"))
                smax = _safe_int(item.get("salary_max"))
                salary = ""
                if smin is not None and smax is not None:
                    salary = f"{currency}{smin:,}–{currency}{smax:,}"
                elif smin is not None:
                    salary = f"{currency}{smin:,}+"
                cat_obj = item.get("category") or {}
                tags = [str(cat_obj.get("label") or "")][:1]
                results.append(
                    JobOpportunity(
                        job_id=_make_id("adzuna", company, title, job_url),
                        title=title,
                        company=company,
                        location=location,
                        work_mode="Remote" if "remote" in f"{title} {jd}".lower() else "On-site / Hybrid",
                        source=self.name,
                        ats_type="Adzuna API",
                        apply_url=job_url,
                        source_links={self.name: job_url},
                        published_at=str(item.get("created") or "")[:10],
                        salary=salary,
                        tags=[t for t in tags if t],
                        brief_note=build_extractive_tldr(jd) if jd else f"{title} at {company}.",
                        full_description=jd or f"{title} at {company}.",
                    )
                )
        if any_ok:
            self._mark_ok(len(results))
        return results


class AshbyAdapter(PortalAdapter):
    """Official Ashby public job board API for configured company slugs.

    No authentication required. Used by many India-funded / global startups.
    Docs: https://developers.ashbyhq.com/docs/job-board-api
    """

    name = "Ashby"
    is_official_api = True
    DEFAULT_COMPANIES = (
        # India-funded / heavy India hiring
        "setu", "khatabook", "zepto-2", "slice", "cred", "darwinbox",
        "sprinklr", "postman", "moengage", "browserstack",
        # Global startups open to India
        "retool", "linear", "vercel", "dbt-labs", "supabase",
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
    """Official Workable public board JSON API for configured company slugs.

    No authentication required. Used by many India-recruiting startups.
    Docs: https://workable.com/api (public boards endpoint)
    """

    name = "Workable"
    is_official_api = True
    DEFAULT_COMPANIES = (
        # Companies known to hire in India via Workable
        "swiggy", "dunzo", "razorpay", "chargebee", "freshworks",
        "clari", "hasura", "leadsquared", "niyo", "smallcase",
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
            url = f"https://apply.workable.com/api/v3/accounts/{quote_plus(slug)}/jobs"
            res = client.get(url, bypass_cache=bypass_cache)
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
                city = str(item.get("city") or "").strip()
                country = str(item.get("country") or "").strip()
                location = ", ".join(p for p in [city, country] if p) or "India"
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
                        published_at=_epoch_to_date(item.get("published_on") or item.get("created_at")),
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


class JoobleAdapter(PortalAdapter):
    """Jooble free POST API — broad India onsite + remote aggregation.

    Register FREE at https://jooble.org/api/about to get your API key.
    Set jooble_api_key in config.toml [portals] section.
    Docs: https://jooble.org/api/  Request body: {"keywords": "...", "location": "..."}
    """

    name = "Jooble"
    is_official_api = True

    def __init__(self, api_key: str = "") -> None:
        super().__init__()
        self.api_key = api_key.strip()

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
        if not self.api_key:
            self._healthy = True
            self._health_detail = "not configured (add jooble_api_key to config.toml)"
            return []

        results: list[JobOpportunity] = []
        seen_urls: set[str] = set()
        search_locations = ["India"] if worldwide_remote else (cities[:3] or ["India"])

        for q in queries[:2]:
            for loc in search_locations[:3]:
                if client.is_cancelled():
                    break
                body = json.dumps({"keywords": q, "location": loc})
                url = f"https://jooble.org/api/{self.api_key}"
                # Jooble uses POST — cache by stable key and redact the API key from logs/errors
                cache_key = f"jooble://search?q={quote_plus(q)}&loc={quote_plus(loc)}"
                res = client.post(
                    url,
                    body=body,
                    headers={"Content-Type": "application/json"},
                    cache_key=cache_key,
                    bypass_cache=bypass_cache,
                    redact=self.api_key,
                )
                if res.status_code != 200 or not res.text:
                    self._mark_unhealthy(res.error or f"HTTP {res.status_code}")
                    return results

                try:
                    payload = json.loads(res.text)
                except Exception:
                    continue

                for item in payload.get("jobs") or []:
                    job_url = str(item.get("link") or "").strip()
                    title = str(item.get("title") or "").strip()
                    if not title or not job_url or job_url in seen_urls:
                        continue
                    seen_urls.add(job_url)
                    company = str(item.get("company") or "Unknown").strip()
                    location = str(item.get("location") or loc).strip()
                    if (
                        not worldwide_remote
                        and classify_indian_region(location) is None
                        and "india" not in location.lower()
                    ):
                        location = f"{location}, India"
                    jd = clean_html_to_readable_text(str(item.get("snippet") or ""))
                    salary = str(item.get("salary") or "").strip()
                    pub_raw = str(item.get("updated") or "").strip()
                    is_remote = "remote" in f"{title} {jd}".lower()
                    results.append(
                        JobOpportunity(
                            job_id=_make_id("jooble", company, title, job_url),
                            title=title,
                            company=company,
                            location=location,
                            work_mode="Remote" if is_remote else "On-site / Hybrid",
                            source=self.name,
                            ats_type="Jooble API",
                            apply_url=job_url,
                            source_links={self.name: job_url},
                            published_at=pub_raw[:10],
                            salary=salary,
                            tags=[],
                            brief_note=build_extractive_tldr(jd) if len(jd) > 60 else f"{title} at {company}.",
                            full_description=jd or f"{title} at {company}.",
                        )
                    )
        self._mark_ok(len(results))
        return results


class SmartRecruitersAdapter(PortalAdapter):
    """Official SmartRecruiters public postings API for configured company slugs.

    No authentication required. Endpoint:
      GET https://api.smartrecruiters.com/v1/companies/{slug}/postings
    Used by many global + India-hiring companies.
    """

    name = "SmartRecruiters"
    is_official_api = True
    DEFAULT_COMPANIES = (
        # India-hiring / global companies known to use SmartRecruiters
        "mphasis", "wipro", "hcltech", "hexaware", "ltimindtree",
        "persistent", "coforge", "infoedge", "makemytrip", "swiggy",
        # Global remote-first companies
        "contentful", "typeform", "algolia", "squarespace", "1password",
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
            url = f"https://api.smartrecruiters.com/v1/companies/{quote_plus(slug)}/postings"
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
                loc_obj = item.get("location") if isinstance(item.get("location"), dict) else {}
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


def _hydrate_generic_html(client: CachedHttpClient, job: JobOpportunity) -> bool:
    res = client.get(job.apply_url)
    if res.status_code != 200 or not res.text:
        return False
    text = res.text
    jd = ""
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', text, re.S | re.I):
        try:
            data = json.loads(block)
        except Exception:
            continue
        for obj in data if isinstance(data, list) else [data]:
            if isinstance(obj, dict) and obj.get("@type") == "JobPosting" and obj.get("description"):
                jd = clean_html_to_readable_text(str(obj["description"]))
                break
        if jd:
            break
    if len(jd) < 200:
        try:
            doc = lhtml.fromstring(text)
        except Exception:
            return False
        for xp in (
            "//div[contains(@class,'internship_details')]",
            "//div[contains(@class,'detail_view')]",
            "//div[contains(@class,'job-description')]",
            "//div[contains(@class,'job_description')]",
            "//div[contains(@class,'jobdesc')]",
            "//div[contains(@class,'job-detail')]",
            "//div[@id='job-description']",
        ):
            nodes = doc.xpath(xp)
            if nodes:
                cand = clean_html_to_readable_text(lhtml.tostring(nodes[0], encoding="unicode"))
                if len(cand) > len(jd):
                    jd = cand
            if len(jd) >= 400:
                break
    if len(jd) >= 120:
        job.full_description = jd[:12000]
        job.brief_note = build_extractive_tldr(jd)
        return True
    return False


# ============================================================================
# Orchestrator Service
# ============================================================================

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
            # ── Zero-auth official APIs ─────────────────────────────────────
            RemotiveAdapter(),
            JobicyAdapter(),
            ArbeitnowAdapter(),
            HimalayasAdapter(),           # now queries UTC+05:30 + worldwide passes
            RemoteOKAdapter(),
            WeWorkRemotelyAdapter(),
            # ── Zero-auth ATS direct boards ─────────────────────────────────
            GreenhouseAdapter(boards=tuple(self.config.greenhouse_boards)),
            AshbyAdapter(companies=tuple(self.config.ashby_companies)),
            WorkableAdapter(companies=tuple(self.config.workable_companies)),
            SmartRecruitersAdapter(companies=tuple(self.config.smartrecruiters_companies)),
        ]
        if self.config.lever_companies:
            adapters.append(LeverAdapter(companies=tuple(self.config.lever_companies)))
        # ── Key-required APIs (gracefully skip when not configured) ──────────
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
        """Human-readable portal health strip for UI status bar (e.g., 'Remotive: OK (4) · LinkedIn: unavailable')."""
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
            active_adapters = list(self.adapters)  # run every adapter every time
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

            # Filter by worldwide remote mode OR India region scope + posted date before deduplication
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

            # Hydrate full JDs for the top 12 candidates in parallel and re-score with complete JD text
            to_hydrate = [j for j in jobs if needs_full_jd(j)][:12]
            if to_hydrate and not self.last_was_cancelled:
                total = len(to_hydrate)
                say(f"Loading full JDs for {total} job(s) in parallel…")
                with ThreadPoolExecutor(max_workers=min(4, total)) as pool:
                    futures = {pool.submit(self.fetch_full_jd_if_needed, j): j for j in to_hydrate}
                    for done, fut in enumerate(as_completed(futures), start=1):
                        job = futures[fut]
                        try:
                            fut.result()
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
        # Avoid double-hammering linkedin.com pages when the LinkedIn guest API already failed/429'd
        if "linkedin.com" in (job.apply_url or "").lower():
            return job
        try:
            _hydrate_generic_html(self.http, job)
        except Exception as exc:
            self._logger.warning("Generic hydration failed for %s: %s", job.job_id, exc)
        return job

    @staticmethod
    def _build_search_terms(plan: SearchQueryPlan, profile: CandidateProfile) -> list[str]:
        from job_pilot.job_search import normalize_skill_list  # local import to avoid cycles

        terms: list[str] = []
        # Expanded synonym map covering the full spectrum of common Indian tech roles
        role_synonyms: dict[str, list[str]] = {
            # Backend / Python
            "backend": ["Backend Developer", "Python Developer", "API Engineer"],
            "python": ["Python Developer", "Python Backend Engineer", "Software Engineer"],
            # Frontend / Web
            "full stack": ["Full Stack Developer", "Software Engineer"],
            "frontend": ["Frontend Developer", "React Developer", "UI Engineer"],
            "react": ["React Developer", "Frontend Engineer", "UI Developer"],
            "angular": ["Angular Developer", "Frontend Engineer"],
            "vue": ["Vue.js Developer", "Frontend Developer"],
            # Data & Analytics
            "data scien": ["Data Scientist", "ML Engineer", "AI Engineer"],
            "data engineer": ["Data Engineer", "Big Data Engineer", "ETL Developer"],
            "data analyst": ["Data Analyst", "Business Analyst", "Analytics Engineer"],
            # AI / ML
            "machine learn": ["Machine Learning Engineer", "AI Engineer", "Data Scientist"],
            "mlops": ["MLOps Engineer", "ML Platform Engineer", "Data Engineer"],
            "llm": ["LLM Engineer", "Generative AI Engineer", "AI Engineer"],
            "genai": ["Generative AI Engineer", "LLM Engineer", "AI Engineer"],
            "nlp": ["NLP Engineer", "ML Engineer", "Data Scientist"],
            # DevOps / Cloud / SRE
            "devops": ["DevOps Engineer", "Cloud Engineer", "SRE"],
            "sre": ["Site Reliability Engineer", "DevOps Engineer", "Cloud Engineer"],
            "cloud": ["Cloud Engineer", "AWS Engineer", "DevOps Engineer"],
            "aws": ["AWS Cloud Engineer", "DevOps Engineer", "Cloud Architect"],
            "azure": ["Azure Cloud Engineer", "DevOps Engineer", "Cloud Engineer"],
            "kubernetes": ["DevOps Engineer", "Platform Engineer", "Cloud Engineer"],
            # QA / Testing
            "qa": ["QA Automation Engineer", "Software Tester", "SDET"],
            "sdet": ["SDET", "QA Automation Engineer", "Test Engineer"],
            "automation test": ["Automation Test Engineer", "QA Engineer"],
            # Mobile
            "android": ["Android Developer", "Kotlin Developer", "Mobile Developer"],
            "ios": ["iOS Developer", "Swift Developer", "Mobile Developer"],
            "flutter": ["Flutter Developer", "Mobile Developer", "Dart Developer"],
            "react native": ["React Native Developer", "Mobile Developer"],
            # Systems / Embedded
            "embedded": ["Embedded Software Engineer", "Firmware Engineer", "IoT Developer"],
            "firmware": ["Firmware Engineer", "Embedded Developer"],
            # Databases
            "data": ["Data Analyst", "Data Engineer", "Python Developer"],
            # Product / Design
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
                break  # Only expand the first matching synonym group per role

        # Build skill-pair query from normalized skills (fix: use canonical names, not raw tokens)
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
