"""Main stage (top bar, filters, feed, status bar) construction for the FindJobs4me window."""

from __future__ import annotations

import customtkinter as ctk

from job_pilot.regions import INDIA_REGION_SCOPES
from job_pilot.relevance import DATE_FILTERS
from job_pilot.ui import theme as T


def build_main_stage(app) -> None:
    """Build the right-hand main stage onto the given app window instance."""
    app.stage = ctk.CTkFrame(app, fg_color=T.BG_CANVAS, corner_radius=0)
    app.stage.grid(row=0, column=1, sticky="nsew")
    app.stage.grid_columnconfigure(0, weight=1)
    app.stage.grid_rowconfigure(3, weight=1)

    # --- Row 0: Clean 2-Band Header (Band 1: Tabs + Worldwide Remote + Reload | Band 2: Filters) ---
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
        font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
        height=34,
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
        font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
        command=app._on_worldwide_remote_toggled,
    )
    app.worldwide_remote_chk.pack(side="left", padx=(0, 12))

    app.reload_btn = ctk.CTkButton(
        action_wrap,
        text="Reload Jobs",
        width=112,
        height=34,
        corner_radius=T.RADIUS_MD,
        fg_color=T.CTA_PRIMARY_BG,
        hover_color=T.CTA_PRIMARY_HOVER,
        text_color=T.CTA_PRIMARY_TEXT,
        font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
        command=lambda: app._on_reload_jobs_clicked(bypass_cache=True),
    )
    app.reload_btn.pack(side="left", padx=(0, 8))

    app.portals_btn = ctk.CTkButton(
        action_wrap,
        text="More Portals",
        width=106,
        height=34,
        corner_radius=T.RADIUS_MD,
        fg_color=T.BTN_SECONDARY_BG,
        hover_color=T.BTN_SECONDARY_HOVER,
        border_width=1,
        border_color=T.BTN_SECONDARY_BORDER,
        text_color=T.TEXT_PRIMARY,
        font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
        command=app._on_more_portals_clicked,
    )
    app.portals_btn.pack(side="left")

    # Subtle hairline divider between Band 1 and Band 2
    ctk.CTkFrame(topbar, height=1, fg_color=T.BORDER_SUBTLE).grid(row=1, column=0, sticky="ew", padx=18)

    # Band 2: Clean non-clipping Filter Bar with expanding search entry
    filter_wrap = ctk.CTkFrame(topbar, fg_color="transparent")
    filter_wrap.grid(row=2, column=0, padx=18, pady=(8, 12), sticky="ew")
    filter_wrap.grid_columnconfigure(8, weight=1)

    def _menu(values, width, command, initial):
        m = ctk.CTkOptionMenu(
            filter_wrap,
            values=values,
            width=width,
            height=32,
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

    def _label(text):
        return ctk.CTkLabel(
            filter_wrap, text=text, text_color=T.TEXT_MUTED, font=ctk.CTkFont(T.FONT_UI, 11, "bold")
        )

    _label("Location").grid(row=0, column=0, padx=(0, 5), sticky="w")
    app.location_filter_menu = _menu(
        INDIA_REGION_SCOPES, 152, app._on_location_scope_changed, app.profile.region_scope
    )
    app.location_filter_menu.grid(row=0, column=1, padx=(0, 10), sticky="w")

    _label("Posted").grid(row=0, column=2, padx=(0, 5), sticky="w")
    app.date_filter_menu = _menu(
        list(DATE_FILTERS.keys()), 138, lambda _v: app._reset_and_refresh(), "Any time"
    )
    app.date_filter_menu.grid(row=0, column=3, padx=(0, 10), sticky="w")

    _label("Type").grid(row=0, column=4, padx=(0, 5), sticky="w")
    app.job_type_menu = _menu(
        ["IT first, then Non-IT", "IT only", "Non-IT only"],
        142,
        lambda _v: app._reset_and_refresh(),
        "IT first, then Non-IT",
    )
    app.job_type_menu.grid(row=0, column=5, padx=(0, 10), sticky="w")

    app.min_score_menu = _menu(
        ["All Matches", "50%+ Match", "70%+ Match"], 108, lambda _v: app._reset_and_refresh(), "All Matches"
    )
    app.min_score_menu.grid(row=0, column=6, padx=(0, 10), sticky="w")

    app.filter_entry = ctk.CTkEntry(
        filter_wrap,
        height=32,
        placeholder_text="Filter city, skill, title, company…",
        fg_color=T.BG_INPUT,
        border_color=T.BORDER_DEFAULT,
        text_color=T.TEXT_PRIMARY,
        font=ctk.CTkFont(T.FONT_UI, 12),
    )
    app.filter_entry.grid(row=0, column=8, sticky="ew", padx=(0, 10))
    app.filter_entry.bind("<KeyRelease>", lambda _e: app._reset_and_refresh())

    app.saved_search_menu = ctk.CTkOptionMenu(
        filter_wrap,
        values=["Saved Searches…"],
        width=136,
        height=32,
        fg_color=T.BG_INPUT,
        button_color=T.BTN_SECONDARY_BORDER,
        dropdown_fg_color=T.BG_SURFACE,
        dropdown_hover_color=T.BTN_SECONDARY_HOVER,
        dropdown_text_color=T.TEXT_PRIMARY,
        text_color=T.TEXT_SECONDARY,
        font=ctk.CTkFont(T.FONT_UI, 11),
        command=app._on_apply_saved_search,
    )
    app.saved_search_menu.grid(row=0, column=9, padx=(0, 6), sticky="e")

    ctk.CTkButton(
        filter_wrap,
        text="Save",
        width=58,
        height=32,
        corner_radius=T.RADIUS_SM,
        fg_color=T.BTN_GHOST_BG,
        hover_color=T.BTN_SECONDARY_HOVER,
        border_width=1,
        border_color=T.BTN_SECONDARY_BORDER,
        text_color=T.TEXT_SECONDARY,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=app._on_save_search_clicked,
    ).grid(row=0, column=10, sticky="e")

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

    # --- Row 2: Dynamic Progress Banner (Hidden when idle) ---
    app.progress_frame = ctk.CTkFrame(
        app.stage,
        fg_color=T.BG_SURFACE,
        corner_radius=T.RADIUS_MD,
        border_width=1,
        border_color=T.BORDER_DEFAULT,
    )
    app.progress_frame.grid_columnconfigure(0, weight=1)

    app.progress_lbl = ctk.CTkLabel(
        app.progress_frame,
        text="Working…",
        text_color=T.TEXT_PRIMARY,
        font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
        anchor="w",
    )
    app.progress_lbl.grid(row=0, column=0, sticky="ew", padx=16, pady=(10, 4))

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

    # --- Row 4: Bottom Status & Portal Health Bar ---
    status_bar = ctk.CTkFrame(
        app.stage,
        height=34,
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
    app.status_lbl.grid(row=0, column=0, sticky="ew", padx=20, pady=6)
