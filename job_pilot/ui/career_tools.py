"""Free offline career utilities: ATS Resume Health Audit, Manual Application Logger, and Grounded Outreach Templates."""

from __future__ import annotations

from datetime import date, timedelta
from tkinter import messagebox
from typing import Callable

import customtkinter as ctk

from job_pilot.applicator import copy_text_to_clipboard, is_safe_web_url
from job_pilot.models import CandidateProfile, JobOpportunity
from job_pilot.resume_audit import ResumeAuditReport, audit_resume, build_grounded_outreach
from job_pilot.ui import theme as T


class ResumeAuditModal(ctk.CTkToplevel):
    """Offline ATS Resume Health Check giving honest, zero-hallucination improvement tips."""

    def __init__(self, master, profile: CandidateProfile) -> None:
        super().__init__(master)
        self.profile = profile
        self.report: ResumeAuditReport = audit_resume(profile)

        self.title("ATS Resume Health Check (Offline)")
        self.geometry("700x620")
        self.minsize(580, 480)
        self.configure(fg_color=T.BG_CANVAS)
        self.transient(master)
        T.apply_window_icon(self)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.lift()
        self.focus_set()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        hdr = ctk.CTkFrame(
            self,
            fg_color=T.BG_SIDEBAR,
            corner_radius=0,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.grid_columnconfigure(1, weight=1)

        s_bg, s_fg = T.match_badge_colors(self.report.score)
        ctk.CTkLabel(
            hdr,
            text=f" {self.report.score}/100 · {self.report.grade.upper()} ",
            fg_color=s_bg,
            text_color=s_fg,
            corner_radius=T.RADIUS_SM,
            font=ctk.CTkFont(T.FONT_UI, 13, "bold"),
            padx=12,
            pady=5,
        ).grid(row=0, column=0, padx=(20, 12), pady=(16, 4), sticky="w")

        ctk.CTkLabel(
            hdr,
            text="OFFLINE ATS RESUME HEALTH CHECK",
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 15, "bold"),
            anchor="w",
        ).grid(row=0, column=1, pady=(16, 4), sticky="w")

        stats_line = (
            f"Words: {self.report.word_count}  •  Quantified Metrics: {self.report.metrics_found}  •  "
            f"Canonical Skills: {self.report.skills_count}  •  Bullets: {self.report.bullet_count}"
        )
        ctk.CTkLabel(
            hdr,
            text=stats_line,
            text_color=T.TEXT_MUTED,
            font=ctk.CTkFont(T.FONT_MONO, 11),
            anchor="w",
        ).grid(row=1, column=0, columnspan=2, padx=20, pady=(0, 14), sticky="ew")

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=16, pady=10)
        body.grid_columnconfigure(0, weight=1)

        badge_map = {
            "pass": ("PASS", T.BADGE_HIGH_BG, T.BADGE_HIGH_FG),
            "warn": ("IMPROVE", T.BADGE_MID_BG, T.BADGE_MID_FG),
            "fail": ("FIX", T.BADGE_SKIPPED_BG, T.BADGE_SKIPPED_FG),
        }

        for idx, chk in enumerate(self.report.checks):
            card = ctk.CTkFrame(
                body,
                fg_color=T.BG_CARD,
                corner_radius=T.RADIUS_MD,
                border_width=1,
                border_color=T.BORDER_SUBTLE,
            )
            card.grid(row=idx, column=0, sticky="ew", padx=4, pady=5)
            card.grid_columnconfigure(1, weight=1)

            b_txt, b_bg, b_fg = badge_map.get(chk.status, ("INFO", T.BG_SUBTLE_PILL, T.TEXT_SECONDARY))
            ctk.CTkLabel(
                card,
                text=f" {b_txt} ",
                fg_color=b_bg,
                text_color=b_fg,
                corner_radius=6,
                font=ctk.CTkFont(T.FONT_UI, 10, "bold"),
                width=68,
            ).grid(row=0, column=0, padx=(12, 10), pady=(10, 4), sticky="w")

            ctk.CTkLabel(
                card,
                text=chk.label,
                text_color=T.TEXT_PRIMARY,
                font=ctk.CTkFont(T.FONT_UI, 13, "bold"),
                anchor="w",
            ).grid(row=0, column=1, pady=(10, 4), sticky="w")

            ctk.CTkLabel(
                card,
                text=f"{chk.points}/{chk.max_points}",
                text_color=T.TEXT_MUTED,
                font=ctk.CTkFont(T.FONT_MONO, 11, "bold"),
            ).grid(row=0, column=2, padx=(10, 14), pady=(10, 4), sticky="e")

            ctk.CTkLabel(
                card,
                text=chk.detail,
                text_color=T.TEXT_SECONDARY,
                font=ctk.CTkFont(T.FONT_UI, 12),
                anchor="w",
                justify="left",
                wraplength=600,
            ).grid(row=1, column=0, columnspan=3, padx=14, pady=(0, 4 if chk.tip else 10), sticky="ew")

            if chk.tip:
                ctk.CTkLabel(
                    card,
                    text=f"Tip: {chk.tip}",
                    text_color=b_fg,
                    font=ctk.CTkFont(T.FONT_UI, 11),
                    anchor="w",
                    justify="left",
                    wraplength=600,
                ).grid(row=2, column=0, columnspan=3, padx=14, pady=(0, 10), sticky="ew")

        footer = ctk.CTkFrame(
            self,
            fg_color=T.BG_SIDEBAR,
            corner_radius=0,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        footer.grid(row=2, column=0, sticky="ew")

        self.copy_status = ctk.CTkLabel(
            footer, text="100% offline — nothing uploaded.", text_color=T.TEXT_MUTED, font=ctk.CTkFont(T.FONT_UI, 11)
        )
        self.copy_status.pack(side="left", padx=20, pady=12)

        btns = ctk.CTkFrame(footer, fg_color="transparent")
        btns.pack(side="right", padx=20, pady=12)

        ctk.CTkButton(
            btns,
            text="Copy Report",
            width=112,
            height=32,
            corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_SECONDARY_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_SECONDARY_BORDER,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            command=self._copy_report,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btns,
            text="Close",
            width=76,
            height=32,
            corner_radius=T.RADIUS_MD,
            fg_color=T.CTA_PRIMARY_BG,
            hover_color=T.CTA_PRIMARY_HOVER,
            text_color=T.CTA_PRIMARY_TEXT,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            command=self.destroy,
        ).pack(side="left")

    def _copy_report(self) -> None:
        if copy_text_to_clipboard(self.report.to_plain_text()):
            self.copy_status.configure(text="Copied audit report to clipboard.", text_color=T.BADGE_HIGH_FG)


class AddApplicationModal(ctk.CTkToplevel):
    """Manually log an external job application (Naukri, Indeed, referral, walk-in) into the tracker."""

    def __init__(
        self,
        master,
        default_followup_days: int,
        on_submit: Callable[[dict[str, str]], None],
    ) -> None:
        super().__init__(master)
        self._on_submit = on_submit
        self._default_fu = max(1, int(default_followup_days))

        self.title("Add External Job Application")
        self.geometry("600x610")
        self.minsize(520, 520)
        self.configure(fg_color=T.BG_CANVAS)
        self.transient(master)
        T.apply_window_icon(self)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.lift()
        self.focus_set()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        hdr = ctk.CTkFrame(
            self,
            fg_color=T.BG_SIDEBAR,
            corner_radius=0,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        hdr.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(
            hdr,
            text="ADD EXTERNAL JOB / APPLICATION",
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 15, "bold"),
            anchor="w",
        ).pack(fill="x", padx=20, pady=(14, 2))
        ctk.CTkLabel(
            hdr,
            text="Track applications from Naukri, Indeed, referrals, walk-ins, or company websites in one place.",
            text_color=T.TEXT_MUTED,
            font=ctk.CTkFont(T.FONT_UI, 11),
            anchor="w",
        ).pack(fill="x", padx=20, pady=(0, 12))

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=18, pady=10)
        body.grid_columnconfigure(1, weight=1)

        def _row(idx: int, label: str, placeholder: str, initial: str = "") -> ctk.CTkEntry:
            ctk.CTkLabel(
                body, text=label, text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 12, "bold")
            ).grid(row=idx, column=0, sticky="w", padx=8, pady=6)
            ent = ctk.CTkEntry(
                body,
                height=32,
                placeholder_text=placeholder,
                fg_color=T.BG_INPUT,
                border_color=T.BORDER_DEFAULT,
                text_color=T.TEXT_PRIMARY,
                font=ctk.CTkFont(T.FONT_UI, 12),
            )
            if initial:
                ent.insert(0, initial)
            ent.grid(row=idx, column=1, sticky="ew", padx=8, pady=6)
            return ent

        self.title_ent = _row(0, "Job Title *", "e.g. Python Developer / Accounts Executive")
        self.company_ent = _row(1, "Company *", "e.g. Infosys / Acme Pvt Ltd")
        self.location_ent = _row(2, "Location", "e.g. Bengaluru, Karnataka", "India")

        ctk.CTkLabel(
            body, text="Work Mode", text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 12, "bold")
        ).grid(row=3, column=0, sticky="w", padx=8, pady=6)
        self.mode_menu = ctk.CTkOptionMenu(
            body,
            values=["On-site / Hybrid", "Remote", "Hybrid", "On-site"],
            height=32,
            fg_color=T.BG_INPUT,
            button_color=T.BTN_SECONDARY_BORDER,
            dropdown_fg_color=T.BG_SURFACE,
            dropdown_hover_color=T.BTN_SECONDARY_HOVER,
            dropdown_text_color=T.TEXT_PRIMARY,
            text_color=T.TEXT_PRIMARY,
        )
        self.mode_menu.set("On-site / Hybrid")
        self.mode_menu.grid(row=3, column=1, sticky="w", padx=8, pady=6)

        self.source_ent = _row(4, "Portal / Source", "e.g. Naukri, Referral, Walk-in, LinkedIn", "Naukri")
        self.url_ent = _row(5, "Job Link (optional)", "https://...")
        self.salary_ent = _row(6, "Salary (optional)", "e.g. ₹8L – ₹12L")

        ctk.CTkLabel(
            body, text="Stage", text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 12, "bold")
        ).grid(row=7, column=0, sticky="w", padx=8, pady=6)
        self.stage_menu = ctk.CTkOptionMenu(
            body,
            values=["applied", "interviewing", "offer", "queued", "rejected", "withdrawn"],
            height=32,
            fg_color=T.BG_INPUT,
            button_color=T.BTN_SECONDARY_BORDER,
            dropdown_fg_color=T.BG_SURFACE,
            dropdown_hover_color=T.BTN_SECONDARY_HOVER,
            dropdown_text_color=T.TEXT_PRIMARY,
            text_color=T.TEXT_PRIMARY,
        )
        self.stage_menu.set("applied")
        self.stage_menu.grid(row=7, column=1, sticky="w", padx=8, pady=6)

        default_fu_date = (date.today() + timedelta(days=self._default_fu)).isoformat()
        self.followup_ent = _row(8, "Follow-up Date", "YYYY-MM-DD (blank = none)", default_fu_date)

        ctk.CTkLabel(
            body, text="Notes / JD Snippet", text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 12, "bold")
        ).grid(row=9, column=0, sticky="nw", padx=8, pady=6)
        self.notes_box = ctk.CTkTextbox(
            body,
            height=82,
            fg_color=T.BG_INPUT,
            border_width=1,
            border_color=T.BORDER_DEFAULT,
            text_color=T.TEXT_PRIMARY,
            wrap="word",
            font=ctk.CTkFont(T.FONT_UI, 12),
        )
        self.notes_box.grid(row=9, column=1, sticky="ew", padx=8, pady=6)

        footer = ctk.CTkFrame(
            self,
            fg_color=T.BG_SIDEBAR,
            corner_radius=0,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        footer.grid(row=2, column=0, sticky="ew")

        btns = ctk.CTkFrame(footer, fg_color="transparent")
        btns.pack(side="right", padx=20, pady=12)

        ctk.CTkButton(
            btns,
            text="Cancel",
            width=84,
            height=34,
            corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_GHOST_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_GHOST_BORDER,
            text_color=T.TEXT_SECONDARY,
            command=self.destroy,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btns,
            text="Save Application",
            width=148,
            height=34,
            corner_radius=T.RADIUS_MD,
            fg_color=T.CTA_PRIMARY_BG,
            hover_color=T.CTA_PRIMARY_HOVER,
            text_color=T.CTA_PRIMARY_TEXT,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            command=self.submit,
        ).pack(side="left")

        self.title_ent.focus_set()

    def submit(self) -> None:
        title = self.title_ent.get().strip()
        company = self.company_ent.get().strip()
        if not title or not company:
            messagebox.showinfo("Required Fields", "Please enter both Job Title and Company.", parent=self)
            return
        url = self.url_ent.get().strip()
        if url and not is_safe_web_url(url):
            messagebox.showinfo("Invalid URL", "Job Link must start with http:// or https:// (or leave blank).", parent=self)
            return
        payload = {
            "title": title,
            "company": company,
            "location": self.location_ent.get().strip() or "India",
            "work_mode": self.mode_menu.get(),
            "source": self.source_ent.get().strip() or "External",
            "apply_url": url,
            "salary": self.salary_ent.get().strip(),
            "status": self.stage_menu.get(),
            "follow_up_date": self.followup_ent.get().strip(),
            "notes": self.notes_box.get("1.0", "end").strip(),
        }
        self.destroy()
        self._on_submit(payload)


class OutreachTemplatesModal(ctk.CTkToplevel):
    """Grounded, 1-click copyable Cover Note, Application Email, LinkedIn DM, and Follow-Up templates."""

    def __init__(self, master, profile: CandidateProfile, job: JobOpportunity, initial_tab: str = "Cover Note") -> None:
        super().__init__(master)
        self.templates = build_grounded_outreach(profile, job)
        self._boxes: dict[str, ctk.CTkTextbox] = {}

        self.title(f"Grounded Messages — {job.title} @ {job.company}")
        self.geometry("720x560")
        self.minsize(600, 460)
        self.configure(fg_color=T.BG_CANVAS)
        self.transient(master)
        T.apply_window_icon(self)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.lift()
        self.focus_set()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        hdr = ctk.CTkFrame(
            self,
            fg_color=T.BG_SIDEBAR,
            corner_radius=0,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        hdr.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(
            hdr,
            text=f"OUTREACH & COVER NOTE: {job.title} @ {job.company}",
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 15, "bold"),
            anchor="w",
        ).pack(fill="x", padx=20, pady=(14, 2))
        ctk.CTkLabel(
            hdr,
            text="Grounded Only: Uses only your verified skills & experience — edit freely and copy in one click.",
            text_color=T.BADGE_HIGH_FG,
            font=ctk.CTkFont(T.FONT_UI, 11),
            anchor="w",
        ).pack(fill="x", padx=20, pady=(0, 12))

        self.tabs = ctk.CTkTabview(
            self,
            fg_color=T.BG_SURFACE,
            segmented_button_fg_color=T.BG_SIDEBAR,
            segmented_button_selected_color=T.CTA_PRIMARY_BG,
            segmented_button_selected_hover_color=T.CTA_PRIMARY_HOVER,
            segmented_button_unselected_color=T.BG_SUBTLE_PILL,
            segmented_button_unselected_hover_color=T.BTN_SECONDARY_HOVER,
            text_color=T.TEXT_PRIMARY,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
            corner_radius=T.RADIUS_MD,
        )
        self.tabs.grid(row=1, column=0, sticky="nsew", padx=18, pady=12)

        tab_specs = [
            ("Cover Note", "cover_note"),
            ("Application Email", "application_email"),
            ("LinkedIn DM", "linkedin_dm"),
            ("Follow-Up Email", "follow_up"),
        ]
        for tab_label, key in tab_specs:
            tab = self.tabs.add(tab_label)
            tb = ctk.CTkTextbox(
                tab,
                fg_color=T.BG_INPUT,
                border_width=1,
                border_color=T.BORDER_DEFAULT,
                text_color=T.TEXT_PRIMARY,
                font=ctk.CTkFont(T.FONT_UI, 13),
                wrap="word",
            )
            tb.pack(fill="both", expand=True, padx=6, pady=6)
            tb.insert("1.0", self.templates[key])
            self._boxes[tab_label] = tb

        if initial_tab in self._boxes:
            self.tabs.set(initial_tab)

        footer = ctk.CTkFrame(
            self,
            fg_color=T.BG_SIDEBAR,
            corner_radius=0,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        footer.grid(row=2, column=0, sticky="ew")

        self.copy_lbl = ctk.CTkLabel(
            footer, text="", text_color=T.BADGE_HIGH_FG, font=ctk.CTkFont(T.FONT_UI, 12)
        )
        self.copy_lbl.pack(side="left", padx=20, pady=12)

        btns = ctk.CTkFrame(footer, fg_color="transparent")
        btns.pack(side="right", padx=20, pady=12)

        ctk.CTkButton(
            btns,
            text="Copy Active Message",
            width=162,
            height=34,
            corner_radius=T.RADIUS_MD,
            fg_color=T.CTA_PRIMARY_BG,
            hover_color=T.CTA_PRIMARY_HOVER,
            text_color=T.CTA_PRIMARY_TEXT,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            command=self.copy_current,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btns,
            text="Close",
            width=76,
            height=34,
            corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_GHOST_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_GHOST_BORDER,
            text_color=T.TEXT_SECONDARY,
            command=self.destroy,
        ).pack(side="left")

    def copy_current(self) -> None:
        active = self.tabs.get()
        tb = self._boxes.get(active)
        if not tb:
            return
        text = tb.get("1.0", "end").strip()
        if copy_text_to_clipboard(text):
            self.copy_lbl.configure(text=f"Copied '{active}' to clipboard.")
