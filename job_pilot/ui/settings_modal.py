"""Native in-app Settings, Portal Health, and Help/About modals for the standalone FindJobs4me workstation."""

from __future__ import annotations

import copy
import json
import threading
from pathlib import Path
from tkinter import messagebox
from typing import Callable

import customtkinter as ctk
import httpx

from job_pilot import __version__
from job_pilot.applicator import open_path_in_os, safe_open_url
from job_pilot.config import (
    AppConfig,
    ScoringWeights,
    default_config_path,
    is_frozen,
    resolve_asset,
)
from job_pilot.regions import ALL_STATES, HOME_STATE_EQUAL
from job_pilot.ui import theme as T


def _format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def _parse_slug_list(raw: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for part in raw.replace("\n", ",").split(","):
        slug = part.strip()
        if slug and slug.lower() not in seen:
            seen.add(slug.lower())
            out.append(slug)
    return out


class SettingsModal(ctk.CTkToplevel):
    """In-app configuration editor for General, Free API Keys, ATS Company Boards, and Scoring Weights."""

    def __init__(
        self,
        master,
        config: AppConfig,
        cache_stats_fn: Callable[[], dict[str, int]],
        on_clear_cache: Callable[[], None],
        on_save: Callable[[AppConfig], None],
    ) -> None:
        super().__init__(master)
        self._orig_config = config
        self._cache_stats_fn = cache_stats_fn
        self._on_clear_cache = on_clear_cache
        self._on_save = on_save
        self._secrets_visible = False

        self.title("Settings — FindJobs4me")
        self.geometry("760x660")
        self.minsize(640, 540)
        self.configure(fg_color=T.BG_CANVAS)
        self.transient(master)
        T.apply_window_icon(self)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.lift()
        self.focus_set()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Header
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
            text="SETTINGS & PORTAL CONFIGURATION",
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 16, "bold"),
            anchor="w",
        ).pack(fill="x", padx=22, pady=(14, 2))
        ctk.CTkLabel(
            hdr,
            text=f"Changes save to {default_config_path()} and take effect immediately without restarting.",
            text_color=T.TEXT_MUTED,
            font=ctk.CTkFont(T.FONT_UI, 11),
            anchor="w",
        ).pack(fill="x", padx=22, pady=(0, 12))

        # Tabbed body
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

        self._build_general_tab(self.tabs.add("General"))
        self._build_api_keys_tab(self.tabs.add("API Keys"))
        self._build_boards_tab(self.tabs.add("ATS Boards"))
        self._build_scoring_tab(self.tabs.add("Scoring"))

        # Footer
        footer = ctk.CTkFrame(
            self,
            fg_color=T.BG_SIDEBAR,
            corner_radius=0,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        footer.grid(row=2, column=0, sticky="ew")

        self.feedback_lbl = ctk.CTkLabel(
            footer,
            text="",
            text_color=T.BADGE_HIGH_FG,
            font=ctk.CTkFont(T.FONT_UI, 12),
            anchor="w",
        )
        self.feedback_lbl.pack(side="left", padx=20, pady=12)

        btns = ctk.CTkFrame(footer, fg_color="transparent")
        btns.pack(side="right", padx=20, pady=12)

        ctk.CTkButton(
            btns,
            text="Cancel",
            width=90,
            height=34,
            corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_GHOST_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_GHOST_BORDER,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 12),
            command=self.destroy,
        ).pack(side="left", padx=(0, 8))

        self.save_btn = ctk.CTkButton(
            btns,
            text="Save & Apply",
            width=132,
            height=34,
            corner_radius=T.RADIUS_MD,
            fg_color=T.CTA_PRIMARY_BG,
            hover_color=T.CTA_PRIMARY_HOVER,
            text_color=T.CTA_PRIMARY_TEXT,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            command=self.save_settings,
        )
        self.save_btn.pack(side="left")

    def _entry(self, parent, value: str, show: str = "") -> ctk.CTkEntry:
        ent = ctk.CTkEntry(
            parent,
            height=32,
            fg_color=T.BG_INPUT,
            border_color=T.BORDER_DEFAULT,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 12),
            show=show,
        )
        if value:
            ent.insert(0, value)
        return ent

    def _build_general_tab(self, tab) -> None:
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=4, pady=4)
        scroll.grid_columnconfigure(1, weight=1)

        cfg = self._orig_config
        ctk.CTkLabel(scroll, text="Default State Preference", text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 12, "bold")).grid(
            row=0, column=0, sticky="w", padx=8, pady=7
        )
        home_options = [HOME_STATE_EQUAL, *ALL_STATES]
        self.home_state_menu = ctk.CTkOptionMenu(
            scroll,
            values=home_options,
            height=32,
            fg_color=T.BG_INPUT,
            button_color=T.BTN_SECONDARY_BORDER,
            dropdown_fg_color=T.BG_SURFACE,
            dropdown_hover_color=T.BTN_SECONDARY_HOVER,
            dropdown_text_color=T.TEXT_PRIMARY,
            text_color=T.TEXT_PRIMARY,
        )
        self.home_state_menu.set(cfg.home_state if cfg.home_state in home_options else HOME_STATE_EQUAL)
        self.home_state_menu.grid(row=0, column=1, sticky="ew", padx=8, pady=7)

        ctk.CTkLabel(scroll, text="Appearance Theme", text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 12, "bold")).grid(
            row=1, column=0, sticky="w", padx=8, pady=7
        )
        self.theme_menu = ctk.CTkOptionMenu(
            scroll,
            values=["Dark", "White"],
            height=32,
            fg_color=T.BG_INPUT,
            button_color=T.BTN_SECONDARY_BORDER,
            dropdown_fg_color=T.BG_SURFACE,
            dropdown_hover_color=T.BTN_SECONDARY_HOVER,
            dropdown_text_color=T.TEXT_PRIMARY,
            text_color=T.TEXT_PRIMARY,
        )
        self.theme_menu.set("White" if cfg.theme == "light" else "Dark")
        self.theme_menu.grid(row=1, column=1, sticky="w", padx=8, pady=7)

        ctk.CTkLabel(scroll, text="Jobs Per Page (5–100)", text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 12, "bold")).grid(
            row=2, column=0, sticky="w", padx=8, pady=7
        )
        self.page_size_ent = self._entry(scroll, str(cfg.page_size))
        self.page_size_ent.grid(row=2, column=1, sticky="ew", padx=8, pady=7)

        ctk.CTkLabel(scroll, text="Default Follow-up Reminder (days)", text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 12, "bold")).grid(
            row=3, column=0, sticky="w", padx=8, pady=7
        )
        self.followup_ent = self._entry(scroll, str(cfg.followup_default_days))
        self.followup_ent.grid(row=3, column=1, sticky="ew", padx=8, pady=7)

        ctk.CTkLabel(scroll, text="HTTP Cache TTL (hours, 0 = off)", text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 12, "bold")).grid(
            row=4, column=0, sticky="w", padx=8, pady=7
        )
        ttl_hours = round(cfg.cache_ttl_seconds / 3600.0, 2)
        ttl_txt = str(int(ttl_hours)) if ttl_hours == int(ttl_hours) else str(ttl_hours)
        self.cache_hours_ent = self._entry(scroll, ttl_txt)
        self.cache_hours_ent.grid(row=4, column=1, sticky="ew", padx=8, pady=7)

        ctk.CTkLabel(scroll, text="HTTP Retries (0–5)", text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 12, "bold")).grid(
            row=5, column=0, sticky="w", padx=8, pady=7
        )
        self.retries_ent = self._entry(scroll, str(cfg.http_retries))
        self.retries_ent.grid(row=5, column=1, sticky="ew", padx=8, pady=7)

        self.copy_kit_var = ctk.BooleanVar(value=bool(cfg.copy_apply_kit))
        ctk.CTkSwitch(
            scroll,
            text="Automatically copy Apply Kit (contact details + resume path) when clicking Apply",
            variable=self.copy_kit_var,
            text_color=T.TEXT_PRIMARY,
            progress_color=T.BADGE_HIGH_FG,
            font=ctk.CTkFont(T.FONT_UI, 12),
        ).grid(row=6, column=0, columnspan=2, sticky="w", padx=8, pady=(10, 12))

        # Storage & Cache Utilities Card
        util_card = ctk.CTkFrame(
            scroll,
            fg_color=T.BG_SURFACE_ALT,
            corner_radius=T.RADIUS_MD,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        util_card.grid(row=7, column=0, columnspan=2, sticky="ew", padx=6, pady=(6, 6))
        util_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            util_card,
            text=f"Data Folder: {cfg.data_dir()}",
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_MONO, 11),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))

        self.cache_info_lbl = ctk.CTkLabel(
            util_card,
            text=self._format_cache_stats(),
            text_color=T.TEXT_MUTED,
            font=ctk.CTkFont(T.FONT_MONO, 11),
            anchor="w",
        )
        self.cache_info_lbl.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 10))

        btn_row = ctk.CTkFrame(util_card, fg_color="transparent")
        btn_row.grid(row=2, column=0, sticky="w", padx=12, pady=(0, 12))

        ctk.CTkButton(
            btn_row,
            text="Open Data Folder",
            width=128,
            height=28,
            corner_radius=6,
            fg_color=T.BTN_SECONDARY_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_SECONDARY_BORDER,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 11),
            command=lambda: open_path_in_os(cfg.data_dir()),
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btn_row,
            text="Open Logs Folder",
            width=128,
            height=28,
            corner_radius=6,
            fg_color=T.BTN_SECONDARY_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_SECONDARY_BORDER,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 11),
            command=lambda: open_path_in_os(cfg.logs_dir()),
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btn_row,
            text="Clear HTTP Cache",
            width=132,
            height=28,
            corner_radius=6,
            fg_color=T.BTN_GHOST_BG,
            hover_color=T.BADGE_SKIPPED_BG,
            border_width=1,
            border_color=T.BORDER_DEFAULT,
            text_color=T.BADGE_MID_FG,
            font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
            command=self._handle_clear_cache,
        ).pack(side="left")

    def _build_api_keys_tab(self, tab) -> None:
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=4, pady=4)
        scroll.grid_columnconfigure(1, weight=1)

        cfg = self._orig_config
        ctk.CTkLabel(
            scroll,
            text="Optional free-tier API keys unlock Adzuna India (city-level search) and Jooble aggregation.\n"
            "Keys are stored only in your local config.toml and redacted from logs and cache.",
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 12),
            justify="left",
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=(6, 8))

        if not (cfg.adzuna_app_id and cfg.adzuna_app_key) or not cfg.jooble_api_key:
            tip_box = ctk.CTkFrame(
                scroll,
                fg_color=T.BADGE_INFO_BG,
                corner_radius=T.RADIUS_SM,
                border_width=1,
                border_color=T.BADGE_INFO_FG,
            )
            tip_box.grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=(50, 10))
            ctk.CTkLabel(
                tip_box,
                text="Tip: Adzuna & Jooble are 100% free (2-min signup) and dramatically improve Indian city-level job coverage.",
                text_color=T.BADGE_INFO_FG,
                font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
                anchor="w",
                justify="left",
                wraplength=640,
            ).pack(fill="x", padx=12, pady=8)

        ctk.CTkLabel(scroll, text="Adzuna App ID", text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 12, "bold")).grid(
            row=1, column=0, sticky="w", padx=8, pady=6
        )
        self.adzuna_id_ent = self._entry(scroll, cfg.adzuna_app_id)
        self.adzuna_id_ent.grid(row=1, column=1, sticky="ew", padx=8, pady=6)

        ctk.CTkLabel(scroll, text="Adzuna App Key", text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 12, "bold")).grid(
            row=2, column=0, sticky="w", padx=8, pady=6
        )
        self.adzuna_key_ent = self._entry(scroll, cfg.adzuna_app_key, show="•")
        self.adzuna_key_ent.grid(row=2, column=1, sticky="ew", padx=8, pady=6)

        ctk.CTkLabel(scroll, text="Jooble API Key", text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 12, "bold")).grid(
            row=3, column=0, sticky="w", padx=8, pady=6
        )
        self.jooble_key_ent = self._entry(scroll, cfg.jooble_api_key, show="•")
        self.jooble_key_ent.grid(row=3, column=1, sticky="ew", padx=8, pady=6)

        ctrl_row = ctk.CTkFrame(scroll, fg_color="transparent")
        ctrl_row.grid(row=4, column=0, columnspan=2, sticky="w", padx=8, pady=(10, 12))

        self.toggle_keys_btn = ctk.CTkButton(
            ctrl_row,
            text="Show Keys",
            width=102,
            height=28,
            corner_radius=6,
            fg_color=T.BTN_SECONDARY_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_SECONDARY_BORDER,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 11),
            command=self._toggle_secret_visibility,
        )
        self.toggle_keys_btn.pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            ctrl_row,
            text="Get Free Adzuna Key ↗",
            width=158,
            height=28,
            corner_radius=6,
            fg_color=T.BTN_GHOST_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BORDER_DEFAULT,
            text_color=T.BADGE_INFO_FG,
            font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
            command=lambda: safe_open_url("https://developer.adzuna.com"),
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            ctrl_row,
            text="Get Free Jooble Key ↗",
            width=154,
            height=28,
            corner_radius=6,
            fg_color=T.BTN_GHOST_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BORDER_DEFAULT,
            text_color=T.BADGE_INFO_FG,
            font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
            command=lambda: safe_open_url("https://jooble.org/api/about"),
        ).pack(side="left")

    def _build_boards_tab(self, tab) -> None:
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=4, pady=4)
        scroll.grid_columnconfigure(0, weight=1)

        cfg = self._orig_config
        ctk.CTkLabel(
            scroll,
            text="Zero-auth ATS direct company slugs (comma-separated). Add any company's board slug to search it live.",
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 12),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=6, pady=(4, 8))

        def _box(row: int, title: str, values: list[str]) -> ctk.CTkTextbox:
            ctk.CTkLabel(
                scroll, text=title, text_color=T.TEXT_MUTED, font=ctk.CTkFont(T.FONT_UI, 11, "bold"), anchor="w"
            ).grid(row=row, column=0, sticky="ew", padx=6, pady=(6, 2))
            tb = ctk.CTkTextbox(
                scroll,
                height=52,
                fg_color=T.BG_INPUT,
                border_width=1,
                border_color=T.BORDER_DEFAULT,
                text_color=T.TEXT_PRIMARY,
                font=ctk.CTkFont(T.FONT_MONO, 11),
                wrap="word",
            )
            tb.insert("1.0", ", ".join(values))
            tb.grid(row=row + 1, column=0, sticky="ew", padx=6, pady=(0, 4))
            return tb

        self.gh_box = _box(1, "Greenhouse Boards", cfg.greenhouse_boards)
        self.ashby_box = _box(3, "Ashby Companies", cfg.ashby_companies)
        self.workable_box = _box(5, "Workable Companies", cfg.workable_companies)
        self.sr_box = _box(7, "SmartRecruiters Companies", cfg.smartrecruiters_companies)
        self.lever_box = _box(9, "Lever Companies (optional)", cfg.lever_companies)

        ctk.CTkButton(
            scroll,
            text="Reset Default Company Boards",
            width=196,
            height=30,
            corner_radius=6,
            fg_color=T.BTN_GHOST_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_SECONDARY_BORDER,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
            command=self._reset_default_boards,
        ).grid(row=11, column=0, sticky="w", padx=6, pady=(10, 6))

    def _build_scoring_tab(self, tab) -> None:
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=4, pady=4)
        scroll.grid_columnconfigure(1, weight=1)

        w = self._orig_config.weights
        ctk.CTkLabel(
            scroll,
            text="Configure maximum points for each match-score pillar (recommended sum of the 4 pillars = 100).",
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 12),
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=(6, 10))

        def _row(idx: int, label: str, val: int) -> ctk.CTkEntry:
            ctk.CTkLabel(scroll, text=label, text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 12, "bold")).grid(
                row=idx, column=0, sticky="w", padx=8, pady=6
            )
            ent = self._entry(scroll, str(val))
            ent.grid(row=idx, column=1, sticky="ew", padx=8, pady=6)
            return ent

        self.w_role_ent = _row(1, "Role & Domain Fit Max", w.role_max)
        self.w_skills_ent = _row(2, "Skills Coverage Max", w.skills_max)
        self.w_exp_ent = _row(3, "Experience Fit Max", w.exp_max)
        self.w_region_ent = _row(4, "Region Proximity Max", w.region_max)
        self.w_remote_ent = _row(5, "Remote Proximity Points (<= Region Max)", w.remote_proximity_points)
        self.w_non_it_ent = _row(6, "Non-IT Score Cap (for IT profiles)", w.non_it_cap)

        self.sum_hint_lbl = ctk.CTkLabel(
            scroll,
            text="",
            text_color=T.BADGE_HIGH_FG,
            font=ctk.CTkFont(T.FONT_MONO, 11, "bold"),
            anchor="w",
        )
        self.sum_hint_lbl.grid(row=7, column=0, columnspan=2, sticky="w", padx=8, pady=(8, 6))
        for ent in (self.w_role_ent, self.w_skills_ent, self.w_exp_ent, self.w_region_ent):
            ent.bind("<KeyRelease>", lambda _e: self._update_weight_sum())
        self._update_weight_sum()

        ctk.CTkButton(
            scroll,
            text="Reset Default Weights",
            width=164,
            height=30,
            corner_radius=6,
            fg_color=T.BTN_GHOST_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_SECONDARY_BORDER,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
            command=self._reset_default_weights,
        ).grid(row=8, column=0, sticky="w", padx=8, pady=(6, 6))

    def _format_cache_stats(self) -> str:
        st = self._cache_stats_fn()
        return f"HTTP Cache: {st.get('entries', 0)} cached response(s) · {_format_bytes(st.get('size_bytes', 0))}"

    def _handle_clear_cache(self) -> None:
        self._on_clear_cache()
        self.cache_info_lbl.configure(text=self._format_cache_stats())
        self.feedback_lbl.configure(text="HTTP cache cleared & compacted.")

    def _toggle_secret_visibility(self) -> None:
        self._secrets_visible = not self._secrets_visible
        mask = "" if self._secrets_visible else "•"
        self.adzuna_key_ent.configure(show=mask)
        self.jooble_key_ent.configure(show=mask)
        self.toggle_keys_btn.configure(text="Hide Keys" if self._secrets_visible else "Show Keys")

    def _reset_default_boards(self) -> None:
        defaults = AppConfig()
        for box, vals in (
            (self.gh_box, defaults.greenhouse_boards),
            (self.ashby_box, defaults.ashby_companies),
            (self.workable_box, defaults.workable_companies),
            (self.sr_box, defaults.smartrecruiters_companies),
            (self.lever_box, defaults.lever_companies),
        ):
            box.delete("1.0", "end")
            box.insert("1.0", ", ".join(vals))
        self.feedback_lbl.configure(text="Default ATS company boards restored (click Save & Apply).")

    def _reset_default_weights(self) -> None:
        d = ScoringWeights()
        for ent, val in (
            (self.w_role_ent, d.role_max),
            (self.w_skills_ent, d.skills_max),
            (self.w_exp_ent, d.exp_max),
            (self.w_region_ent, d.region_max),
            (self.w_remote_ent, d.remote_proximity_points),
            (self.w_non_it_ent, d.non_it_cap),
        ):
            ent.delete(0, "end")
            ent.insert(0, str(val))
        self._update_weight_sum()

    def _update_weight_sum(self) -> None:
        try:
            total = sum(
                int(e.get().strip() or "0")
                for e in (self.w_role_ent, self.w_skills_ent, self.w_exp_ent, self.w_region_ent)
            )
            ok = total == 100
            self.sum_hint_lbl.configure(
                text=f"4-Pillar Total: {total}/100" + ("" if ok else "  (recommended: 100)"),
                text_color=T.BADGE_HIGH_FG if ok else T.BADGE_MID_FG,
            )
        except ValueError:
            self.sum_hint_lbl.configure(text="Enter whole numbers for scoring weights.", text_color=T.BADGE_SKIPPED_FG)

    def save_settings(self) -> None:
        """Validate all fields, build updated AppConfig, and notify the parent app."""
        try:
            page_size = max(5, min(100, int(self.page_size_ent.get().strip())))
            followup_days = max(1, min(60, int(self.followup_ent.get().strip())))
            cache_hours = max(0.0, min(168.0, float(self.cache_hours_ent.get().strip())))
            retries = max(0, min(5, int(self.retries_ent.get().strip())))
            role_max = max(0, min(100, int(self.w_role_ent.get().strip())))
            skills_max = max(0, min(100, int(self.w_skills_ent.get().strip())))
            exp_max = max(0, min(100, int(self.w_exp_ent.get().strip())))
            region_max = max(0, min(100, int(self.w_region_ent.get().strip())))
            remote_pts = max(0, min(region_max, int(self.w_remote_ent.get().strip())))
            non_it_cap = max(0, min(100, int(self.w_non_it_ent.get().strip())))
        except ValueError:
            messagebox.showerror("Invalid Setting", "Please enter valid numbers for numeric settings.", parent=self)
            return

        updated = copy.deepcopy(self._orig_config)
        updated.home_state = self.home_state_menu.get()
        updated.theme = "light" if self.theme_menu.get().strip().lower() in ("white", "light") else "dark"
        updated.page_size = page_size
        updated.followup_default_days = followup_days
        updated.copy_apply_kit = bool(self.copy_kit_var.get())
        updated.cache_ttl_seconds = int(round(cache_hours * 3600))
        updated.http_retries = retries

        updated.adzuna_app_id = self.adzuna_id_ent.get().strip()
        updated.adzuna_app_key = self.adzuna_key_ent.get().strip()
        updated.jooble_api_key = self.jooble_key_ent.get().strip()

        updated.greenhouse_boards = _parse_slug_list(self.gh_box.get("1.0", "end"))
        updated.ashby_companies = _parse_slug_list(self.ashby_box.get("1.0", "end"))
        updated.workable_companies = _parse_slug_list(self.workable_box.get("1.0", "end"))
        updated.smartrecruiters_companies = _parse_slug_list(self.sr_box.get("1.0", "end"))
        updated.lever_companies = _parse_slug_list(self.lever_box.get("1.0", "end"))

        updated.weights = ScoringWeights(
            role_max=role_max,
            skills_max=skills_max,
            exp_max=exp_max,
            region_max=region_max,
            remote_proximity_points=remote_pts,
            non_it_cap=non_it_cap,
        )

        self.destroy()
        self._on_save(updated)


