"""Guarded resume tailor modal with honest gap report, before/after diff, and PDF/DOCX export."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import customtkinter as ctk

from job_pilot.applicator import open_path_in_os
from job_pilot.models import CandidateProfile, JobOpportunity
from job_pilot.resume_tailor import ResumeTailorService
from job_pilot.ui import theme as T


class TailorResumeModal(ctk.CTkToplevel):
    """Guarded resume tailor modal with Gap Report, Before/After Diff, strict grounding check, and PDF/DOCX export."""

    def __init__(
        self,
        master,
        job: JobOpportunity,
        profile: CandidateProfile,
        tailor_service: ResumeTailorService,
        on_exported: Callable[[JobOpportunity, Path], None] | None = None,
    ) -> None:
        super().__init__(master)
        self.job = job
        self.profile = profile
        self.tailor = tailor_service
        self._on_exported = on_exported

        self.title(f"Tailor Resume — {job.title} @ {job.company}")
        self.geometry("800x730")
        self.minsize(680, 580)
        self.configure(fg_color=T.BG_CANVAS)
        self.transient(master)
        T.apply_window_icon(self)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.lift()
        self.focus_set()

        self._plan = self.tailor.build_plan(profile, job)
        self._last_exported_path: Path | None = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        hdr = ctk.CTkFrame(self, fg_color=T.BG_SIDEBAR, corner_radius=0)
        hdr.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(
            hdr,
            text=f"GUARDED RESUME TAILOR: {job.title} @ {job.company}",
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 16, "bold"),
            anchor="w",
        ).pack(fill="x", padx=24, pady=(16, 2))
        ctk.CTkLabel(
            hdr,
            text="Strict Grounding Active: Reorders only skills verified in your source resume. Never invents keywords.",
            text_color=T.BADGE_HIGH_FG,
            font=ctk.CTkFont(T.FONT_UI, 12),
            anchor="w",
        ).pack(fill="x", padx=24, pady=(0, 14))

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        body.grid_columnconfigure(0, weight=1)

        # Honest Skill Gap Report
        ctk.CTkLabel(
            body,
            text="Honest Skill Gap Report (Not Auto-Inserted)",
            text_color=T.BADGE_MID_FG,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            anchor="w",
        ).pack(fill="x", padx=6, pady=(4, 2))
        gap_box = ctk.CTkTextbox(
            body, height=82, fg_color=T.BG_SURFACE_ALT, border_width=1, border_color=T.BORDER_SUBTLE,
            text_color=T.BADGE_MID_FG, font=ctk.CTkFont(T.FONT_UI, 12), wrap="word"
        )
        gap_box.insert("1.0", "\n".join(f"• {g}" for g in self._plan.gap_report))
        gap_box.configure(state="disabled")
        gap_box.pack(fill="x", padx=6, pady=(0, 10))

        # Before / After Diff Preview
        ctk.CTkLabel(
            body,
            text="Before / After Diff Preview",
            text_color=T.BADGE_INFO_FG,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            anchor="w",
        ).pack(fill="x", padx=6, pady=(4, 2))
        self.diff_box = ctk.CTkTextbox(
            body, height=130, fg_color=T.BG_SURFACE_ALT, border_width=1, border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_MONO, 11), wrap="word"
        )
        self.diff_box.insert("1.0", self._plan.before_after_diff)
        self.diff_box.configure(state="disabled")
        self.diff_box.pack(fill="x", padx=6, pady=(0, 10))

        ctk.CTkLabel(
            body, text="Target Headline", text_color=T.TEXT_MUTED, font=ctk.CTkFont(T.FONT_UI, 12, "bold"), anchor="w"
        ).pack(fill="x", padx=6, pady=(4, 2))
        self.headline_entry = ctk.CTkEntry(
            body, height=34, fg_color=T.BG_INPUT, border_color=T.BORDER_DEFAULT, text_color=T.TEXT_PRIMARY
        )
        self.headline_entry.insert(0, self._plan.headline)
        self.headline_entry.pack(fill="x", padx=6, pady=(0, 10))

        ctk.CTkLabel(
            body, text="Tailored Summary", text_color=T.TEXT_MUTED, font=ctk.CTkFont(T.FONT_UI, 12, "bold"), anchor="w"
        ).pack(fill="x", padx=6, pady=(4, 2))
        self.summary_box = ctk.CTkTextbox(
            body, height=74, fg_color=T.BG_INPUT, border_width=1, border_color=T.BORDER_DEFAULT,
            text_color=T.TEXT_PRIMARY, wrap="word"
        )
        self.summary_box.insert("1.0", self._plan.summary)
        self.summary_box.pack(fill="x", padx=6, pady=(0, 10))

        ctk.CTkLabel(
            body,
            text="Grounded Prioritized Skills (unverified additions are stripped on export)",
            text_color=T.BADGE_HIGH_FG,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            anchor="w",
        ).pack(fill="x", padx=6, pady=(4, 2))
        self.skills_entry = ctk.CTkEntry(
            body, height=34, fg_color=T.BG_INPUT, border_color=T.BORDER_DEFAULT, text_color=T.TEXT_PRIMARY
        )
        self.skills_entry.insert(0, ", ".join(self._plan.prioritized_skills))
        self.skills_entry.pack(fill="x", padx=6, pady=(0, 10))

        ctk.CTkLabel(
            body,
            text=f"Preserved Experience & Project Highlights ({len(self._plan.ranked_bullets)} lines)",
            text_color=T.TEXT_MUTED,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            anchor="w",
        ).pack(fill="x", padx=6, pady=(4, 2))
        bullets_box = ctk.CTkTextbox(
            body, height=130, fg_color=T.BG_SURFACE_ALT, border_width=1, border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_SECONDARY, wrap="word"
        )
        bullets_box.insert(
            "1.0",
            "\n".join(f"• {b}" for b in self._plan.ranked_bullets) or "No experience lines detected in uploaded resume.",
        )
        bullets_box.configure(state="disabled")
        bullets_box.pack(fill="x", padx=6, pady=(0, 8))

        footer = ctk.CTkFrame(self, fg_color=T.BG_SIDEBAR, corner_radius=0)
        footer.grid(row=2, column=0, sticky="ew")
        self.export_status = ctk.CTkLabel(
            footer, text="", text_color=T.BADGE_HIGH_FG, font=ctk.CTkFont(T.FONT_UI, 12), anchor="w"
        )
        self.export_status.pack(side="left", padx=20, pady=14)

        btns = ctk.CTkFrame(footer, fg_color="transparent")
        btns.pack(side="right", padx=20, pady=14)
        self.open_file_btn = ctk.CTkButton(
            btns, text="Open File", width=92, height=34, corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_GHOST_BG, hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1, border_color=T.BTN_SECONDARY_BORDER, text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 12), state="disabled",
            command=lambda: self._last_exported_path and open_path_in_os(self._last_exported_path),
        )
        self.open_file_btn.pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            btns, text="Open Folder", width=104, height=34, corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_GHOST_BG, hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1, border_color=T.BTN_SECONDARY_BORDER, text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 12),
            command=lambda: open_path_in_os(self.tailor.output_dir),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            btns, text="Export DOCX", width=112, height=34, corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_SECONDARY_BG, hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1, border_color=T.BTN_SECONDARY_BORDER, text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"), command=lambda: self._export("docx"),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            btns, text="Export PDF", width=116, height=34, corner_radius=T.RADIUS_MD,
            fg_color=T.CTA_PRIMARY_BG, hover_color=T.CTA_PRIMARY_HOVER, text_color=T.CTA_PRIMARY_TEXT,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"), command=lambda: self._export("pdf"),
        ).pack(side="left")

    def _export(self, fmt: str) -> None:
        self._plan.headline = self.headline_entry.get().strip() or self._plan.headline
        self._plan.summary = self.summary_box.get("1.0", "end").strip() or self._plan.summary
        self._plan.prioritized_skills = [s.strip() for s in self.skills_entry.get().split(",") if s.strip()]
        out = (
            self.tailor.export_pdf(self.profile, self.job, self._plan)
            if fmt == "pdf"
            else self.tailor.export_docx(self.profile, self.job, self._plan)
        )
        self._last_exported_path = out
        self.open_file_btn.configure(state="normal")
        self.skills_entry.delete(0, "end")
        self.skills_entry.insert(0, ", ".join(self._plan.prioritized_skills))
        guard_note = ""
        if self._plan.rejected_ungrounded_skills:
            guard_note = f" (Guardrail stripped unverified: {', '.join(self._plan.rejected_ungrounded_skills[:3])})"
        self.export_status.configure(text=f"Saved & linked: {out.name}{guard_note}")
        if self._on_exported:
            self._on_exported(self.job, out)
