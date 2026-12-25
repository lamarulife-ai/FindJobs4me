"""Best-effort India public job board adapters (LinkedIn guest listings, Internshala, Freshersworld)."""

from __future__ import annotations

import re
from urllib.parse import quote_plus

from lxml import html as lhtml

from job_pilot.http_cache import CachedHttpClient
from job_pilot.job_search import build_extractive_tldr, clean_html_to_readable_text
from job_pilot.models import JobOpportunity
from job_pilot.portals.base import (
    PLACEHOLDER_MARK,
    PortalAdapter,
    _hydrate_generic_html,
    _make_id,
    _slug,
    _txt,
    needs_full_jd,
)
from job_pilot.regions import SCOPE_ALL, classify_indian_region
from job_pilot.relevance import parse_relative_date


class LinkedInIndiaAdapter(PortalAdapter):
    """Best-effort LinkedIn India public guest listing adapter with health reporting."""

    name = "LinkedIn"
    is_official_api = False
    _LI_REQUEST_GAP = 1.2

    def search(
        self, queries, locations, cities, scope, days, client, say, bypass_cache=False, worldwide_remote=False
    ) -> list[JobOpportunity]:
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

        for start in (0, 25, 50):
            if client.is_cancelled():
                break
            url = f"{base_url}&start={start}{base_tpr}"
            res = client.get(url, bypass_cache=bypass_cache)
            if res.status_code != 200 or not res.text.strip():
                last_err = res.error or f"HTTP {res.status_code}"
                break

            try:
                doc = lhtml.fromstring(res.text)
            except Exception as exc:
                last_err = f"Parse {type(exc).__name__}"
                break
            any_ok = True

            page_cards = doc.xpath("//div[contains(@class, 'base-search-card')]")
            if not page_cards:
                break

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
