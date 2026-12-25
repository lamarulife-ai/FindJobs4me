"""Backward-compatible re-export facade for reusable CustomTkinter UI components."""

from __future__ import annotations

from job_pilot.ui.jd_modal import FullJDModal, PortalLinksModal
from job_pilot.ui.job_card import JobCard
from job_pilot.ui.profile_modal import ReviewProfileModal
from job_pilot.ui.tailor_modal import TailorResumeModal

__all__ = [
    "JobCard",
    "FullJDModal",
    "PortalLinksModal",
    "ReviewProfileModal",
    "TailorResumeModal",
]
