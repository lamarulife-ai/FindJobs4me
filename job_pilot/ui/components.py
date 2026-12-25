"""Reusable CustomTkinter components: JobCard, FullJDModal, ReviewProfileModal, TailorResumeModal, and PortalLinksModal."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Callable

import customtkinter as ctk

from job_pilot.applicator import open_path_in_os, safe_open_url
from job_pilot.config import AppConfig
from job_pilot.models import TRACKED_APPLICATION_STATUSES, CandidateProfile, JobOpportunity
from job_pilot.regions import ALL_STATES, HOME_STATE_EQUAL
from job_pilot.resume_tailor import ResumeTailorService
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

        # --- Row 0: Match Badge + NEW + Safety Warning + Meta Pills (never clips title!) ---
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

        # --- Row 1: Full-Width Wrapped Job Title (zero horizontal clipping) ---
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

        # --- Row 5 (optional): Multi-portal source links when deduplicated across portals ---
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

        # --- Row 5 (optional): Rich Application Tracker Controls for Tracked Jobs ---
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
    def _make_pill(parent, text: str, bg: str, fg: str) -> ctk.CTkLabel:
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


class FullJDModal(ctk.CTkToplevel):
    """Distraction-free full Job Description reader with explainable score breakdown and Apply/Tailor/Skip controls."""

    def __init__(
        self,
        master,
        job: JobOpportunity,
        on_approve_apply: Callable[[JobOpportunity], None],
        on_skip: Callable[[JobOpportunity], None],
        on_tailor_resume: Callable[[JobOpportunity], None] | None = None,
        on_outreach: Callable[[JobOpportunity, str], None] | None = None,
        config: AppConfig | None = None,
    ) -> None:
        super().__init__(master)
        self.job = job
        self.title(f"{job.title} — {job.company} | Full Job Description")
        self.geometry("920x740")
        self.minsize(760, 560)
        self.configure(fg_color=T.BG_CANVAS)
        self.transient(master)
        T.apply_window_icon(self)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.lift()
        self.focus_set()

        self.grid_columnconfigure(0, weight=1)
        scam_warnings = check_posting(job.full_description)
        jd_row = 3 if scam_warnings else 2
        self.grid_rowconfigure(jd_row, weight=1)

        hdr = ctk.CTkFrame(
            self,
            fg_color=T.BG_SIDEBAR,
            corner_radius=0,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.grid_columnconfigure(0, weight=1)

        m_bg, m_fg = T.match_badge_colors(job.match_score)
        top_line = ctk.CTkFrame(hdr, fg_color="transparent")
        top_line.grid(row=0, column=0, sticky="ew", padx=24, pady=(18, 4))

        ctk.CTkLabel(
            top_line,
            text=f" {job.match_score}% MATCH ",
            fg_color=m_bg,
            text_color=m_fg,
            corner_radius=T.RADIUS_SM,
            font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
            padx=8,
            pady=3,
        ).pack(side="left", padx=(0, 12))

        ctk.CTkLabel(
            top_line,
            text=job.title,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 20, "bold"),
        ).pack(side="left")

        sub_parts = [job.company, job.location, job.work_mode, f"Source: {job.source}"]
        if job.salary:
            sub_parts.insert(3, f"Comp: {job.salary}")
        ctk.CTkLabel(
            hdr,
            text="  •  ".join(sub_parts),
            text_color=T.TEXT_MUTED,
            font=ctk.CTkFont(T.FONT_UI, 12),
            anchor="w",
        ).grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 4))

        ctk.CTkLabel(
            hdr,
            text=format_score_breakdown(job, config=config),
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_MONO, 11),
            anchor="w",
        ).grid(row=2, column=0, sticky="ew", padx=24, pady=(0, 14))

        # --- Skill Alignment Strip ---
        align_box = ctk.CTkFrame(
            self,
            fg_color=T.BG_CARD,
            corner_radius=T.RADIUS_MD,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        align_box.grid(row=1, column=0, sticky="ew", padx=24, pady=(14, 12))
        align_box.grid_columnconfigure((0, 1), weight=1)

        matched_txt = ", ".join(job.matched_skills) if job.matched_skills else "General profile match"
        must_miss = [s for s in job.missing_skills if s in job.must_have_skills]
        nice_miss = [s for s in job.missing_skills if s not in must_miss]
        gap_parts: list[str] = []
        if must_miss:
            gap_parts.append(f"Must-have gaps: {', '.join(must_miss)}")
        if nice_miss:
            gap_parts.append(f"Nice-to-have: {', '.join(nice_miss)}")
        missing_txt = "  |  ".join(gap_parts) if gap_parts else "None detected"

        ctk.CTkLabel(
            align_box,
            text=f"Matched Resume Skills:  {matched_txt}",
            text_color=T.BADGE_HIGH_FG,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            anchor="w",
            wraplength=410,
            justify="left",
        ).grid(row=0, column=0, sticky="ew", padx=16, pady=12)

        ctk.CTkLabel(
            align_box,
            text=missing_txt,
            text_color=T.BADGE_MID_FG if must_miss else T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 12),
            anchor="w",
            wraplength=410,
            justify="left",
        ).grid(row=0, column=1, sticky="ew", padx=16, pady=12)

        # --- Optional Scam Warning Strip (offline pattern check) ---
        if scam_warnings:
            warn_box = ctk.CTkFrame(
                self,
                fg_color=T.BADGE_SKIPPED_BG,
                corner_radius=T.RADIUS_MD,
                border_width=1,
                border_color=T.BADGE_SKIPPED_FG,
            )
            warn_box.grid(row=2, column=0, sticky="ew", padx=24, pady=(0, 10))
            ctk.CTkLabel(
                warn_box,
                text=(
                    "SAFETY WARNING SIGNS DETECTED:\n"
                    + "\n".join(f"  • {w}" for w in scam_warnings)
                    + "\nVerify on the company's official website. Never pay fees. India Cyber Crime Helpline: 1930 / cybercrime.gov.in"
                ),
                text_color=T.BADGE_SKIPPED_FG,
                font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
                anchor="w",
                justify="left",
                wraplength=820,
            ).pack(fill="x", padx=14, pady=10)

        # --- Full Formatted Job Description Body ---
        jd_box = ctk.CTkTextbox(
            self,
            fg_color=T.BG_SURFACE_ALT,
            text_color=T.TEXT_PRIMARY,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
            corner_radius=T.RADIUS_MD,
            font=ctk.CTkFont(T.FONT_UI, 13),
            wrap="word",
        )
        jd_box.grid(row=jd_row, column=0, sticky="nsew", padx=24, pady=(0, 16))

        full_body = ""
        if job.needle_highlights:
            full_body += "NEEDLE 2 STRUCTURED SNAPSHOT\n"
            for hl in job.needle_highlights:
                full_body += f"  • {hl}\n"
            full_body += "\n" + ("─" * 68) + "\n\n"
        full_body += job.full_description or job.brief_note or "No extended description provided by source."
        full_body += "\n\nPortal Links:\n"
        for src_name, src_url in (job.source_links or {job.source: job.apply_url}).items():
            full_body += f"  • {src_name}: {src_url}\n"

        jd_box.insert("1.0", full_body)
        jd_box.configure(state="disabled")

        # --- Sticky Action Footer ---
        footer = ctk.CTkFrame(
            self,
            fg_color=T.BG_SIDEBAR,
            corner_radius=0,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        footer.grid(row=jd_row + 1, column=0, sticky="ew")
        footer.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(
            footer,
            text="Open Job Page in Browser",
            width=190,
            height=36,
            corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_SECONDARY_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_SECONDARY_BORDER,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 12),
            command=lambda: safe_open_url(job.apply_url),
        ).grid(row=0, column=0, sticky="w", padx=24, pady=14)

        right_btns = ctk.CTkFrame(footer, fg_color="transparent")
        right_btns.grid(row=0, column=1, sticky="e", padx=24, pady=14)

        ctk.CTkButton(
            right_btns,
            text="Close",
            width=76,
            height=36,
            corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_GHOST_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_GHOST_BORDER,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 12),
            command=self.destroy,
        ).pack(side="left", padx=(0, 8))

        if on_outreach is not None:
            msg_tab = "Follow-Up Email" if job.status in TRACKED_APPLICATION_STATUSES else "Cover Note"
            msg_lbl = "Follow-Up" if job.status in TRACKED_APPLICATION_STATUSES else "Cover Note"
            ctk.CTkButton(
                right_btns,
                text=msg_lbl,
                width=96,
                height=36,
                corner_radius=T.RADIUS_MD,
                fg_color=T.BTN_GHOST_BG,
                hover_color=T.BTN_SECONDARY_HOVER,
                border_width=1,
                border_color=T.BTN_SECONDARY_BORDER,
                text_color=T.BADGE_INFO_FG,
                font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
                command=lambda t=msg_tab: on_outreach(job, t),
            ).pack(side="left", padx=(0, 8))

        if on_tailor_resume is not None:
            ctk.CTkButton(
                right_btns,
                text="Tailor Resume",
                width=124,
                height=36,
                corner_radius=T.RADIUS_MD,
                fg_color=T.BTN_SECONDARY_BG,
                hover_color=T.BTN_SECONDARY_HOVER,
                border_width=1,
                border_color=T.BTN_SECONDARY_BORDER,
                text_color=T.BADGE_HIGH_FG,
                font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
                command=self._handle_tailor,
            ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            right_btns,
            text="Skip Job",
            width=90,
            height=36,
            corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_GHOST_BG,
            hover_color=T.BTN_GHOST_HOVER,
            border_width=1,
            border_color=T.BTN_GHOST_BORDER,
            text_color=T.BTN_GHOST_TEXT,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            command=self._handle_skip,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            right_btns,
            text="Apply (Open Portal)",
            width=168,
            height=36,
            corner_radius=T.RADIUS_MD,
            fg_color=T.CTA_PRIMARY_BG,
            hover_color=T.CTA_PRIMARY_HOVER,
            text_color=T.CTA_PRIMARY_TEXT,
            font=ctk.CTkFont(T.FONT_UI, 13, "bold"),
            command=self._handle_apply,
        ).pack(side="left")

        self._on_apply = on_approve_apply
        self._on_skip = on_skip
        self._on_tailor = on_tailor_resume

    def _handle_skip(self) -> None:
        job = self.job
        self.destroy()
        self._on_skip(job)

    def _handle_apply(self) -> None:
        job = self.job
        self.destroy()
        self._on_apply(job)

    def _handle_tailor(self) -> None:
        job = self.job
        cb = self._on_tailor
        self.destroy()
        if cb:
            cb(job)


class ReviewProfileModal(ctk.CTkToplevel):
    """Human-in-the-loop Review Profile confirmation step before kicking off web job search."""

    def __init__(
        self,
        master,
        profile: CandidateProfile,
        engine_status: str,
        is_fallback: bool,
        on_confirm: Callable[[CandidateProfile, bool], None],
    ) -> None:
        super().__init__(master)
        self.profile = profile
        self._on_confirm = on_confirm

        self.title("Review Extracted Profile Before Searching")
        self.geometry("640x590")
        self.minsize(560, 520)
        self.configure(fg_color=T.BG_CANVAS)
        self.transient(master)
        T.apply_window_icon(self)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.lift()
        self.focus_set()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        hdr = ctk.CTkFrame(self, fg_color=T.BG_SIDEBAR, corner_radius=0)
        hdr.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(
            hdr,
            text="REVIEW EXTRACTED RESUME PROFILE",
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 16, "bold"),
            anchor="w",
        ).pack(fill="x", padx=24, pady=(16, 2))
        mode_fg = T.BADGE_MID_FG if is_fallback else T.BADGE_HIGH_FG
        ctk.CTkLabel(
            hdr,
            text=f"Extraction path: {engine_status} — Verify years of experience, role, home state, and skills.",
            text_color=mode_fg,
            font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
            anchor="w",
        ).pack(fill="x", padx=24, pady=(0, 14))

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        body.grid_columnconfigure(1, weight=1)

        def _row(idx: int, label: str, val: str) -> ctk.CTkEntry:
            ctk.CTkLabel(
                body, text=label, text_color=T.TEXT_MUTED, font=ctk.CTkFont(T.FONT_UI, 12, "bold")
            ).grid(row=idx, column=0, sticky="w", padx=8, pady=6)
            ent = ctk.CTkEntry(
                body, height=32, fg_color=T.BG_INPUT, border_color=T.BORDER_DEFAULT, text_color=T.TEXT_PRIMARY
            )
            ent.insert(0, val)
            ent.grid(row=idx, column=1, sticky="ew", padx=8, pady=6)
            return ent

        self.role_ent = _row(0, "Target Job Role", profile.primary_role)
        self.years_ent = _row(1, "Years of Experience", str(profile.years_experience))

        ctk.CTkLabel(
            body, text="Seniority", text_color=T.TEXT_MUTED, font=ctk.CTkFont(T.FONT_UI, 12, "bold")
        ).grid(row=2, column=0, sticky="w", padx=8, pady=6)
        self.seniority_menu = ctk.CTkOptionMenu(
            body,
            values=["Intern", "Junior", "Mid", "Senior", "Lead", "Principal"],
            fg_color=T.BTN_SECONDARY_BG,
            button_color=T.BTN_SECONDARY_BORDER,
            dropdown_fg_color=T.BG_SURFACE,
            dropdown_hover_color=T.BTN_SECONDARY_HOVER,
            dropdown_text_color=T.TEXT_PRIMARY,
            text_color=T.TEXT_PRIMARY,
        )
        self.seniority_menu.set(profile.seniority if profile.seniority in ("Intern", "Junior", "Mid", "Senior", "Lead", "Principal") else "Mid")
        self.seniority_menu.grid(row=2, column=1, sticky="w", padx=8, pady=6)

        ctk.CTkLabel(
            body, text="State Preference", text_color=T.TEXT_MUTED, font=ctk.CTkFont(T.FONT_UI, 12, "bold")
        ).grid(row=3, column=0, sticky="w", padx=8, pady=6)
        home_options = [HOME_STATE_EQUAL, *ALL_STATES]
        self.home_state_menu = ctk.CTkOptionMenu(
            body,
            values=home_options,
            fg_color=T.BTN_SECONDARY_BG,
            button_color=T.BTN_SECONDARY_BORDER,
            dropdown_fg_color=T.BG_SURFACE,
            dropdown_hover_color=T.BTN_SECONDARY_HOVER,
            dropdown_text_color=T.TEXT_PRIMARY,
            text_color=T.TEXT_PRIMARY,
        )
        self.home_state_menu.set(profile.home_state if profile.home_state in home_options else HOME_STATE_EQUAL)
        self.home_state_menu.grid(row=3, column=1, sticky="w", padx=8, pady=6)

        self.loc_ent = _row(4, "City / Location", profile.location)
        self.name_ent = _row(5, "Full Name", profile.full_name)
        self.email_ent = _row(6, "Email", profile.email)

        ctk.CTkLabel(
            body, text="Skills (comma-separated)", text_color=T.TEXT_MUTED, font=ctk.CTkFont(T.FONT_UI, 12, "bold")
        ).grid(row=7, column=0, sticky="nw", padx=8, pady=6)
        self.skills_box = ctk.CTkTextbox(
            body, height=84, fg_color=T.BG_INPUT, border_width=1, border_color=T.BORDER_DEFAULT,
            text_color=T.TEXT_PRIMARY, wrap="word"
        )
        self.skills_box.insert("1.0", ", ".join(profile.skills))
        self.skills_box.grid(row=7, column=1, sticky="ew", padx=8, pady=6)

        footer = ctk.CTkFrame(self, fg_color=T.BG_SIDEBAR, corner_radius=0)
        footer.grid(row=2, column=0, sticky="ew")
        btns = ctk.CTkFrame(footer, fg_color="transparent")
        btns.pack(side="right", padx=20, pady=14)

        ctk.CTkButton(
            btns, text="Save Only", width=106, height=36, corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_SECONDARY_BG, hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1, border_color=T.BTN_SECONDARY_BORDER, text_color=T.TEXT_PRIMARY,
            command=lambda: self._finish(run_search=False),
        ).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            btns, text="Confirm & Search Jobs", width=186, height=36, corner_radius=T.RADIUS_MD,
            fg_color=T.CTA_PRIMARY_BG, hover_color=T.CTA_PRIMARY_HOVER, text_color=T.CTA_PRIMARY_TEXT,
            font=ctk.CTkFont(T.FONT_UI, 13, "bold"), command=lambda: self._finish(run_search=True),
        ).pack(side="left")

    def _finish(self, run_search: bool) -> None:
        self.profile.primary_role = self.role_ent.get().strip() or self.profile.primary_role
        try:
            self.profile.years_experience = max(0, min(50, int(self.years_ent.get().strip() or "0")))
        except ValueError:
            self.profile.years_experience = 0
        self.profile.seniority = self.seniority_menu.get()
        self.profile.home_state = self.home_state_menu.get()
        default_loc = "India" if self.profile.home_state == HOME_STATE_EQUAL else f"{self.profile.home_state}, India"
        self.profile.location = self.loc_ent.get().strip() or default_loc
        self.profile.full_name = self.name_ent.get().strip()
        self.profile.email = self.email_ent.get().strip()
        raw_sk = self.skills_box.get("1.0", "end").strip()
        self.profile.skills = [s.strip() for s in raw_sk.split(",") if s.strip()]
        prof = self.profile
        self.destroy()
        self._on_confirm(prof, run_search)


class PortalLinksModal(ctk.CTkToplevel):
    """One-click search links for portals that cannot be scraped (Naukri, Indeed, Foundit, Shine...)."""

    def __init__(self, master, role: str, location: str, links: list[tuple[str, str]]) -> None:
        super().__init__(master)
        self.title("More Job Portals")
        self.geometry("520x560")
        self.configure(fg_color=T.BG_CANVAS)
        self.transient(master)
        T.apply_window_icon(self)
        self.bind("<Escape>", lambda _e: self.destroy())

        ctk.CTkLabel(
            self,
            text="Search more portals",
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 18, "bold"),
            anchor="w",
        ).pack(fill="x", padx=24, pady=(20, 2))
        ctk.CTkLabel(
            self,
            text=f"{role or 'Jobs'}  in  {location or 'India'}\nThese sites block automated search, so they open in your browser.",
            text_color=T.TEXT_MUTED,
            font=ctk.CTkFont(T.FONT_UI, 12),
            anchor="w",
            justify="left",
        ).pack(fill="x", padx=24, pady=(0, 12))

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        for name, url in links:
            ctk.CTkButton(
                body,
                text=name,
                height=36,
                anchor="w",
                corner_radius=T.RADIUS_MD,
                fg_color=T.BTN_SECONDARY_BG,
                hover_color=T.BTN_SECONDARY_HOVER,
                border_width=1,
                border_color=T.BTN_SECONDARY_BORDER,
                text_color=T.TEXT_PRIMARY,
                font=ctk.CTkFont(T.FONT_UI, 13),
                command=lambda u=url: safe_open_url(u),
            ).pack(fill="x", padx=8, pady=4)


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

        # Honest Skill Gap Report (read-only advisory — never injects missing keywords)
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
        # Update entry to reflect any ungrounded skills stripped by the guardrail
        self.skills_entry.delete(0, "end")
        self.skills_entry.insert(0, ", ".join(self._plan.prioritized_skills))
        guard_note = ""
        if self._plan.rejected_ungrounded_skills:
            guard_note = f" (Guardrail stripped unverified: {', '.join(self._plan.rejected_ungrounded_skills[:3])})"
        self.export_status.configure(text=f"Saved & linked: {out.name}{guard_note}")
        if self._on_exported:
            self._on_exported(self.job, out)
