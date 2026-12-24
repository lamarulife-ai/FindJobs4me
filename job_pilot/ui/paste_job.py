"""'Check a Job' window: paste any posting to see warning signs and resume fit."""

from __future__ import annotations

import hashlib

import customtkinter as ctk

from job_pilot.models import JobOpportunity
from job_pilot.scam_check import check_posting
from job_pilot.scoring import score_job
from job_pilot.ui import theme as T


def analyze(text: str, profile, config=None) -> tuple[str, JobOpportunity | None]:
    """Return the report and, when a resume or skills are loaded, the scored job."""
    warnings = check_posting(text)
    lines = ["IS IT SAFE?"]
    if warnings:
        lines += [f"• {w}" for w in warnings]
        lines.append("Verify on the company's official website. If you lost money, call 1930 or visit cybercrime.gov.in.")
    else:
        lines.append("No common warning signs found. This does not prove the job is genuine.")

    lines += ["", "DO I FIT?"]
    if not profile.skills:
        lines.append("Upload your resume or add your skills first.")
        return "\n".join(lines), None

    title = next(line.strip() for line in text.splitlines() if line.strip())[:100]
    job = JobOpportunity(
        job_id="pasted_" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:14],
        title=title,
        company="Pasted job",
        location="India",
        work_mode="Remote" if "remote" in text.lower() else "On-site / Hybrid",
        source="Pasted",
        ats_type="Pasted",
        apply_url="",
        full_description=text,
    )
    score_job(job, profile, config=config)
    lines.append(f"Match score: {job.match_score}/100 (a rough guide; location is not checked)")
    lines.append("Skills you have: " + (", ".join(job.matched_skills) or "none detected"))
    lines.append("Skills to check: " + (", ".join(job.missing_skills) or "none detected"))
    return "\n".join(lines), job


class PasteJobModal(ctk.CTkToplevel):
    def __init__(self, app) -> None:
        super().__init__(app)
        self.app = app
        self.job: JobOpportunity | None = None
        self.title("Check a Job")
        self.geometry("720x640")
        self.configure(fg_color=T.BG_CANVAS)
        self.transient(app)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure((1, 3), weight=1)

        ctk.CTkLabel(self, text="Paste the job post (first line = job title)", text_color=T.TEXT_PRIMARY).grid(
            row=0, column=0, sticky="w", padx=16, pady=(14, 4)
        )
        self.input = ctk.CTkTextbox(self, wrap="word", fg_color=T.BG_INPUT, text_color=T.TEXT_PRIMARY)
        self.input.grid(row=1, column=0, sticky="nsew", padx=16)
        ctk.CTkButton(self, text="Check this job", command=self.run_check).grid(row=2, column=0, padx=16, pady=10)
        self.output = ctk.CTkTextbox(self, wrap="word", fg_color=T.BG_INPUT, text_color=T.TEXT_PRIMARY)
        self.output.grid(row=3, column=0, sticky="nsew", padx=16)
        self.output.configure(state="disabled")
        self.tailor_btn = ctk.CTkButton(self, text="Tailor my resume", state="disabled", command=self._tailor)
        self.tailor_btn.grid(row=4, column=0, padx=16, pady=12)

    def run_check(self) -> None:
        text = self.input.get("1.0", "end").strip()
        if not text:
            return
        report, self.job = analyze(text, self.app._sync_profile_from_sidebar(), self.app.config)
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("1.0", report)
        self.output.configure(state="disabled")
        self.tailor_btn.configure(state="normal" if self.job else "disabled")

    def _tailor(self) -> None:
        if self.job:
            self.app._open_tailor_modal(self.job)
