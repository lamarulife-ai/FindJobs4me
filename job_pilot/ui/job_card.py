"""JobCard component displaying explainable score breakdown, safety badge, multi-portal links, and tracker actions."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import customtkinter as ctk

from job_pilot.applicator import open_path_in_os, safe_open_url
from job_pilot.config import AppConfig
from job_pilot.models import TRACKED_APPLICATION_STATUSES, JobOpportunity
from job_pilot.scam_check import check_posting
from job_pilot.scoring import format_score_breakdown
from job_pilot.ui import theme as T


class JobCard(ctk.CTkFrame):
    """High-contrast editorial job card displaying explainable score breakdown, multi-portal links, JD brief, and actions."""

    def __init__(
        self,
        master,
        job: JobOpportunity,
        on_view_full: Callable[[JobOpportunity], None],
        on_approve_apply: Callable[[JobOpportunity], None],
        on_skip: Callable[[JobOpportunity], None],
        on_requeue: Callable[[JobOpportunity], None] | None = None,
        on_tailor_resume: Callable[[JobOpportunity], None] | None = None,
        on_update_tracking: Callable[[JobOpportunity, str, str, str], None] | None = None,
        on_toggle_bookmark: Callable[[JobOpportunity], None] | None = None,
        on_outreach: Callable[[JobOpportunity, str], None] | None = None,
        config: AppConfig | None = None,
    ) -> None:
        super().__init__(
            master,
            fg_color=T.BG_CARD,
            corner_radius=T.RADIUS_LG,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        self.job = job
        self.grid_columnconfigure(0, weight=1)

        # --- Row 0: Match Badge + NEW + Safety Warning + Meta Pills ---
        top_row = ctk.CTkFrame(self, fg_color="transparent")
        top_row.grid(row=0, column=0, sticky="ew", padx=20, pady=(14, 4))
        top_row.grid_columnconfigure(1, weight=1)

        left_badges = ctk.CTkFrame(top_row, fg_color="transparent")
        left_badges.grid(row=0, column=0, sticky="w")

        m_bg, m_fg = T.match_badge_colors(job.match_score)
        ctk.CTkLabel(
            left_badges,
            text=f" {job.match_score}% MATCH ",
            fg_color=m_bg,
            text_color=m_fg,
            corner_radius=T.RADIUS_SM,
            font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
            padx=8,
            pady=3,
        ).pack(side="left", padx=(0, 6))

        if on_toggle_bookmark is not None:
            is_bm = bool(job.is_bookmarked)
            ctk.CTkButton(
                left_badges,
                text="★ Saved" if is_bm else "☆ Save",
                width=68,
                height=24,
                corner_radius=6,
                fg_color=T.BADGE_MID_BG if is_bm else T.BTN_GHOST_BG,
                hover_color=T.BTN_SECONDARY_HOVER,
                border_width=1,
                border_color=T.BADGE_MID_FG if is_bm else T.BORDER_SUBTLE,
                text_color=T.BADGE_MID_FG if is_bm else T.TEXT_MUTED,
                font=ctk.CTkFont(T.FONT_UI, 10, "bold"),
                command=lambda: on_toggle_bookmark(job),
            ).pack(side="left", padx=(0, 6))

        if job.is_new and job.status == "queued":
            self._make_pill(left_badges, "NEW", T.BADGE_INFO_BG, T.BADGE_INFO_FG).pack(side="left", padx=(0, 6))

        safety_warnings = check_posting(job.full_description)
        if safety_warnings:
            self._make_pill(
                left_badges,
                f"CHECK SAFETY ({len(safety_warnings)})",
                T.BADGE_SKIPPED_BG,
                T.BADGE_SKIPPED_FG,
            ).pack(side="left", padx=(0, 6))

        pills_frame = ctk.CTkFrame(top_row, fg_color="transparent")
        pills_frame.grid(row=0, column=2, padx=(10, 0), sticky="e")

        if job.category == "IT":
            self._make_pill(pills_frame, "IT", T.BADGE_HIGH_BG, T.BADGE_HIGH_FG).pack(side="left", padx=(0, 6))
        else:
            self._make_pill(pills_frame, "NON-IT", T.BADGE_MID_BG, T.BADGE_MID_FG).pack(side="left", padx=(0, 6))
        self._make_pill(pills_frame, job.work_mode.upper(), T.BADGE_INFO_BG, T.BADGE_INFO_FG).pack(
            side="left", padx=(0, 6)
        )
        self._make_pill(pills_frame, job.source, T.BG_SURFACE_ALT, T.TEXT_SECONDARY).pack(
            side="left", padx=(0, 6)
        )
        if job.status in TRACKED_APPLICATION_STATUSES:
            st_bg = T.BADGE_SKIPPED_BG if job.status in ("rejected", "withdrawn") else T.BADGE_APPLIED_BG
            st_fg = T.BADGE_SKIPPED_FG if job.status in ("rejected", "withdrawn") else T.BADGE_APPLIED_FG
            self._make_pill(pills_frame, job.status.upper(), st_bg, st_fg).pack(side="left")
        elif job.status == "skipped":
            self._make_pill(pills_frame, "SKIPPED", T.BADGE_SKIPPED_BG, T.BADGE_SKIPPED_FG).pack(side="left")

        # --- Row 1: Full-Width Wrapped Job Title ---
        ctk.CTkLabel(
            self,
            text=job.title,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 17, "bold"),
            anchor="w",
            justify="left",
            wraplength=860,
        ).grid(row=1, column=0, sticky="ew", padx=20, pady=(2, 2))

        # --- Row 2: Company • Location • Salary • Date ---
        meta_parts = [job.company, job.location]
        if job.salary:
            meta_parts.append(job.salary)
        if job.published_at:
            meta_parts.append(f"Posted {job.published_at}")
        if job.tailored_resume_path:
            meta_parts.append(f"Tailored: {Path(job.tailored_resume_path).name}")
        if job.follow_up_date:
            meta_parts.append(f"Follow-up: {job.follow_up_date}")

        ctk.CTkLabel(
            self,
            text="  •  ".join(meta_parts),
            text_color=T.TEXT_MUTED,
            font=ctk.CTkFont(T.FONT_UI, 12),
            anchor="w",
        ).grid(row=2, column=0, sticky="ew", padx=20, pady=(0, 4))

        # --- Row 3: Explainable Score Breakdown Pill Strip ---
        breakdown_wrap = ctk.CTkFrame(
            self,
            fg_color=T.BG_SUBTLE_PILL,
            corner_radius=T.RADIUS_SM,
        )
        breakdown_wrap.grid(row=3, column=0, sticky="ew", padx=20, pady=(2, 10))
        breakdown_text = format_score_breakdown(job, config=config)
        ctk.CTkLabel(
            breakdown_wrap,
            text=breakdown_text,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_MONO, 11),
            anchor="w",
        ).pack(fill="x", padx=12, pady=5)

        # --- Row 4: Needle 2 Brief JD Note Box ---
        brief_box = ctk.CTkFrame(
            self,
            fg_color=T.BG_SURFACE_ALT,
            corner_radius=T.RADIUS_MD,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        brief_box.grid(row=4, column=0, sticky="ew", padx=20, pady=(0, 10))
        brief_box.grid_columnconfigure(0, weight=1)

        header_tag = "NEEDLE 2 JD BRIEF"
        if job.needle_highlights:
            header_tag += "   |   " + "   •   ".join(job.needle_highlights)

        ctk.CTkLabel(
            brief_box,
            text=header_tag,
            text_color=T.BADGE_INFO_FG,
            font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
            anchor="w",
            justify="left",
            wraplength=820,
        ).grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))

        brief_text = job.brief_note or "Click 'View Full JD' to inspect complete role responsibilities and requirements."
        ctk.CTkLabel(
            brief_box,
            text=brief_text,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 13),
            anchor="w",
            justify="left",
            wraplength=820,
        ).grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 10))

        # --- Row 5 (optional): Multi-portal source links ---
        next_row = 5
        if len(job.source_links) > 1:
            links_bar = ctk.CTkFrame(self, fg_color="transparent")
            links_bar.grid(row=next_row, column=0, sticky="ew", padx=20, pady=(0, 8))
            ctk.CTkLabel(
                links_bar,
                text="Also listed on:",
                text_color=T.TEXT_MUTED,
                font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
            ).pack(side="left", padx=(0, 8))
            for src_name, src_url in job.source_links.items():
                ctk.CTkButton(
                    links_bar,
                    text=src_name,
                    width=92,
                    height=24,
                    corner_radius=6,
                    fg_color=T.BTN_GHOST_BG,
                    hover_color=T.BTN_SECONDARY_HOVER,
                    border_width=1,
                    border_color=T.BORDER_DEFAULT,
                    text_color=T.BADGE_INFO_FG,
                    font=ctk.CTkFont(T.FONT_UI, 11),
                    command=lambda u=src_url: safe_open_url(u),
                ).pack(side="left", padx=(0, 6))
            next_row += 1

        # --- Row 5 (optional): Application Tracker Controls ---
        if job.status in TRACKED_APPLICATION_STATUSES and on_update_tracking is not None:
            tracker_bar = ctk.CTkFrame(
                self,
                fg_color=T.BG_SURFACE_ALT,
                corner_radius=T.RADIUS_SM,
                border_width=1,
                border_color=T.BORDER_SUBTLE,
            )
            tracker_bar.grid(row=next_row, column=0, sticky="ew", padx=20, pady=(0, 10))
            ctk.CTkLabel(
                tracker_bar, text="Stage:", text_color=T.TEXT_MUTED, font=ctk.CTkFont(T.FONT_UI, 11, "bold")
            ).pack(side="left", padx=(10, 6), pady=6)

            note_ent = ctk.CTkEntry(
                tracker_bar,
                height=28,
                placeholder_text="Add interview/recruiter note…",
                fg_color=T.BG_INPUT,
                border_color=T.BORDER_DEFAULT,
                text_color=T.TEXT_PRIMARY,
                font=ctk.CTkFont(T.FONT_UI, 11),
            )
            if job.notes:
                note_ent.insert(0, job.notes)

            stage_menu = ctk.CTkOptionMenu(
                tracker_bar,
                values=list(TRACKED_APPLICATION_STATUSES),
                width=126,
                height=28,
                fg_color=T.BTN_SECONDARY_BG,
                button_color=T.BTN_SECONDARY_BORDER,
                dropdown_fg_color=T.BG_SURFACE,
                dropdown_hover_color=T.BTN_SECONDARY_HOVER,
                dropdown_text_color=T.TEXT_PRIMARY,
                text_color=T.TEXT_PRIMARY,
                font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
                command=lambda new_st: on_update_tracking(job, new_st, note_ent.get().strip(), job.follow_up_date),
            )
            stage_menu.set(job.status)
            stage_menu.pack(side="left", padx=(0, 10), pady=6)
            note_ent.pack(side="left", fill="x", expand=True, padx=(0, 8), pady=6)

            ctk.CTkButton(
                tracker_bar,
                text="Save Note",
                width=82,
                height=28,
                corner_radius=6,
                fg_color=T.BTN_SECONDARY_BG,
                hover_color=T.BTN_SECONDARY_HOVER,
                text_color=T.TEXT_PRIMARY,
                font=ctk.CTkFont(T.FONT_UI, 11),
                command=lambda: on_update_tracking(job, stage_menu.get(), note_ent.get().strip(), job.follow_up_date),
            ).pack(side="left", padx=(0, 6), pady=6)

            ctk.CTkButton(
                tracker_bar,
                text="+7d Follow-Up",
                width=98,
                height=28,
                corner_radius=6,
                fg_color=T.BTN_GHOST_BG,
                hover_color=T.BTN_SECONDARY_HOVER,
                border_width=1,
                border_color=T.BORDER_DEFAULT,
                text_color=T.BADGE_MID_FG,
                font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
                command=lambda: on_update_tracking(
                    job,
                    stage_menu.get(),
                    note_ent.get().strip(),
                    (date.today() + timedelta(days=7)).isoformat(),
                ),
            ).pack(side="left", padx=(0, 6), pady=6)

            if job.follow_up_date:
                ctk.CTkButton(
                    tracker_bar,
                    text="Clear Date",
                    width=76,
                    height=28,
                    corner_radius=6,
                    fg_color=T.BTN_GHOST_BG,
                    hover_color=T.BTN_GHOST_HOVER,
                    border_width=1,
                    border_color=T.BORDER_SUBTLE,
                    text_color=T.TEXT_MUTED,
                    font=ctk.CTkFont(T.FONT_UI, 11),
                    command=lambda: on_update_tracking(
                        job,
                        stage_menu.get(),
                        note_ent.get().strip(),
                        "",
                    ),
                ).pack(side="left", padx=(0, 6), pady=6)

            if job.tailored_resume_path and Path(job.tailored_resume_path).exists():
                ctk.CTkButton(
                    tracker_bar,
                    text="Open Resume",
                    width=94,
                    height=28,
                    corner_radius=6,
                    fg_color=T.BTN_SECONDARY_BG,
                    hover_color=T.BTN_SECONDARY_HOVER,
                    border_width=1,
                    border_color=T.BTN_SECONDARY_BORDER,
                    text_color=T.BADGE_HIGH_FG,
                    font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
                    command=lambda p=job.tailored_resume_path: open_path_in_os(p),
                ).pack(side="left", padx=(0, 10), pady=6)
            next_row += 1

        # --- Final Row: Matched Skills + Action Buttons ---
        bottom_row = ctk.CTkFrame(self, fg_color="transparent")
        bottom_row.grid(row=next_row, column=0, sticky="ew", padx=20, pady=(0, 16))
        bottom_row.grid_columnconfigure(0, weight=1)

        skills_text_parts: list[str] = []
        if job.matched_skills:
            skills_text_parts.append("Matched: " + ", ".join(job.matched_skills[:6]))
        if not skills_text_parts and job.tags:
            skills_text_parts.append("Tags: " + ", ".join(job.tags[:5]))

        ctk.CTkLabel(
            bottom_row,
            text="   |   ".join(skills_text_parts) if skills_text_parts else "Direct portal listing",
            text_color=T.TEXT_MUTED,
            font=ctk.CTkFont(T.FONT_UI, 12),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=(0, 12))

        actions = ctk.CTkFrame(bottom_row, fg_color="transparent")
        actions.grid(row=0, column=1, sticky="e")

        if job.status != "queued" and on_requeue is not None:
            ctk.CTkButton(
                actions,
                text="Move to Queue",
                width=112,
                height=34,
                corner_radius=T.RADIUS_MD,
                fg_color=T.BTN_GHOST_BG,
                hover_color=T.BTN_SECONDARY_HOVER,
                border_width=1,
                border_color=T.BTN_GHOST_BORDER,
                text_color=T.TEXT_SECONDARY,
                font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
                command=lambda: on_requeue(job),
            ).pack(side="left", padx=(0, 8))

        if job.status != "skipped":
            ctk.CTkButton(
                actions,
                text="Skip",
                width=74,
                height=34,
                corner_radius=T.RADIUS_MD,
                fg_color=T.BTN_GHOST_BG,
                hover_color=T.BTN_GHOST_HOVER,
                border_width=1,
                border_color=T.BTN_GHOST_BORDER,
                text_color=T.BTN_GHOST_TEXT,
                font=ctk.CTkFont(T.FONT_UI, 12),
                command=lambda: on_skip(job),
            ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            actions,
            text="View Full JD",
            width=112,
            height=34,
            corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_SECONDARY_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_SECONDARY_BORDER,
            text_color=T.BTN_SECONDARY_TEXT,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            command=lambda: on_view_full(job),
        ).pack(side="left", padx=(0, 8))

        if on_outreach is not None:
            msg_tab = "Follow-Up Email" if job.status in TRACKED_APPLICATION_STATUSES else "Cover Note"
            msg_lbl = "Follow-Up" if job.status in TRACKED_APPLICATION_STATUSES else "Cover Note"
            ctk.CTkButton(
                actions,
                text=msg_lbl,
                width=88,
                height=34,
                corner_radius=T.RADIUS_MD,
                fg_color=T.BTN_GHOST_BG,
                hover_color=T.BTN_SECONDARY_HOVER,
                border_width=1,
                border_color=T.BTN_SECONDARY_BORDER,
                text_color=T.BADGE_INFO_FG,
                font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
                command=lambda t=msg_tab: on_outreach(job, t),
            ).pack(side="left", padx=(0, 8))

        if on_tailor_resume is not None:
            ctk.CTkButton(
                actions,
                text="Tailor Resume",
                width=118,
                height=34,
                corner_radius=T.RADIUS_MD,
                fg_color=T.BTN_SECONDARY_BG,
                hover_color=T.BTN_SECONDARY_HOVER,
                border_width=1,
                border_color=T.BTN_SECONDARY_BORDER,
                text_color=T.BADGE_HIGH_FG,
                font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
                command=lambda: on_tailor_resume(job),
            ).pack(side="left", padx=(0, 8))

        apply_label = "Open Again" if job.status in TRACKED_APPLICATION_STATUSES else "Apply (Open Portal)"
        ctk.CTkButton(
            actions,
            text=apply_label,
            width=152,
            height=34,
            corner_radius=T.RADIUS_MD,
            fg_color=T.CTA_PRIMARY_BG,
            hover_color=T.CTA_PRIMARY_HOVER,
            text_color=T.CTA_PRIMARY_TEXT,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            command=lambda: on_approve_apply(job),
        ).pack(side="left")

    @staticmethod
    def _make_pill(
        parent,
        text: str,
        bg: str | tuple[str, str],
        fg: str | tuple[str, str],
    ) -> ctk.CTkLabel:
        return ctk.CTkLabel(
            parent,
            text=f" {text} ",
            fg_color=bg,
            text_color=fg,
            corner_radius=6,
            font=ctk.CTkFont(T.FONT_UI, 10, "bold"),
            padx=6,
            pady=2,
        )
