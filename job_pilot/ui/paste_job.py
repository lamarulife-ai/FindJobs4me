"""'Check a Job' window: paste any posting to inspect scam warning signs, resume fit, save to queue, or tailor."""

from __future__ import annotations

import hashlib

import customtkinter as ctk

from job_pilot.job_search import build_extractive_tldr
from job_pilot.models import JobOpportunity
from job_pilot.scam_check import check_posting
from job_pilot.scoring import score_job
from job_pilot.ui import theme as T


def analyze(text: str, profile, config=None) -> tuple[str, JobOpportunity | None]:
    """Return the report and, when a resume or skills are loaded, the scored job."""
    cleaned = (text or "").strip()
    if not cleaned:
        return "Paste a job posting above to check for warning signs and resume fit.", None

    warnings = check_posting(cleaned)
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

    title = next((line.strip() for line in cleaned.splitlines() if line.strip()), "Pasted Job")[:100]
    job = JobOpportunity(
        job_id="pasted_" + hashlib.sha1(cleaned.encode("utf-8")).hexdigest()[:14],
        title=title,
        company="Pasted job",
        location="India",
        work_mode="Remote" if "remote" in cleaned.lower() else "On-site / Hybrid",
        source="Pasted",
        ats_type="Pasted",
        apply_url="",
        brief_note=build_extractive_tldr(cleaned),
        full_description=cleaned,
    )
    score_job(job, profile, config=config)
    lines.append(f"Match score: {job.match_score}/100 (a rough guide; location is not checked)")
    lines.append("Skills you have: " + (", ".join(job.matched_skills) or "none detected"))
    lines.append("Skills to check: " + (", ".join(job.missing_skills) or "none detected"))
    return "\n".join(lines), job


