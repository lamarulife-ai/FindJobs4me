"""Official remote & aggregator job APIs (Remotive, Jobicy, Arbeitnow, Himalayas, Remote OK, WWR, Adzuna, Jooble)."""

from __future__ import annotations

import json
import re
from html import unescape as html_unescape
from urllib.parse import quote_plus

from job_pilot.job_search import build_extractive_tldr, clean_html_to_readable_text
from job_pilot.models import JobOpportunity
from job_pilot.portals.base import (
    PortalAdapter,
    _best_api_tag,
    _epoch_to_date,
    _keyword_tokens,
    _make_id,
    _matches_any_keyword,
    _mentions_india,
    _rss_date_to_iso,
    _safe_int,
)
from job_pilot.regions import classify_indian_region


class RemotiveAdapter(PortalAdapter):
    """Official Remotive public JSON API (India-eligible remote roles)."""

    name = "Remotive"
    is_official_api = True

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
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
        urls: list[str] = []
        if worldwide_remote:
            urls.append(f"https://himalayas.app/jobs/api?limit=50&search={search_kw}")
        else:
            urls.append(
                f"https://himalayas.app/jobs/api?limit=50&search={search_kw}"
                f"&timezone={quote_plus('UTC+05:30')}"
            )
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
                    loc_lower = location.lower()
                    if not ("worldwide" in loc_lower or "anywhere" in loc_lower or "apac" in loc_lower):
                        continue
                seen_urls.add(job_url)
                company = str(item.get("companyName") or "Unknown").strip()
                jd = clean_html_to_readable_text(str(item.get("description") or item.get("excerpt") or ""))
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


class RemoteOKAdapter(PortalAdapter):
    """Official Remote OK public JSON API — large remote board, India-open roles."""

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
    """We Work Remotely RSS feed — large remote board, no auth needed."""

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
    """Adzuna India official free API — 1000 calls/day free tier."""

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
        country = "us" if worldwide_remote else "in"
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


class JoobleAdapter(PortalAdapter):
    """Jooble free POST API — broad India onsite + remote aggregation."""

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
