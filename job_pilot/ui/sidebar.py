"""Sidebar construction for the FindJobs4me main window."""

from __future__ import annotations

import customtkinter as ctk

from job_pilot.regions import ALL_STATES, HOME_STATE_EQUAL
from job_pilot.ui import theme as T
from job_pilot.ui.paste_job import PasteJobModal


def _add_sidebar_field(parent, start_row: int, label: str, placeholder: str) -> ctk.CTkEntry:
    ctk.CTkLabel(
        parent,
        text=label,
        text_color=T.TEXT_MUTED,
        font=ctk.CTkFont(T.FONT_UI, 11),
        anchor="w",
    ).grid(row=start_row, column=0, sticky="ew", padx=6, pady=(6, 2))
    ent = ctk.CTkEntry(
        parent,
        height=30,
        placeholder_text=placeholder,
        fg_color=T.BG_INPUT,
        border_color=T.BORDER_DEFAULT,
        text_color=T.TEXT_PRIMARY,
        corner_radius=T.RADIUS_SM,
        font=ctk.CTkFont(T.FONT_UI, 12),
    )
    ent.grid(row=start_row + 1, column=0, sticky="ew", padx=6)
    return ent


def _make_stat_cell(parent, col: int, num: str, caption: str, color: str | tuple[str, str]) -> ctk.CTkLabel:
    cell = ctk.CTkFrame(parent, fg_color="transparent")
    cell.grid(row=0, column=col, pady=(8, 4))
    val_lbl = ctk.CTkLabel(
        cell,
        text=num,
        text_color=color,
        font=ctk.CTkFont(T.FONT_UI, 18, "bold"),
    )
    val_lbl.pack()
    ctk.CTkLabel(
        cell,
        text=caption,
        text_color=T.TEXT_MUTED,
        font=ctk.CTkFont(T.FONT_UI, 10, "bold"),
    ).pack()
    return val_lbl


