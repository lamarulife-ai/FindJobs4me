"""Base PortalAdapter contract, shared parsing helpers, concurrency runner, and generic HTML JD hydration."""

from __future__ import annotations

import hashlib
import json
import re
from abc import ABC, abstractmethod
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus

from lxml import html as lhtml

from job_pilot.http_cache import CachedHttpClient
from job_pilot.job_search import build_extractive_tldr, clean_html_to_readable_text
from job_pilot.models import JobOpportunity
from job_pilot.regions import classify_indian_region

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

_COUNTRY_NAMES = {
    "in": "India", "ind": "India", "us": "United States", "usa": "United States",
    "gb": "United Kingdom", "uk": "United Kingdom", "ca": "Canada", "au": "Australia",
    "de": "Germany", "sg": "Singapore", "ae": "United Arab Emirates",
}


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


def _best_api_tag(query: str) -> str:
    """Pick the most informative single-word tag from a role query for API calls.

    Strips seniority noise (Senior, Jr, Lead...) and returns the last remaining
    meaningful word so "Senior Python Backend Engineer" -> "engineer", not "senior".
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
    """Return True when a job still needs a secondary HTTP fetch for its full description."""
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


def _hydrate_generic_html(client: CachedHttpClient, job: JobOpportunity) -> bool:
    """Best-effort JSON-LD / common JD container hydration for scraped portal pages."""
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