class PasteJobModal(ctk.CTkToplevel):
    """Theme-aligned Check a Job modal with scam verdict badge, clipboard paste, Save to Queue, and Tailor handoff."""

    def __init__(self, app) -> None:
        super().__init__(app)
        self.app = app
        self.job: JobOpportunity | None = None
        self.title("Check a Job — Scam Warning Signs & Resume Fit")
        self.geometry("760x680")
        self.minsize(620, 540)
        self.configure(fg_color=T.BG_CANVAS)
        self.transient(app)
        T.apply_window_icon(self)
        self.bind("<Escape>", lambda _e: self.destroy())

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        self.grid_rowconfigure(4, weight=1)

        # Header
        hdr = ctk.CTkFrame(
            self,
            fg_color=T.BG_SIDEBAR,
            corner_radius=0,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            hdr,
            text="CHECK A JOB POSTING (OFFLINE)",
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 15, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=20, pady=(14, 2))
        ctk.CTkLabel(
            hdr,
            text="Paste any job post (first line = job title) to flag common fake-job warning signs and estimate resume fit.",
            text_color=T.TEXT_MUTED,
            font=ctk.CTkFont(T.FONT_UI, 12),
            anchor="w",
        ).grid(row=1, column=0, sticky="w", padx=20, pady=(0, 12))

        # Input toolbar
        in_bar = ctk.CTkFrame(self, fg_color="transparent")
        in_bar.grid(row=1, column=0, sticky="ew", padx=20, pady=(12, 4))
        in_bar.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            in_bar,
            text="Job Post Text",
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            in_bar,
            text="Paste Clipboard",
            width=116,
            height=26,
            corner_radius=6,
            fg_color=T.BTN_SECONDARY_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_SECONDARY_BORDER,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 11),
            command=self._paste_clipboard,
        ).grid(row=0, column=1, padx=(0, 6))

        ctk.CTkButton(
            in_bar,
            text="Clear",
            width=60,
            height=26,
            corner_radius=6,
            fg_color=T.BTN_GHOST_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_MUTED,
            font=ctk.CTkFont(T.FONT_UI, 11),
            command=self._clear,
        ).grid(row=0, column=2)

        self.input = ctk.CTkTextbox(
            self,
            wrap="word",
            fg_color=T.BG_INPUT,
            border_width=1,
            border_color=T.BORDER_DEFAULT,
            text_color=T.TEXT_PRIMARY,
            corner_radius=T.RADIUS_MD,
            font=ctk.CTkFont(T.FONT_UI, 13),
        )
        self.input.grid(row=2, column=0, sticky="nsew", padx=20)

        # Action + verdict row
        mid_row = ctk.CTkFrame(self, fg_color="transparent")
        mid_row.grid(row=3, column=0, sticky="ew", padx=20, pady=10)
        mid_row.grid_columnconfigure(1, weight=1)

        ctk.CTkButton(
            mid_row,
            text="Check This Job",
            width=150,
            height=36,
            corner_radius=T.RADIUS_MD,
            fg_color=T.CTA_PRIMARY_BG,
            hover_color=T.CTA_PRIMARY_HOVER,
            text_color=T.CTA_PRIMARY_TEXT,
            font=ctk.CTkFont(T.FONT_UI, 13, "bold"),
            command=self.run_check,
        ).grid(row=0, column=0, sticky="w")

        self.verdict_badge = ctk.CTkLabel(
            mid_row,
            text="Waiting for job post…",
            fg_color=T.BG_SUBTLE_PILL,
            text_color=T.TEXT_MUTED,
            corner_radius=T.RADIUS_SM,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            padx=12,
            pady=6,
        )
        self.verdict_badge.grid(row=0, column=2, sticky="e")

        self.output = ctk.CTkTextbox(
            self,
            wrap="word",
            fg_color=T.BG_SURFACE_ALT,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_PRIMARY,
            corner_radius=T.RADIUS_MD,
            font=ctk.CTkFont(T.FONT_UI, 13),
        )
        self.output.grid(row=4, column=0, sticky="nsew", padx=20)
        self.output.configure(state="disabled")

        # Footer buttons
        footer = ctk.CTkFrame(
            self,
            fg_color=T.BG_SIDEBAR,
            corner_radius=0,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        footer.grid(row=5, column=0, sticky="ew", pady=(12, 0))

        ctk.CTkButton(
            footer,
            text="Close",
            width=80,
            height=34,
            corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_GHOST_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_GHOST_BORDER,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 12),
            command=self.destroy,
        ).pack(side="left", padx=20, pady=12)

        right_btns = ctk.CTkFrame(footer, fg_color="transparent")
        right_btns.pack(side="right", padx=20, pady=12)

        self.save_queue_btn = ctk.CTkButton(
            right_btns,
            text="Save to Job Queue",
            width=146,
            height=34,
            corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_SECONDARY_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_SECONDARY_BORDER,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            state="disabled",
            command=self._save_to_queue,
        )
        self.save_queue_btn.pack(side="left", padx=(0, 8))

        self.tailor_btn = ctk.CTkButton(
            right_btns,
            text="Tailor my resume",
            width=146,
            height=34,
            corner_radius=T.RADIUS_MD,
            fg_color=T.CTA_PRIMARY_BG,
            hover_color=T.CTA_PRIMARY_HOVER,
            text_color=T.CTA_PRIMARY_TEXT,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            state="disabled",
            command=self._tailor,
        )
        self.tailor_btn.pack(side="left")

        self.input.focus_set()

    def _paste_clipboard(self) -> None:
        try:
            text = self.clipboard_get()
        except Exception:
            text = ""
        if text:
            self.input.delete("1.0", "end")
            self.input.insert("1.0", text)
            self.run_check()

    def _clear(self) -> None:
        self.input.delete("1.0", "end")
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.configure(state="disabled")
        self.job = None
        self.verdict_badge.configure(
            text="Waiting for job post…", fg_color=T.BG_SUBTLE_PILL, text_color=T.TEXT_MUTED
        )
        self.tailor_btn.configure(state="disabled")
        self.save_queue_btn.configure(state="disabled")

    def run_check(self) -> None:
        text = self.input.get("1.0", "end").strip()
        if not text:
            return
        warnings = check_posting(text)
        report, self.job = analyze(text, self.app._sync_profile_from_sidebar(), getattr(self.app, "config", None))
        if warnings:
            self.verdict_badge.configure(
                text=f"⚠ {len(warnings)} Warning Sign(s) Found",
                fg_color=T.BADGE_SKIPPED_BG,
                text_color=T.BADGE_SKIPPED_FG,
            )
        else:
            self.verdict_badge.configure(
                text="No Common Warning Signs",
                fg_color=T.BADGE_HIGH_BG,
                text_color=T.BADGE_HIGH_FG,
            )
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("1.0", report)
        self.output.configure(state="disabled")
        has_job = self.job is not None
        self.tailor_btn.configure(state="normal" if has_job else "disabled")
        can_save = has_job and hasattr(self.app, "db") and hasattr(self.app, "_refresh_main_view")
        self.save_queue_btn.configure(state="normal" if can_save else "disabled")

    def _save_to_queue(self) -> None:
        if not self.job or not hasattr(self.app, "db"):
            return
        self.app.db.upsert_jobs([self.job])
        if hasattr(self.app, "_refresh_main_view"):
            self.app._refresh_main_view()
        if hasattr(self.app, "status_lbl"):
            self.app.status_lbl.configure(text=f"Saved pasted job '{self.job.title}' to Job Queue.")
        self.save_queue_btn.configure(text="Saved to Queue ✓", state="disabled")

    def _tailor(self) -> None:
        if self.job:
            self.app._open_tailor_modal(self.job)