def build_sidebar(app) -> None:
    """Build the fixed left sidebar onto the given app window instance."""
    app.sidebar = ctk.CTkFrame(
        app,
        width=300,
        fg_color=T.BG_SIDEBAR,
        corner_radius=0,
        border_width=1,
        border_color=T.BORDER_SUBTLE,
    )
    app.sidebar.grid(row=0, column=0, sticky="nsew")
    app.sidebar.grid_propagate(False)
    app.sidebar.grid_columnconfigure(0, weight=1)
    app.sidebar.grid_rowconfigure(2, weight=1)

    # --- Brand Header + Dark / White Theme Switcher ---
    brand = ctk.CTkFrame(app.sidebar, fg_color="transparent")
    brand.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 10))
    brand.grid_columnconfigure(0, weight=1)

    brand_top = ctk.CTkFrame(brand, fg_color="transparent")
    brand_top.grid(row=0, column=0, sticky="ew")
    brand_top.grid_columnconfigure(0, weight=1)

    ctk.CTkLabel(
        brand_top,
        text="FINDJOBS4ME",
        text_color=T.TEXT_PRIMARY,
        font=ctk.CTkFont(T.FONT_UI, 15, "bold"),
        anchor="w",
    ).grid(row=0, column=0, sticky="w")

    app.theme_selector = ctk.CTkSegmentedButton(
        brand_top,
        values=["Dark", "White"],
        width=108,
        height=26,
        corner_radius=8,
        selected_color=T.CTA_PRIMARY_BG,
        selected_hover_color=T.CTA_PRIMARY_HOVER,
        unselected_color=T.BG_SUBTLE_PILL,
        unselected_hover_color=T.BTN_SECONDARY_HOVER,
        text_color=T.TEXT_PRIMARY,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=app._on_theme_changed,
    )
    app.theme_selector.set("White" if app.config.theme == "light" else "Dark")
    app.theme_selector.grid(row=0, column=1, sticky="e")
    app._style_segmented_widget(app.theme_selector)

    app.engine_badge = ctk.CTkLabel(
        brand,
        text="Initializing Needle 2 (45M CQ2)…",
        text_color=T.BADGE_HIGH_FG,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        anchor="w",
    )
    app.engine_badge.grid(row=1, column=0, sticky="ew", pady=(6, 0))

    # --- Primary Upload Box ---
    upload_card = ctk.CTkFrame(
        app.sidebar,
        fg_color=T.BG_CARD,
        corner_radius=T.RADIUS_LG,
        border_width=1,
        border_color=T.BORDER_SUBTLE,
    )
    upload_card.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 10))

    app.upload_btn = ctk.CTkButton(
        upload_card,
        text="Upload Resume (PDF / DOCX)",
        height=38,
        corner_radius=T.RADIUS_MD,
        fg_color=T.CTA_PRIMARY_BG,
        hover_color=T.CTA_PRIMARY_HOVER,
        text_color=T.CTA_PRIMARY_TEXT,
        font=ctk.CTkFont(T.FONT_UI, 13, "bold"),
        command=app._on_upload_resume_clicked,
    )
    app.upload_btn.pack(fill="x", padx=14, pady=(12, 8))

    sub_upload_row = ctk.CTkFrame(upload_card, fg_color="transparent")
    sub_upload_row.pack(fill="x", padx=14, pady=(0, 10))

    app.resume_file_lbl = ctk.CTkLabel(
        sub_upload_row,
        text="No resume loaded yet",
        text_color=T.TEXT_MUTED,
        font=ctk.CTkFont(T.FONT_UI, 11),
        anchor="w",
    )
    app.resume_file_lbl.pack(side="left", fill="x", expand=True)

    app.sample_btn = ctk.CTkButton(
        sub_upload_row,
        text="Load Sample PDF",
        width=108,
        height=24,
        corner_radius=6,
        fg_color=T.BTN_SECONDARY_BG,
        hover_color=T.BTN_SECONDARY_HOVER,
        border_width=1,
        border_color=T.BTN_SECONDARY_BORDER,
        text_color=T.TEXT_SECONDARY,
        font=ctk.CTkFont(T.FONT_UI, 11),
        command=app._on_load_sample_clicked,
    )
    app.sample_btn.pack(side="right")

    tools_row = ctk.CTkFrame(upload_card, fg_color="transparent")
    tools_row.pack(fill="x", padx=14, pady=(0, 6))
    tools_row.grid_columnconfigure((0, 1), weight=1)

    ctk.CTkButton(
        tools_row,
        text="Check a Job",
        height=28,
        corner_radius=T.RADIUS_SM,
        fg_color=T.BTN_SECONDARY_BG,
        hover_color=T.BTN_SECONDARY_HOVER,
        border_width=1,
        border_color=T.BORDER_STRONG,
        text_color=T.TEXT_PRIMARY,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=lambda: PasteJobModal(app),
    ).grid(row=0, column=0, sticky="ew", padx=(0, 4))

    app.resume_audit_btn = ctk.CTkButton(
        tools_row,
        text="Resume Audit",
        height=28,
        corner_radius=T.RADIUS_SM,
        fg_color=T.BTN_SECONDARY_BG,
        hover_color=T.BTN_SECONDARY_HOVER,
        border_width=1,
        border_color=T.BORDER_STRONG,
        text_color=T.BADGE_HIGH_FG,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=app._on_resume_audit_clicked,
    )
    app.resume_audit_btn.grid(row=0, column=1, sticky="ew", padx=(4, 0))

    app.add_manual_btn = ctk.CTkButton(
        upload_card,
        text="+ Add External Job / Referral",
        height=26,
        corner_radius=T.RADIUS_SM,
        fg_color=T.BTN_GHOST_BG,
        hover_color=T.BTN_SECONDARY_HOVER,
        border_width=1,
        border_color=T.BORDER_SUBTLE,
        text_color=T.TEXT_SECONDARY,
        font=ctk.CTkFont(T.FONT_UI, 11),
        command=app._on_add_manual_job_clicked,
    )
    app.add_manual_btn.pack(fill="x", padx=14, pady=(0, 10))

    # --- Extracted Candidate Profile (Scrollable & Editable) ---
    prof_scroll = ctk.CTkScrollableFrame(
        app.sidebar,
        fg_color="transparent",
        label_text="PROFILE & SCORING CONFIG",
        label_fg_color=T.BG_SURFACE,
        label_text_color=T.TEXT_MUTED,
        label_font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
    )
    prof_scroll.grid(row=2, column=0, sticky="nsew", padx=14, pady=(0, 8))
    prof_scroll.grid_columnconfigure(0, weight=1)

    app.role_entry = _add_sidebar_field(prof_scroll, 0, "Target Job Role", "e.g. Python Developer")
    app.years_entry = _add_sidebar_field(prof_scroll, 2, "Years of Experience", "e.g. 4")

    ctk.CTkLabel(
        prof_scroll,
        text="State Preference (Default: All Equal)",
        text_color=T.TEXT_MUTED,
        font=ctk.CTkFont(T.FONT_UI, 11),
        anchor="w",
    ).grid(row=4, column=0, sticky="ew", padx=6, pady=(6, 2))
    app.home_state_menu = ctk.CTkOptionMenu(
        prof_scroll,
        values=[HOME_STATE_EQUAL, *ALL_STATES],
        height=30,
        fg_color=T.BG_INPUT,
        button_color=T.BTN_SECONDARY_BORDER,
        button_hover_color=T.BORDER_STRONG,
        dropdown_fg_color=T.BG_SURFACE,
        dropdown_hover_color=T.BTN_SECONDARY_HOVER,
        dropdown_text_color=T.TEXT_PRIMARY,
        text_color=T.TEXT_PRIMARY,
        font=ctk.CTkFont(T.FONT_UI, 12),
        command=app._on_home_state_changed,
    )
    app.home_state_menu.set(app.profile.home_state)
    app.home_state_menu.grid(row=5, column=0, sticky="ew", padx=6)

    app.name_entry = _add_sidebar_field(prof_scroll, 6, "Candidate Name", "Full Name")
    app.email_entry = _add_sidebar_field(prof_scroll, 8, "Email", "you@example.com")
    app.phone_entry = _add_sidebar_field(prof_scroll, 10, "Phone", "+91 98765 43210")
    app.loc_entry = _add_sidebar_field(prof_scroll, 12, "Preferred City / State", "India")

    ctk.CTkLabel(
        prof_scroll,
        text="Skills (comma-separated)",
        text_color=T.TEXT_MUTED,
        font=ctk.CTkFont(T.FONT_UI, 11),
        anchor="w",
    ).grid(row=14, column=0, sticky="ew", padx=6, pady=(8, 2))

    app.skills_box = ctk.CTkTextbox(
        prof_scroll,
        height=68,
        fg_color=T.BG_INPUT,
        border_width=1,
        border_color=T.BORDER_DEFAULT,
        text_color=T.TEXT_PRIMARY,
        corner_radius=T.RADIUS_SM,
        font=ctk.CTkFont(T.FONT_UI, 12),
        wrap="word",
    )
    app.skills_box.grid(row=15, column=0, sticky="ew", padx=6, pady=(0, 8))

    app.remote_var = ctk.BooleanVar(value=False)
    app.remote_switch = ctk.CTkSwitch(
        prof_scroll,
        text="India Remote Roles Only",
        variable=app.remote_var,
        text_color=T.TEXT_SECONDARY,
        progress_color=T.BADGE_HIGH_FG,
        font=ctk.CTkFont(T.FONT_UI, 12),
    )
    app.remote_switch.grid(row=16, column=0, sticky="w", padx=6, pady=(4, 10))

    app.copy_kit_var = ctk.BooleanVar(value=bool(app.config.copy_apply_kit))
    app.copy_kit_switch = ctk.CTkSwitch(
        prof_scroll,
        text="Copy Apply Kit when applying",
        variable=app.copy_kit_var,
        text_color=T.TEXT_SECONDARY,
        progress_color=T.BADGE_HIGH_FG,
        font=ctk.CTkFont(T.FONT_UI, 12),
        command=app._on_copy_kit_toggled,
    )
    app.copy_kit_switch.grid(row=17, column=0, sticky="w", padx=6, pady=(0, 10))

    app.search_btn = ctk.CTkButton(
        prof_scroll,
        text="Search Jobs (Use Cache)",
        height=34,
        corner_radius=T.RADIUS_MD,
        fg_color=T.BTN_SECONDARY_BG,
        hover_color=T.BTN_SECONDARY_HOVER,
        border_width=1,
        border_color=T.BORDER_STRONG,
        text_color=T.TEXT_PRIMARY,
        font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
        command=lambda: app._on_reload_jobs_clicked(bypass_cache=False),
    )
    app.search_btn.grid(row=18, column=0, sticky="ew", padx=6, pady=(2, 8))

    # --- Bottom Tracker Stats, CSV Export & Privacy Delete ---
    stats_box = ctk.CTkFrame(
        app.sidebar,
        fg_color=T.BG_SURFACE_ALT,
        corner_radius=0,
        border_width=1,
        border_color=T.BORDER_SUBTLE,
    )
    stats_box.grid(row=3, column=0, sticky="ew")
    stats_box.grid_columnconfigure((0, 1, 2), weight=1)

    app.stat_queued_lbl = _make_stat_cell(stats_box, 0, "0", "QUEUED", T.TEXT_PRIMARY)
    app.stat_applied_lbl = _make_stat_cell(stats_box, 1, "0", "TRACKED", T.BADGE_HIGH_FG)
    app.stat_skipped_lbl = _make_stat_cell(stats_box, 2, "0", "SKIPPED", T.TEXT_MUTED)

    footer_actions = ctk.CTkFrame(stats_box, fg_color="transparent")
    footer_actions.grid(row=1, column=0, columnspan=3, sticky="ew", padx=14, pady=(2, 12))
    footer_actions.grid_columnconfigure((0, 1), weight=1)

    ctk.CTkButton(
        footer_actions,
        text="Export CSV",
        height=28,
        corner_radius=T.RADIUS_SM,
        fg_color=T.BTN_GHOST_BG,
        hover_color=T.BTN_SECONDARY_HOVER,
        border_width=1,
        border_color=T.BORDER_SUBTLE,
        text_color=T.TEXT_SECONDARY,
        font=ctk.CTkFont(T.FONT_UI, 11),
        command=app._export_csv,
    ).grid(row=0, column=0, sticky="ew", padx=(0, 6))

    app.delete_data_btn = ctk.CTkButton(
        footer_actions,
        text="Delete All My Data",
        height=28,
        corner_radius=T.RADIUS_SM,
        fg_color=T.BTN_GHOST_BG,
        hover_color=T.BADGE_SKIPPED_BG,
        border_width=1,
        border_color=T.BORDER_SUBTLE,
        text_color=T.BADGE_SKIPPED_FG,
        font=ctk.CTkFont(T.FONT_UI, 11, "bold"),
        command=app._on_delete_all_data_clicked,
    )
    app.delete_data_btn.grid(row=0, column=1, sticky="ew")
