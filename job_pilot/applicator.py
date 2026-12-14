"""Human-approved application launcher: opens the job portal in the default browser (no automation)."""

from __future__ import annotations

import webbrowser
from dataclasses import dataclass
from pathlib import Path

from job_pilot.models import CandidateProfile, JobOpportunity


@dataclass
class ApplicationLaunchResult:
    success: bool
    mode_used: str
    message: str


def build_clipboard_apply_kit(profile: CandidateProfile, job: JobOpportunity) -> str:
    """Contact details + resume path for quick copy/paste on the portal."""
    lines = [
        f"Name: {profile.full_name}",
        f"Email: {profile.email}",
        f"Phone: {profile.phone}",
        f"Location: {profile.location}",
    ]
    if profile.linkedin_url:
        lines.append(f"LinkedIn: {profile.linkedin_url}")
    if profile.portfolio_url:
        lines.append(f"Portfolio/GitHub: {profile.portfolio_url}")
    if profile.resume_path:
        lines.append(f"Resume File: {profile.resume_path}")
    return "\n".join(lines)


def copy_text_to_clipboard(text: str) -> bool:
    try:
        import pyperclip

        pyperclip.copy(text)
        return True
    except Exception:
        return False


class ApprovedApplicationExecutor:
    """Opens the job's apply page in the user's default browser after explicit approval."""

    def open_portal(
        self, job: JobOpportunity, profile: CandidateProfile, copy_kit: bool = False
    ) -> ApplicationLaunchResult:
        if not job.apply_url:
            return ApplicationLaunchResult(False, "None", "This job has no application link.")
        copied = copy_text_to_clipboard(build_clipboard_apply_kit(profile, job)) if copy_kit else False
        webbrowser.open(job.apply_url)
        resume_hint = ""
        if profile.resume_path and Path(profile.resume_path).exists():
            resume_hint = f" Resume: {profile.resume_path}"
        clip = " Contact details copied to clipboard." if copied else ""
        return ApplicationLaunchResult(
            True,
            "Opened Portal",
            f"Opened {job.title} @ {job.company} on {job.source}.{clip}{resume_hint}",
        )
