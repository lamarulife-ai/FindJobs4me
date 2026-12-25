"""Multi-portal India job discovery package with backward-compatible re-exports."""

from __future__ import annotations

from job_pilot.portals.ats_boards import (
    AshbyAdapter,
    GreenhouseAdapter,
    LeverAdapter,
    SmartRecruitersAdapter,
    WorkableAdapter,
)
from job_pilot.portals.base import (
    PLACEHOLDER_MARK,
    PortalAdapter,
    Progress,
    _best_api_tag,
    _epoch_to_date,
    _hydrate_generic_html,
    _keyword_tokens,
    _make_id,
    _matches_any_keyword,
    _mentions_india,
    _rss_date_to_iso,
    _run_boards_concurrently,
    _safe_int,
    _slug,
    _txt,
    needs_full_jd,
    portal_links,
)
from job_pilot.portals.dedup import canonical_dedup_key, deduplicate_jobs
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
from job_pilot.portals.service import WebJobSearchService

__all__ = [
    "PLACEHOLDER_MARK",
    "Progress",
    "PortalAdapter",
    "RemotiveAdapter",
    "JobicyAdapter",
    "ArbeitnowAdapter",
    "HimalayasAdapter",
    "RemoteOKAdapter",
    "WeWorkRemotelyAdapter",
    "AdzunaAdapter",
    "JoobleAdapter",
    "GreenhouseAdapter",
    "LeverAdapter",
    "AshbyAdapter",
    "WorkableAdapter",
    "SmartRecruitersAdapter",
    "LinkedInIndiaAdapter",
    "InternshalaAdapter",
    "FreshersworldAdapter",
    "WebJobSearchService",
    "canonical_dedup_key",
    "deduplicate_jobs",
    "needs_full_jd",
    "portal_links",
    "_best_api_tag",
    "_epoch_to_date",
    "_hydrate_generic_html",
    "_keyword_tokens",
    "_make_id",
    "_matches_any_keyword",
    "_mentions_india",
    "_rss_date_to_iso",
    "_run_boards_concurrently",
    "_safe_int",
    "_slug",
    "_txt",
]
