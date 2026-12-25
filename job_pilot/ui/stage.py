"""Main stage (top bar, non-clipping 2-row filters, feed, progress + cancel, status + portal health) for FindJobs4me."""

from __future__ import annotations

import customtkinter as ctk

from job_pilot.regions import INDIA_REGION_SCOPES
from job_pilot.relevance import DATE_FILTERS
from job_pilot.ui import theme as T

SORT_OPTIONS: list[str] = ["Best Match", "Newest First", "Company A-Z"]
WORK_MODE_OPTIONS: list[str] = ["All Modes", "Remote", "Hybrid", "On-site"]
STAGE_FILTER_OPTIONS: list[str] = [
    "All Stages",
    "Applied",
    "Interviewing",
    "Offer",
    "Rejected",
    "Withdrawn",
]


def build_main_stage(app) -> None:
    """Build the right-hand main stage onto the given app window instance."""
    app.stage = ctk.CTkFrame(app, fg_color=T.BG_CANVAS, corner_radius=0)
    app.stage.grid(row=0, column=1, sticky="nsew")
    app.stage.grid_columnconfigure(0, weight=1)
    app.stage.grid_rowconfigure(3, weight=1)

    # --- Row 0: Clean 2-Band Header (Band 1: Tabs + Primary Actions | Band 2: 2-Row Filter Bar) ---
    topbar = ctk.CTkFrame(
        app.stage,
        fg_color=T.BG_SIDEBAR,
        corner_radius=0,
        border_width=1,
        border_color=T.BORDER_SUBTLE,
    )
    topbar.grid(row=0, column=0, sticky="ew")
    topbar.grid_columnconfigure(0, weight=1)

    # Band 1: Navigation tabs (left) + Worldwide Remote & Primary Actions (right)
    band1 = ctk.CTkFrame(topbar, fg_color="transparent")
    band1.grid(row=0, column=0, sticky="ew", padx=18, pady=(12, 8))
    band1.grid_columnconfigure(1, weight=1)

    app.tab_selector = ctk.CTkSegmentedButton(
        band1,
        values=["Job Queue", "Applied History", "Skipped", "Needle 2 Trace"],
        selected_color=T.CTA_PRIMARY_BG,
        selected_hover_color=T.CTA_PRIMARY_HOVER,
        unselected_color=T.BG_SUBTLE_PILL,
        unselected_hover_color=T.BTN_SECONDARY_HOVER,
        text_color=T.TEXT_PRIMARY,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        height=30,
        command=app._on_tab_changed,
    )
    app.tab_selector.set("Job Queue")
    app.tab_selector.grid(row=0, column=0, sticky="w")
    app._style_segmented_text()

    action_wrap = ctk.CTkFrame(band1, fg_color="transparent")
    action_wrap.grid(row=0, column=2, sticky="e")

    app.worldwide_remote_var = ctk.BooleanVar(value=False)
    app.worldwide_remote_chk = ctk.CTkCheckBox(
        action_wrap,
        text="Remote job around the world",
        variable=app.worldwide_remote_var,
        text_color=T.TEXT_PRIMARY,
        fg_color=T.CTA_PRIMARY_BG,
        checkmark_color=T.CTA_PRIMARY_TEXT,
        border_color=T.BORDER_STRONG,
        checkbox_width=18,
        checkbox_height=18,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=app._on_worldwide_remote_toggled,
    )
    app.worldwide_remote_chk.pack(side="left", padx=(0, 8))

    app.reload_btn = ctk.CTkButton(
        action_wrap,
        text="Reload Jobs",
        width=90,
        height=30,
        corner_radius=T.RADIUS_MD,
        fg_color=T.CTA_PRIMARY_BG,
        hover_color=T.CTA_PRIMARY_HOVER,
        text_color=T.CTA_PRIMARY_TEXT,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=lambda: app._on_reload_jobs_clicked(bypass_cache=True),
    )
    app.reload_btn.pack(side="left", padx=(0, 5))

    app.portals_btn = ctk.CTkButton(
        action_wrap,
        text="More Portals",
        width=86,
        height=30,
        corner_radius=T.RADIUS_MD,
        fg_color=T.BTN_SECONDARY_BG,
        hover_color=T.BTN_SECONDARY_HOVER,
        border_width=1,
        border_color=T.BTN_SECONDARY_BORDER,
        text_color=T.TEXT_PRIMARY,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=app._on_more_portals_clicked,
    )
    app.portals_btn.pack(side="left", padx=(0, 5))

    app.settings_btn = ctk.CTkButton(
        action_wrap,
        text="Settings",
        width=66,
        height=30,
        corner_radius=T.RADIUS_MD,
        fg_color=T.BTN_SECONDARY_BG,
        hover_color=T.BTN_SECONDARY_HOVER,
        border_width=1,
        border_color=T.BTN_SECONDARY_BORDER,
        text_color=T.TEXT_SECONDARY,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=app._on_settings_clicked,
    )
    app.settings_btn.pack(side="left")

    # Subtle hairline divider between Band 1 and Band 2
    ctk.CTkFrame(topbar, height=1, fg_color=T.BORDER_SUBTLE).grid(row=1, column=0, sticky="ew", padx=18)

    # Band 2: Clean 2-Row Non-Clipping Filter Bar
    filter_container = ctk.CTkFrame(topbar, fg_color="transparent")
    filter_container.grid(row=2, column=0, padx=18, pady=(8, 10), sticky="ew")
    filter_container.grid_columnconfigure(0, weight=1)

    def _menu(parent, values, width, command, initial):
        m = ctk.CTkOptionMenu(
            parent,
            values=values,
            width=width,
            height=30,
            fg_color=T.BTN_SECONDARY_BG,
            button_color=T.BTN_SECONDARY_BORDER,
            button_hover_color=T.BORDER_STRONG,
            dropdown_fg_color=T.BG_SURFACE,
            dropdown_hover_color=T.BTN_SECONDARY_HOVER,
            dropdown_text_color=T.TEXT_PRIMARY,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(T.FONT_UI, 12),
            command=command,
        )
        m.set(initial)
        return m

    def _label(parent, text):
        return ctk.CTkLabel(
            parent, text=text, text_color=T.TEXT_MUTED, font=ctk.CTkFont(T.FONT_UI, 11, "bold")
        )

    # Row 2A: Dropdown filters (Location, Posted, Type, Mode, Match, Sort, contextual Stage)
    row_a = ctk.CTkFrame(filter_container, fg_color="transparent")
    row_a.grid(row=0, column=0, sticky="ew", pady=(0, 6))

    _label(row_a, "Location").pack(side="left", padx=(0, 3))
    app.location_filter_menu = _menu(
        row_a, INDIA_REGION_SCOPES, 114, app._on_location_scope_changed, app.profile.region_scope
    )
    app.location_filter_menu.pack(side="left", padx=(0, 6))

    _label(row_a, "Posted").pack(side="left", padx=(0, 3))
    app.date_filter_menu = _menu(
        row_a, list(DATE_FILTERS.keys()), 108, lambda _v: app._reset_and_refresh(), "Any time"
    )
    app.date_filter_menu.pack(side="left", padx=(0, 6))

    _label(row_a, "Type").pack(side="left", padx=(0, 3))
    app.job_type_menu = _menu(
        row_a,
        ["IT first, then Non-IT", "IT only", "Non-IT only"],
        120,
        lambda _v: app._reset_and_refresh(),
        "IT first, then Non-IT",
    )
    app.job_type_menu.pack(side="left", padx=(0, 6))

    app.work_mode_menu = _menu(
        row_a,
        WORK_MODE_OPTIONS,
        92,
        lambda _v: app._reset_and_refresh(),
        "All Modes",
    )
    app.work_mode_menu.pack(side="left", padx=(0, 6))

    app.min_score_menu = _menu(
        row_a,
        ["All Matches", "50%+ Match", "70%+ Match"],
        88,
        lambda _v: app._reset_and_refresh(),
        "All Matches",
    )
    app.min_score_menu.pack(side="left", padx=(0, 6))

    _label(row_a, "Sort").pack(side="left", padx=(0, 3))
    app.sort_menu = _menu(
        row_a,
        SORT_OPTIONS,
        94,
        lambda _v: app._reset_and_refresh(),
        "Best Match",
    )
    app.sort_menu.pack(side="left", padx=(0, 6))

    # Contextual stage filter (packed only on Applied History tab)
    app.stage_filter_wrap = ctk.CTkFrame(row_a, fg_color="transparent")
    _label(app.stage_filter_wrap, "Stage").pack(side="left", padx=(0, 3))
    app.stage_filter_menu = _menu(
        app.stage_filter_wrap,
        STAGE_FILTER_OPTIONS,
        92,
        lambda _v: app._reset_and_refresh(),
        "All Stages",
    )
    app.stage_filter_menu.pack(side="left")

    # Row 2B: Expanding Search Box + Saved/Fresher toggles + Clear + Count + Saved Searches
    row_b = ctk.CTkFrame(filter_container, fg_color="transparent")
    row_b.grid(row=1, column=0, sticky="ew")
    row_b.grid_columnconfigure(0, weight=1)

    app.filter_entry = ctk.CTkEntry(
        row_b,
        width=140,
        height=30,
        placeholder_text="Filter title, company, city, skill… (Ctrl+F)",
        fg_color=T.BG_INPUT,
        border_color=T.BORDER_DEFAULT,
        text_color=T.TEXT_PRIMARY,
        font=ctk.CTkFont(T.FONT_UI, 12),
    )
    app.filter_entry.grid(row=0, column=0, sticky="ew", padx=(0, 6))
    app.filter_entry.bind("<KeyRelease>", lambda _e: app._schedule_filter_refresh())
    app.filter_entry.bind("<Return>", lambda _e: app._reset_and_refresh())

    app.bookmarked_only_var = ctk.BooleanVar(value=False)
    app.bookmarked_only_chk = ctk.CTkCheckBox(
        row_b,
        text="★ Saved",
        variable=app.bookmarked_only_var,
        text_color=T.BADGE_MID_FG,
        fg_color=T.CTA_PRIMARY_BG,
        checkmark_color=T.CTA_PRIMARY_TEXT,
        border_color=T.BORDER_STRONG,
        checkbox_width=16,
        checkbox_height=16,
        width=74,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=app._reset_and_refresh,
    )
    app.bookmarked_only_chk.grid(row=0, column=1, padx=(0, 6))

    app.fresher_only_var = ctk.BooleanVar(value=False)
    app.fresher_only_chk = ctk.CTkCheckBox(
        row_b,
        text="Fresher",
        variable=app.fresher_only_var,
        text_color=T.TEXT_SECONDARY,
        fg_color=T.CTA_PRIMARY_BG,
        checkmark_color=T.CTA_PRIMARY_TEXT,
        border_color=T.BORDER_STRONG,
        checkbox_width=16,
        checkbox_height=16,
        width=74,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=app._reset_and_refresh,
    )
    app.fresher_only_chk.grid(row=0, column=2, padx=(0, 6))

    app.clear_filter_btn = ctk.CTkButton(
        row_b,
        text="Clear",
        width=44,
        height=30,
        corner_radius=T.RADIUS_SM,
        fg_color=T.BTN_GHOST_BG,
        hover_color=T.BTN_SECONDARY_HOVER,
        border_width=1,
        border_color=T.BORDER_SUBTLE,
        text_color=T.TEXT_MUTED,
        font=ctk.CTkFont(T.FONT_UI, 11),
        command=app._on_clear_filters_clicked,
    )
    app.clear_filter_btn.grid(row=0, column=3, padx=(0, 6))

    app.results_count_lbl = ctk.CTkLabel(
        row_b,
        text="",
        fg_color=T.BG_SUBTLE_PILL,
        text_color=T.TEXT_SECONDARY,
        corner_radius=T.RADIUS_SM,
        font=ctk.CTkFont(T.FONT_MONO, 11),
        padx=8,
        pady=4,
    )
    app.results_count_lbl.grid(row=0, column=4, padx=(0, 6))

    app.saved_search_menu = ctk.CTkOptionMenu(
        row_b,
        values=["Saved Searches…"],
        width=118,
        height=30,
        fg_color=T.BG_INPUT,
        button_color=T.BTN_SECONDARY_BORDER,
        dropdown_fg_color=T.BG_SURFACE,
        dropdown_hover_color=T.BTN_SECONDARY_HOVER,
        dropdown_text_color=T.TEXT_PRIMARY,
        text_color=T.TEXT_SECONDARY,
        font=ctk.CTkFont(T.FONT_UI, 11),
        command=app._on_apply_saved_search,
    )
    app.saved_search_menu.grid(row=0, column=5, padx=(0, 5), sticky="e")

    ctk.CTkButton(
        row_b,
        text="Save",
        width=44,
        height=30,
        corner_radius=T.RADIUS_SM,
        fg_color=T.BTN_GHOST_BG,
        hover_color=T.BTN_SECONDARY_HOVER,
        border_width=1,
        border_color=T.BTN_SECONDARY_BORDER,
        text_color=T.TEXT_SECONDARY,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=app._on_save_search_clicked,
    ).grid(row=0, column=6, padx=(0, 4), sticky="e")

    app.delete_saved_btn = ctk.CTkButton(
        row_b,
        text="×",
        width=26,
        height=30,
        corner_radius=T.RADIUS_SM,
        fg_color=T.BTN_GHOST_BG,
        hover_color=T.BTN_GHOST_HOVER,
        border_width=1,
        border_color=T.BTN_SECONDARY_BORDER,
        text_color=T.TEXT_MUTED,
        font=ctk.CTkFont(T.FONT_UI, 13, "bold"),
        command=app._on_delete_saved_search_clicked,
    )
    app.delete_saved_btn.grid(row=0, column=7, sticky="e")

    # --- Row 1: Due Follow-Up Reminder Banner (Hidden unless reminders due) ---
    app.followup_banner = ctk.CTkFrame(
        app.stage,
        fg_color=T.BADGE_MID_BG,
        corner_radius=T.RADIUS_MD,
        border_width=1,
        border_color=T.BADGE_MID_FG,
    )
    app.followup_lbl = ctk.CTkLabel(
        app.followup_banner,
        text="",
        text_color=T.BADGE_MID_FG,
        font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
        anchor="w",
    )
    app.followup_lbl.pack(side="left", fill="x", expand=True, padx=14, pady=8)
    ctk.CTkButton(
        app.followup_banner,
        text="View Tracked",
        width=102,
        height=26,
        corner_radius=6,
        fg_color=T.BG_CANVAS,
        text_color=T.BADGE_MID_FG,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=lambda: app._switch_tab("Applied History"),
    ).pack(side="right", padx=12, pady=6)

    # --- Row 2: Dynamic Progress Banner with Cancel Button (Hidden when idle) ---
    app.progress_frame = ctk.CTkFrame(
        app.stage,
        fg_color=T.BG_SURFACE,
        corner_radius=T.RADIUS_MD,
        border_width=1,
        border_color=T.BORDER_DEFAULT,
    )
    app.progress_frame.grid_columnconfigure(0, weight=1)

    prog_top = ctk.CTkFrame(app.progress_frame, fg_color="transparent")
    prog_top.grid(row=0, column=0, sticky="ew", padx=16, pady=(8, 4))
    prog_top.grid_columnconfigure(0, weight=1)

    app.progress_lbl = ctk.CTkLabel(
        prog_top,
        text="Working…",
        text_color=T.TEXT_PRIMARY,
        font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
        anchor="w",
    )
    app.progress_lbl.grid(row=0, column=0, sticky="ew")

    app.cancel_search_btn = ctk.CTkButton(
        prog_top,
        text="Cancel",
        width=72,
        height=26,
        corner_radius=6,
        fg_color=T.BTN_GHOST_BG,
        hover_color=T.BADGE_SKIPPED_BG,
        border_width=1,
        border_color=T.BORDER_DEFAULT,
        text_color=T.BADGE_SKIPPED_FG,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=app._on_cancel_search_clicked,
    )
    app.cancel_search_btn.grid(row=0, column=1, padx=(10, 0), sticky="e")

    app.progress_bar = ctk.CTkProgressBar(
        app.progress_frame,
        mode="indeterminate",
        height=6,
        fg_color=T.BG_INPUT,
        progress_color=T.CTA_PRIMARY_BG,
    )
    app.progress_bar.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 10))

    # --- Row 3: Scrollable Main Feed ---
    app.feed_scroll = ctk.CTkScrollableFrame(
        app.stage,
        fg_color=T.BG_CANVAS,
        corner_radius=0,
    )
    app.feed_scroll.grid(row=3, column=0, sticky="nsew", padx=16, pady=10)
    app.feed_scroll.grid_columnconfigure(0, weight=1)

    # --- Row 4: Bottom Status & Clickable Portal Health Bar ---
    status_bar = ctk.CTkFrame(
        app.stage,
        height=36,
        fg_color=T.BG_SIDEBAR,
        corner_radius=0,
        border_width=1,
        border_color=T.BORDER_SUBTLE,
    )
    status_bar.grid(row=4, column=0, sticky="ew")
    status_bar.grid_columnconfigure(0, weight=1)

    app.status_lbl = ctk.CTkLabel(
        status_bar,
        text=(
            "Upload your resume to review profile & search live Indian jobs — "
            "or press F5 to reload."
        ),
        text_color=T.TEXT_SECONDARY,
        font=ctk.CTkFont(T.FONT_UI, 12),
        anchor="w",
    )
    app.status_lbl.grid(row=0, column=0, sticky="ew", padx=(18, 10), pady=6)

    app.health_btn = ctk.CTkButton(
        status_bar,
        text="Portal Health",
        width=126,
        height=24,
        corner_radius=6,
        fg_color=T.BG_SUBTLE_PILL,
        hover_color=T.BTN_SECONDARY_HOVER,
        border_width=1,
        border_color=T.BORDER_SUBTLE,
        text_color=T.TEXT_SECONDARY,
        font=ctk.CTkFont(T.FONT_MONO, 11),
        command=app._on_portal_health_clicked,
    )
    app.health_btn.grid(row=0, column=1, padx=(0, 6), pady=5, sticky="e")

    app.help_btn = ctk.CTkButton(
        status_bar,
        text="? Help",
        width=62,
        height=24,
        corner_radius=6,
        fg_color=T.BG_SUBTLE_PILL,
        hover_color=T.BTN_SECONDARY_HOVER,
        border_width=1,
        border_color=T.BORDER_SUBTLE,
        text_color=T.TEXT_SECONDARY,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=app._on_help_clicked,
    )
    app.help_btn.grid(row=0, column=2, padx=(0, 14), pady=5, sticky="e")
