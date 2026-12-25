"""Full Job Description reader modal and browser deep-links modal for non-scrapable portals."""

from __future__ import annotations

from collections.abc import Callable

import customtkinter as ctk

from job_pilot.applicator import safe_open_url
from job_pilot.config import AppConfig
from job_pilot.models import TRACKED_APPLICATION_STATUSES, JobOpportunity
from job_pilot.scam_check import check_posting
from job_pilot.scoring import format_score_breakdown
from job_pilot.ui import theme as T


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

        # --- Optional Scam Warning Strip ---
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
