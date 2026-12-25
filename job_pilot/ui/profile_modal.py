"""Human-in-the-loop extracted resume profile review & confirmation modal."""

from __future__ import annotations

from collections.abc import Callable

import customtkinter as ctk

from job_pilot.models import CandidateProfile
from job_pilot.regions import ALL_STATES, HOME_STATE_EQUAL
from job_pilot.ui import theme as T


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
        self.seniority_menu.set(
            profile.seniority if profile.seniority in ("Intern", "Junior", "Mid", "Senior", "Lead", "Principal") else "Mid"
        )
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