class PortalHealthModal(ctk.CTkToplevel):
    """Live portal diagnostics modal showing adapter health, result counts, and cache controls."""

    def __init__(
        self,
        master,
        search_service,
        on_clear_cache: Callable[[], None],
        on_open_settings: Callable[[], None],
    ) -> None:
        super().__init__(master)
        self._search_service = search_service
        self._on_clear_cache = on_clear_cache
        self._on_open_settings = on_open_settings

        self.title("Portal Health & HTTP Cache")
        self.geometry("680x580")
        self.minsize(560, 460)
        self.configure(fg_color=T.BG_CANVAS)
        self.transient(master)
        T.apply_window_icon(self)
        self.bind("<Escape>", lambda _e: self.destroy())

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
            text="JOB PORTAL HEALTH & CACHE",
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 15, "bold"),
            anchor="w",
        ).pack(fill="x", padx=20, pady=(14, 2))
        ctk.CTkLabel(
            hdr,
            text="Live status from the most recent search run across active official APIs, ATS boards, and scrapers.",
            text_color=T.TEXT_MUTED,
            font=ctk.CTkFont(T.FONT_UI, 11),
            anchor="w",
        ).pack(fill="x", padx=20, pady=(0, 12))

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=16, pady=10)
        body.grid_columnconfigure(0, weight=1)

        health_map = search_service.last_portal_health
        active_names = {a.name for a in search_service.adapters}

        for idx, adapter in enumerate(search_service.adapters):
            healthy, detail = health_map.get(adapter.name, adapter.is_healthy())
            kind = "Official API" if adapter.is_official_api else "Best-Effort Scraper"
            self._add_row(body, idx, adapter.name, kind, healthy, detail)

        row_idx = len(search_service.adapters)
        for opt_name, hint in (
            ("Adzuna", "Not configured — add free key in Settings"),
            ("Jooble", "Not configured — add free key in Settings"),
            ("Lever", "Not configured — add company slugs in Settings"),
        ):
            if opt_name not in active_names:
                self._add_row(body, row_idx, opt_name, "Optional API", None, hint)
                row_idx += 1

        footer = ctk.CTkFrame(
            self,
            fg_color=T.BG_SIDEBAR,
            corner_radius=0,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        footer.grid(row=2, column=0, sticky="ew")

        st = search_service.cache.stats()
        self.cache_lbl = ctk.CTkLabel(
            footer,
            text=f"Cache: {st['entries']} entries ({_format_bytes(st['size_bytes'])})",
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_MONO, 11),
            anchor="w",
        )
        self.cache_lbl.pack(side="left", padx=18, pady=12)

        btns = ctk.CTkFrame(footer, fg_color="transparent")
        btns.pack(side="right", padx=18, pady=12)

        ctk.CTkButton(
            btns,
            text="Clear Cache",
            width=96,
            height=30,
            corner_radius=6,
            fg_color=T.BTN_GHOST_BG,
            hover_color=T.BADGE_SKIPPED_BG,
            border_width=1,
            border_color=T.BORDER_DEFAULT,
            text_color=T.BADGE_MID_FG,
            font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
            command=self._clear_cache,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btns,
            text="Configure Portals",
            width=126,
            height=30,
            corner_radius=6,
            fg_color=T.BTN_SECONDARY_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_SECONDARY_BORDER,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
            command=self._open_settings,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btns,
            text="Close",
            width=74,
            height=30,
            corner_radius=6,
            fg_color=T.CTA_PRIMARY_BG,
            hover_color=T.CTA_PRIMARY_HOVER,
            text_color=T.CTA_PRIMARY_TEXT,
            font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
            command=self.destroy,
        ).pack(side="left")

    def _add_row(self, parent, idx: int, name: str, kind: str, healthy: bool | None, detail: str) -> None:
        row = ctk.CTkFrame(
            parent,
            fg_color=T.BG_CARD,
            corner_radius=T.RADIUS_SM,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        row.grid(row=idx, column=0, sticky="ew", padx=4, pady=3)
        row.grid_columnconfigure(1, weight=1)

        if healthy is True:
            p_bg, p_fg = T.BADGE_HIGH_BG, T.BADGE_HIGH_FG
            badge_txt = "HEALTHY" if "OK" in detail else "READY"
        elif healthy is False:
            p_bg, p_fg = T.BADGE_SKIPPED_BG, T.BADGE_SKIPPED_FG
            badge_txt = "ISSUE"
        else:
            p_bg, p_fg = T.BG_SUBTLE_PILL, T.TEXT_MUTED
            badge_txt = "OPTIONAL"

        ctk.CTkLabel(
            row,
            text=f" {badge_txt} ",
            fg_color=p_bg,
            text_color=p_fg,
            corner_radius=6,
            font=ctk.CTkFont(T.FONT_UI, 10, "bold"),
            width=74,
        ).grid(row=0, column=0, padx=(10, 10), pady=8, sticky="w")

        ctk.CTkLabel(
            row,
            text=f"{name}  ({kind})",
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            anchor="w",
        ).grid(row=0, column=1, sticky="w", pady=8)

        ctk.CTkLabel(
            row,
            text=detail,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_MONO, 11),
            anchor="e",
        ).grid(row=0, column=2, padx=(10, 12), pady=8, sticky="e")

    def _clear_cache(self) -> None:
        self._on_clear_cache()
        st = self._search_service.cache.stats()
        self.cache_lbl.configure(text=f"Cache: {st['entries']} entries ({_format_bytes(st['size_bytes'])})")

    def _open_settings(self) -> None:
        self.destroy()
        self._on_open_settings()


