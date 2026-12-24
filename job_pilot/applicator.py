"""Human-approved application launcher: opens the job portal in the default browser (no automation)."""

from __future__ import annotations

import os
import subprocess
import sys
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from job_pilot.models import CandidateProfile, JobOpportunity


@dataclass
class ApplicationLaunchResult:
    success: bool
    mode_used: str
    message: str


def is_safe_web_url(url: str) -> bool:
    """Only http/https URLs with a host may be opened from scraped job data."""
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        return False
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)


def safe_open_url(url: str) -> bool:
    """Open a URL in the default browser only when it is a safe http(s) link."""
    if not is_safe_web_url(url):
        return False
    try:
        return bool(webbrowser.open(url.strip()))
    except Exception:
        return False


def open_path_in_os(path: str | Path) -> bool:
    """Open an existing local file or directory with the OS default handler."""
    target = Path(path)
    if not target.exists():
        return False
    try:
        if sys.platform == "win32":
            os.startfile(str(target))  # type: ignore[attr-defined]
            return True
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
            return True
        subprocess.Popen(["xdg-open", str(target)])
        return True
    except Exception:
        return False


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
        raw_url = (job.apply_url or "").strip()
        if not raw_url:
            return ApplicationLaunchResult(False, "None", "This job has no application link.")
        if not is_safe_web_url(raw_url):
            return ApplicationLaunchResult(
                False, "Blocked", "This job's application link is not a safe http(s) URL."
            )
        copied = copy_text_to_clipboard(build_clipboard_apply_kit(profile, job)) if copy_kit else False
        webbrowser.open(raw_url)
        resume_hint = ""
        if profile.resume_path and Path(profile.resume_path).exists():
            resume_hint = f" Resume: {profile.resume_path}"
        clip = " Contact details copied to clipboard." if copied else ""
        return ApplicationLaunchResult(
            True,
            "Opened Portal",
            f"Opened {job.title} @ {job.company} on {job.source}.{clip}{resume_hint}",
        )
