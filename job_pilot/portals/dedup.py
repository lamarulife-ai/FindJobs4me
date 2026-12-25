"""Cross-portal job deduplication with Indian city alias & corporate suffix normalization."""

from __future__ import annotations

import hashlib
import re

from job_pilot.models import JobOpportunity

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
        combined_links = dict(existing.source_links)
        for src_name, url in (job.source_links or {job.source: job.apply_url}).items():
            if src_name and url and src_name not in combined_links:
                combined_links[src_name] = url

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