class HelpAboutModal(ctk.CTkToplevel):
    """Built-in Help, Keyboard Shortcuts, Runtime Diagnostics, and User Guide launcher."""

    def __init__(self, master, config: AppConfig, engine_status: str) -> None:
        super().__init__(master)
        self.title(f"About FindJobs4me v{__version__}")
        self.geometry("620x520")
        self.minsize(540, 440)
        self.configure(fg_color=T.BG_CANVAS)
        self.transient(master)
        T.apply_window_icon(self)
        self.bind("<Escape>", lambda _e: self.destroy())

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
            text=f"FINDJOBS4ME  v{__version__}",
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 18, "bold"),
            anchor="w",
        ).pack(fill="x", padx=22, pady=(16, 2))
        ctk.CTkLabel(
            hdr,
            text="Free, local-first job search, offline scam checks, grounded resume tailor & application tracker.",
            text_color=T.TEXT_MUTED,
            font=ctk.CTkFont(T.FONT_UI, 12),
            anchor="w",
        ).pack(fill="x", padx=22, pady=(0, 14))

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=18, pady=12)
        body.grid_columnconfigure(0, weight=1)

        # Runtime Diagnostics card
        diag_card = ctk.CTkFrame(
            body,
            fg_color=T.BG_CARD,
            corner_radius=T.RADIUS_MD,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        diag_card.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        mode = "Standalone Windows Executable" if is_frozen() else "Python Desktop Runtime"
        diag_text = (
            f"Runtime : {mode}\n"
            f"Engine  : {engine_status}\n"
            f"Config  : {default_config_path()}\n"
            f"Data Dir: {config.data_dir()}"
        )
        ctk.CTkLabel(
            diag_card,
            text=diag_text,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_MONO, 11),
            anchor="w",
            justify="left",
        ).pack(fill="x", padx=14, pady=12)

        # Shortcuts card
        sc_card = ctk.CTkFrame(
            body,
            fg_color=T.BG_CARD,
            corner_radius=T.RADIUS_MD,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        sc_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(
            sc_card,
            text="KEYBOARD SHORTCUTS",
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            anchor="w",
        ).pack(fill="x", padx=14, pady=(12, 6))

        shortcuts = [
            ("F5  /  Ctrl+R", "Reload live jobs from all configured portals"),
            ("Ctrl+F", "Jump to keyword search filter"),
            ("Ctrl+O", "Upload a new resume (PDF / DOCX / TXT)"),
            ("Ctrl+Shift+V", "Open Check a Job (scam check & resume fit)"),
            ("Ctrl+,", "Open Settings (API keys, boards, scoring)"),
            ("Esc", "Close active modal window"),
        ]
        for keys, desc in shortcuts:
            line = ctk.CTkFrame(sc_card, fg_color="transparent")
            line.pack(fill="x", padx=14, pady=2)
            ctk.CTkLabel(
                line,
                text=keys,
                width=120,
                text_color=T.BADGE_HIGH_FG,
                font=ctk.CTkFont(T.FONT_MONO, 11, "bold"),
                anchor="w",
            ).pack(side="left")
            ctk.CTkLabel(
                line,
                text=desc,
                text_color=T.TEXT_SECONDARY,
                font=ctk.CTkFont(T.FONT_UI, 12),
                anchor="w",
            ).pack(side="left", padx=(8, 0))
        ctk.CTkFrame(sc_card, height=8, fg_color="transparent").pack()

        # Footer
        footer = ctk.CTkFrame(
            self,
            fg_color=T.BG_SIDEBAR,
            corner_radius=0,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        footer.grid(row=2, column=0, sticky="ew")

        left_btns = ctk.CTkFrame(footer, fg_color="transparent")
        left_btns.pack(side="left", padx=18, pady=12)

        guide_path = resolve_asset("HOW_TO_USE.html")
        ctk.CTkButton(
            left_btns,
            text="Open User Guide",
            width=128,
            height=32,
            corner_radius=T.RADIUS_MD,
            fg_color=T.CTA_PRIMARY_BG,
            hover_color=T.CTA_PRIMARY_HOVER,
            text_color=T.CTA_PRIMARY_TEXT,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            command=lambda p=guide_path: self._open_guide(p),
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            left_btns,
            text="Open Logs",
            width=92,
            height=32,
            corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_SECONDARY_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_SECONDARY_BORDER,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 12),
            command=lambda: open_path_in_os(config.logs_dir()),
        ).pack(side="left", padx=(0, 8))

        self.update_btn = ctk.CTkButton(
            left_btns,
            text="Check Updates",
            width=116,
            height=32,
            corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_SECONDARY_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_SECONDARY_BORDER,
            text_color=T.BADGE_INFO_FG,
            font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
            command=self._check_updates,
        )
        self.update_btn.pack(side="left")

        ctk.CTkButton(
            footer,
            text="Close",
            width=76,
            height=32,
            corner_radius=T.RADIUS_MD,
            fg_color=T.BTN_GHOST_BG,
            hover_color=T.BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=T.BTN_GHOST_BORDER,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_UI, 12),
            command=self.destroy,
        ).pack(side="right", padx=18, pady=12)

    def _check_updates(self) -> None:
        self.update_btn.configure(state="disabled", text="Checking…")

        def _worker() -> None:
            url = "https://api.github.com/repos/lamarulife-ai/FindJobs4me/releases/latest"
            try:
                resp = httpx.get(url, timeout=8.0, headers={"Accept": "application/vnd.github+json"})
                if resp.status_code == 200:
                    data = json.loads(resp.text)
                    tag = str(data.get("tag_name") or "").lstrip("vV").strip()
                    rel_url = str(data.get("html_url") or "https://github.com/lamarulife-ai/FindJobs4me/releases/latest")
                    if tag and tag != __version__:
                        msg = ("new", tag, rel_url)
                    else:
                        msg = ("current", tag or __version__, rel_url)
                elif resp.status_code == 404:
                    msg = ("current", __version__, "https://github.com/lamarulife-ai/FindJobs4me/releases")
                else:
                    msg = ("err", f"HTTP {resp.status_code}", "")
            except Exception as exc:
                msg = ("err", type(exc).__name__, "")

            def _apply() -> None:
                if not self.winfo_exists():
                    return
                self.update_btn.configure(state="normal", text="Check Updates")
                kind, val, link = msg
                if kind == "new":
                    if messagebox.askyesno(
                        "Update Available",
                        f"FindJobs4me v{val} is available (you have v{__version__}).\n\nOpen the release page?",
                        parent=self,
                    ):
                        safe_open_url(link)
                elif kind == "current":
                    messagebox.showinfo(
                        "Up to Date",
                        f"You are running the latest version (FindJobs4me v{__version__}).",
                        parent=self,
                    )
                else:
                    messagebox.showinfo(
                        "Update Check",
                        f"Could not check for updates right now ({val}).",
                        parent=self,
                    )

            try:
                self.after(0, _apply)
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _open_guide(self, guide_path: Path) -> None:
        if not open_path_in_os(guide_path):
            messagebox.showinfo(
                "User Guide",
                "HOW_TO_USE.html was not found next to the application.",
                parent=self,
            )
