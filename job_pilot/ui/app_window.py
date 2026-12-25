"""Main CustomTkinter desktop workstation window for FindJobs4me."""

from __future__ import annotations

import queue
import re
import shutil
import threading
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog

import customtkinter as ctk

from job_pilot import __version__
from job_pilot.applicator import ApprovedApplicationExecutor
from job_pilot.config import AppConfig, load_config, resolve_asset, save_config
from job_pilot.database import JobPilotDatabase
from job_pilot.logging_setup import get_logger, setup_logging
from job_pilot.models import CandidateProfile, JobOpportunity
from job_pilot.needle_engine import Needle2Engine
from job_pilot.portals import WebJobSearchService, needs_full_jd, portal_links
from job_pilot.regions import (
    ALL_STATES,
    HOME_STATE_EQUAL,
    INDIA_REGION_SCOPES,
    SCOPE_ALL,
    classify_indian_region,
    matches_india_scope_or_global_remote,
)
from job_pilot.relevance import DATE_FILTERS, is_within_days
from job_pilot.resume_tailor import ResumeTailorService
from job_pilot.scoring import extract_jd_experience_range, score_job
from job_pilot.ui import theme as T
from job_pilot.ui.career_tools import (
    AddApplicationModal,
    OutreachTemplatesModal,
    ResumeAuditModal,
)
from job_pilot.ui.components import (
    FullJDModal,
    JobCard,
    PortalLinksModal,
    ReviewProfileModal,
    TailorResumeModal,
)
from job_pilot.ui.paste_job import PasteJobModal
from job_pilot.ui.settings_modal import HelpAboutModal, PortalHealthModal, SettingsModal
from job_pilot.ui.sidebar import build_sidebar
from job_pilot.ui.stage import build_main_stage


class FindJobs4meApp(ctk.CTk):
    """Editorial dark-mode Windows Tkinter/CustomTkinter desktop app powered by Needle 2."""

    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or load_config()
        ctk.set_appearance_mode("light" if self.config.theme == "light" else "dark")
        super().__init__()
        setup_logging(self.config)
        self._logger = get_logger("job_pilot.ui")

        self.title(f"FindJobs4me v{__version__} — India & Worldwide Remote Job Finder")
        self._apply_saved_geometry()
        self.configure(fg_color=T.BG_CANVAS)
        T.apply_window_icon(self)

        # Core services
        self.db = JobPilotDatabase(config=self.config)
        self.needle = Needle2Engine(config=self.config)
        self.search_service = WebJobSearchService(config=self.config)
        self.applicator = ApprovedApplicationExecutor()
        self.tailor_service = ResumeTailorService(config=self.config)

        self._purge_non_india_queued_jobs()

        self.profile: CandidateProfile = self.db.load_profile() or CandidateProfile(home_state=self.config.home_state)
        self.profile.worldwide_remote = False  # Always start unchecked by default
        home_options = [HOME_STATE_EQUAL, *ALL_STATES]
        if not self.profile.home_state or self.profile.home_state not in home_options:
            self.profile.home_state = self.config.home_state if self.config.home_state in home_options else HOME_STATE_EQUAL
        if not self.profile.location or classify_indian_region(self.profile.location) is None:
            self.profile.location = "India"
        if self.profile.region_scope not in INDIA_REGION_SCOPES:
            self.profile.region_scope = SCOPE_ALL

        self._ui_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._cancel_search_event = threading.Event()
        self._poll_after_id: str | None = None
        self._filter_debounce_id: str | None = None
        self._closing = False
        self._search_days: int | None = None
        self._page_size: int = self.config.page_size
        self._visible_limit: int = self.config.page_size
        self._busy = False
        self._active_tab = "Job Queue"

        # Keyboard shortcuts & graceful shutdown
        self.bind("<F5>", lambda _e: self._on_reload_jobs_clicked())
        self.bind("<Control-r>", lambda _e: self._on_reload_jobs_clicked())
        self.bind("<Control-f>", self._on_focus_filter_shortcut)
        self.bind("<Control-o>", lambda _e: self._on_upload_resume_clicked())
        self.bind("<Control-comma>", lambda _e: self._on_settings_clicked())
        self.bind("<Control-Shift-V>", lambda _e: PasteJobModal(self))
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Root layout: Left Sidebar (col 0) + Main Stage (col 1)
        self.grid_columnconfigure(0, weight=0, minsize=300)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_main_stage()

        self._populate_sidebar_from_profile()
        self._refresh_saved_searches_menu()
        self._refresh_main_view()
        self._set_initial_status()

        # Start UI queue poller & background Needle 2 warmup
        self._poll_after_id = self.after(45, self._poll_queue)
        threading.Thread(target=self._warmup_worker, daemon=True).start()

    def _apply_saved_geometry(self) -> None:
        try:
            scale = max(1.0, float(self._get_window_scaling()))
        except Exception:
            scale = 1.0
        logical_sw = max(1024, int(self.winfo_screenwidth() / scale))
        logical_sh = max(640, int(self.winfo_screenheight() / scale))
        min_w = min(1040, max(920, logical_sw - 40))
        min_h = min(620, max(540, logical_sh - 80))
        self.minsize(min_w, min_h)

        max_w = max(min_w, logical_sw - 32)
        max_h = max(min_h, logical_sh - 76)
        geom = (self.config.window_geometry or "").strip()
        m = re.fullmatch(r"(\d{3,4})x(\d{3,4})(?:([+-]\d+)([+-]\d+))?", geom)
        if m:
            w = max(min_w, min(int(m.group(1)), max_w))
            h = max(min_h, min(int(m.group(2)), max_h))
            if m.group(3) and m.group(4):
                x = max(0, min(int(m.group(3)), max(0, logical_sw - 220)))
                y = max(0, min(int(m.group(4)), max(0, logical_sh - 160)))
                self.geometry(f"{w}x{h}+{x}+{y}")
                return
            self.geometry(f"{w}x{h}")
            return
        w = min(1360, max_w)
        h = min(840, max_h)
        x = max(8, (logical_sw - w) // 2)
        y = max(8, (logical_sh - h - 48) // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _set_initial_status(self) -> None:
        counts = self.db.get_counts()
        queued = counts.get("queued", 0)
        tracked = counts.get("tracked", 0)
        if queued or tracked:
            self.status_lbl.configure(
                text=f"Ready — {queued} queued · {tracked} tracked · Press F5 to refresh, Ctrl+F to filter, Ctrl+, for Settings."
            )
        self._update_health_button()

    def _on_focus_filter_shortcut(self, _event=None) -> str:
        self.filter_entry.focus_set()
        self.filter_entry.select_range(0, "end")
        return "break"

    def report_callback_exception(self, exc, val, tb) -> None:  # type: ignore[override]
        self._logger.exception("Unhandled UI callback error", exc_info=(exc, val, tb))
        try:
            messagebox.showerror(
                "FindJobs4me — Unexpected Error",
                f"An unexpected error occurred:\n{val}\n\nDetails were written to:\n{self.config.logs_dir() / 'job_pilot.log'}",
                parent=self,
            )
        except Exception:
            pass

    def _on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._cancel_search_event.set()
        if self._poll_after_id is not None:
            try:
                self.after_cancel(self._poll_after_id)
            except Exception:
                pass
            self._poll_after_id = None
        if self._filter_debounce_id is not None:
            try:
                self.after_cancel(self._filter_debounce_id)
            except Exception:
                pass
            self._filter_debounce_id = None
        try:
            self._sync_profile_from_sidebar()
        except Exception:
            pass
        try:
            geom = self.geometry()
            if geom and re.match(r"^\d+x\d+", geom):
                self.config.window_geometry = geom
                save_config(self.config)
        except Exception:
            pass
        try:
            self.search_service.close()
        except Exception:
            pass
        self.destroy()

    def _purge_non_india_queued_jobs(self) -> None:
        existing = self.db.list_jobs("queued")
        non_india_ids = [
            j.job_id
            for j in existing
            if classify_indian_region(j.location) is None and "remote" not in j.work_mode.lower()
        ]
        if not non_india_ids:
            return
        self.db.delete_queued_jobs_by_ids(non_india_ids)

    # =========================================================================
    # UI Construction
    # =========================================================================

    def _build_sidebar(self) -> None:
        build_sidebar(self)

    def _build_main_stage(self) -> None:
        build_main_stage(self)

    @staticmethod
    def _style_segmented_widget(widget: ctk.CTkSegmentedButton) -> None:
        try:
            for val, btn in widget._buttons_dict.items():
                btn.configure(
                    text_color=T.CTA_PRIMARY_TEXT if val == widget.get() else T.TEXT_SECONDARY
                )
        except Exception:
            pass

    def _style_segmented_text(self) -> None:
        self._style_segmented_widget(self.tab_selector)

    def _on_theme_changed(self, choice: str) -> None:
        """Switch live between Dark Obsidian and White (Light) themes and persist in config.toml."""
        mode = "light" if choice.strip().lower() in ("white", "light") else "dark"
        ctk.set_appearance_mode(mode)
        self.config.theme = mode
        try:
            save_config(self.config)
        except Exception:
            pass
        self._style_segmented_widget(self.theme_selector)
        self._style_segmented_text()
        self.status_lbl.configure(text=f"Theme switched to {'White (Light)' if mode == 'light' else 'Dark'} mode.")

    def _switch_tab(self, tab_name: str) -> None:
        self.tab_selector.set(tab_name)
        self._on_tab_changed(tab_name)

    def _reset_and_refresh(self) -> None:
        if self._filter_debounce_id is not None:
            try:
                self.after_cancel(self._filter_debounce_id)
            except Exception:
                pass
            self._filter_debounce_id = None
        self._visible_limit = self._page_size
        self._refresh_main_view()

    def _schedule_filter_refresh(self, delay_ms: int = 150) -> None:
        """Debounce keyword filter keystrokes so typing does not rebuild JobCards on every letter."""
        if self._filter_debounce_id is not None:
            try:
                self.after_cancel(self._filter_debounce_id)
            except Exception:
                pass
        self._filter_debounce_id = self.after(delay_ms, self._reset_and_refresh)

    # =========================================================================
    # State Sync & View Rendering
    # =========================================================================

    def _populate_sidebar_from_profile(self) -> None:
        p = self.profile
        self._set_entry(self.role_entry, p.primary_role)
        self._set_entry(self.years_entry, str(p.years_experience or 0))
        self._set_entry(self.name_entry, p.full_name)
        self._set_entry(self.email_entry, p.email)
        self._set_entry(self.phone_entry, p.phone)
        self._set_entry(self.loc_entry, p.location or "India")

        if p.home_state in (HOME_STATE_EQUAL, *ALL_STATES):
            self.home_state_menu.set(p.home_state)

        self.skills_box.delete("1.0", "end")
        if p.skills:
            self.skills_box.insert("1.0", ", ".join(p.skills))

        self.remote_var.set(bool(p.preferred_remote_only))
        self.worldwide_remote_var.set(bool(p.worldwide_remote))
        if p.region_scope in INDIA_REGION_SCOPES:
            self.location_filter_menu.set(p.region_scope)

        if p.resume_path:
            self.resume_file_lbl.configure(
                text=Path(p.resume_path).name[:26],
                text_color=T.BADGE_HIGH_FG,
            )
        else:
            self.resume_file_lbl.configure(text="No resume loaded yet", text_color=T.TEXT_MUTED)

    @staticmethod
    def _set_entry(entry: ctk.CTkEntry, value: str) -> None:
        entry.delete(0, "end")
        if value:
            entry.insert(0, value)

    def _sync_profile_from_sidebar(self) -> CandidateProfile:
        self.profile.primary_role = self.role_entry.get().strip()
        try:
            self.profile.years_experience = max(0, min(50, int(self.years_entry.get().strip() or "0")))
        except ValueError:
            self.profile.years_experience = 0
        self.profile.home_state = self.home_state_menu.get()
        self.profile.full_name = self.name_entry.get().strip()
        self.profile.email = self.email_entry.get().strip()
        self.profile.phone = self.phone_entry.get().strip()
        entered_loc = self.loc_entry.get().strip()
        default_loc = "India" if self.profile.home_state == HOME_STATE_EQUAL else f"{self.profile.home_state}, India"
        self.profile.location = entered_loc or default_loc
        self.profile.region_scope = self.location_filter_menu.get()
        raw_skills = self.skills_box.get("1.0", "end").strip()
        self.profile.skills = [s.strip() for s in raw_skills.split(",") if s.strip()]
        self.profile.preferred_remote_only = bool(self.remote_var.get())
        self.profile.worldwide_remote = bool(self.worldwide_remote_var.get())
        self.db.save_profile(self.profile)
        return self.profile

    def _on_home_state_changed(self, new_home_state: str) -> None:
        """Persist configurable home_state to config.toml and re-score cached jobs immediately."""
        self.profile.home_state = new_home_state
        self.config.home_state = new_home_state
        self.db.save_profile(self.profile)
        try:
            save_config(self.config)
        except Exception:
            pass
        # Re-score queued jobs using the new home state
        queued = self.db.list_jobs("queued")
        if queued:
            history_prefs = self.db.get_history_skill_preferences()
            for j in queued:
                score_job(j, self.profile, config=self.config, history_prefs=history_prefs)
            self.db.upsert_jobs(queued)
        self._refresh_main_view()
        self.status_lbl.configure(
            text=f"Home state updated to '{new_home_state}' — region scores recalculated."
        )

    def _update_counters_and_followups(self) -> None:
        counts = self.db.get_counts()
        self.stat_queued_lbl.configure(text=str(counts.get("queued", 0)))
        self.stat_applied_lbl.configure(text=str(counts.get("tracked", 0)))
        self.stat_skipped_lbl.configure(text=str(counts.get("skipped", 0)))

        due = self.db.get_due_followups()
        if due:
            names = ", ".join(f"{j.company} ({j.follow_up_date})" for j in due[:3])
            extra = f" +{len(due) - 3} more" if len(due) > 3 else ""
            self.followup_lbl.configure(text=f"Follow-up due ({len(due)}): {names}{extra}")
            self.followup_banner.grid(row=1, column=0, sticky="ew", padx=22, pady=(8, 0))
        else:
            self.followup_banner.grid_forget()

    def _refresh_saved_searches_menu(self) -> None:
        self._saved_searches = {s.name: s for s in self.db.list_saved_searches()}
        vals = ["Saved Searches…", *self._saved_searches.keys()]
        self.saved_search_menu.configure(values=vals)
        self.saved_search_menu.set("Saved Searches…")

    def _on_save_search_clicked(self) -> None:
        prof = self._sync_profile_from_sidebar()
        default_name = f"{prof.primary_role or 'Jobs'} - {self.location_filter_menu.get()}"
        name = simpledialog.askstring("Save Search", "Name for this search preset:", initialvalue=default_name, parent=self)
        if not name:
            return
        self.db.save_search(
            name=name,
            role_query=prof.primary_role or "Software Engineer",
            region_scope=self.location_filter_menu.get(),
            posted_filter=self.date_filter_menu.get(),
            job_type=self.job_type_menu.get(),
        )
        self._refresh_saved_searches_menu()
        self.status_lbl.configure(text=f"Saved search preset '{name}'.")

    def _on_apply_saved_search(self, selection: str) -> None:
        preset = self._saved_searches.get(selection)
        if not preset:
            return
        self._last_saved_search_name = preset.name
        self._set_entry(self.role_entry, preset.role_query)
        if preset.region_scope in INDIA_REGION_SCOPES:
            self.location_filter_menu.set(preset.region_scope)
        if preset.posted_filter in DATE_FILTERS:
            self.date_filter_menu.set(preset.posted_filter)
        self.job_type_menu.set(preset.job_type)
        self.saved_search_menu.set("Saved Searches…")
        self._on_reload_jobs_clicked(bypass_cache=False)

    def _on_delete_saved_search_clicked(self) -> None:
        if not self._saved_searches:
            self.status_lbl.configure(text="No saved searches to delete.")
            return
        names = list(self._saved_searches.keys())
        default_name = getattr(self, "_last_saved_search_name", "")
        if default_name not in self._saved_searches:
            default_name = names[0]
        choice = simpledialog.askstring(
            "Delete Saved Search",
            "Enter saved search name to delete:\n" + ", ".join(names),
            initialvalue=default_name,
            parent=self,
        )
        if not choice:
            return
        preset = self._saved_searches.get(choice.strip())
        if not preset:
            messagebox.showinfo("Not Found", f"No saved search named '{choice}'.", parent=self)
            return
        self.db.delete_saved_search(preset.search_id)
        self._refresh_saved_searches_menu()
        self.status_lbl.configure(text=f"Deleted saved search '{preset.name}'.")

    def _on_clear_filters_clicked(self) -> None:
        self.filter_entry.delete(0, "end")
        self.date_filter_menu.set("Any time")
        self.min_score_menu.set("All Matches")
        self.job_type_menu.set("IT first, then Non-IT")
        self.work_mode_menu.set("All Modes")
        self.sort_menu.set("Best Match")
        self.stage_filter_menu.set("All Stages")
        self.bookmarked_only_var.set(False)
        self.fresher_only_var.set(False)
        self._reset_and_refresh()
        self.status_lbl.configure(text="Filters reset.")

    def _on_resume_audit_clicked(self) -> None:
        prof = self._sync_profile_from_sidebar()
        ResumeAuditModal(self, profile=prof)

    def _on_add_manual_job_clicked(self) -> None:
        AddApplicationModal(
            self,
            default_followup_days=self.config.followup_default_days,
            on_submit=self._save_manual_job,
        )

    def _save_manual_job(self, data: dict[str, str]) -> None:
        job = self.db.add_manual_job(
            title=data["title"],
            company=data["company"],
            location=data["location"],
            work_mode=data["work_mode"],
            source=data["source"],
            apply_url=data["apply_url"],
            salary=data["salary"],
            status=data["status"],  # type: ignore[arg-type]
            notes=data["notes"],
            follow_up_date=data["follow_up_date"],
            auto_followup_days=self.config.followup_default_days,
        )
        score_job(
            job,
            self.profile,
            config=self.config,
            history_prefs=self.db.get_history_skill_preferences(),
        )
        self.db.upsert_jobs([job])
        target_tab = "Job Queue" if job.status == "queued" else "Applied History"
        self._switch_tab(target_tab)
        self.status_lbl.configure(text=f"Added '{job.title}' @ {job.company} ({job.status.upper()}).")

    def _toggle_bookmark(self, job: JobOpportunity) -> None:
        new_state = self.db.toggle_bookmark(job.job_id)
        self._refresh_main_view()
        verb = "Saved" if new_state else "Removed bookmark for"
        self.status_lbl.configure(text=f"{verb} '{job.title}' @ {job.company}.")

    def _open_outreach_modal(self, job: JobOpportunity, initial_tab: str = "Cover Note") -> None:
        prof = self._sync_profile_from_sidebar()
        OutreachTemplatesModal(self, profile=prof, job=job, initial_tab=initial_tab)

    def _on_settings_clicked(self) -> None:
        existing = getattr(self, "_settings_modal", None)
        if existing is not None and existing.winfo_exists():
            existing.deiconify()
            existing.lift()
            existing.focus_force()
            return
        self._settings_modal = SettingsModal(
            self,
            config=self.config,
            cache_stats_fn=self.search_service.cache.stats,
            on_clear_cache=self._clear_http_cache,
            on_save=self._apply_updated_config,
        )

    def _clear_http_cache(self) -> None:
        self.search_service.cache.clear()
        self.status_lbl.configure(text="HTTP response cache cleared and compacted.")

    def _apply_updated_config(self, updated: AppConfig) -> None:
        theme_changed = updated.theme != self.config.theme
        self.config = updated
        self._page_size = updated.page_size
        self._visible_limit = updated.page_size
        self.profile.home_state = updated.home_state
        self.copy_kit_var.set(bool(updated.copy_apply_kit))
        self.home_state_menu.set(updated.home_state)
        self.db.save_profile(self.profile)
        try:
            save_config(self.config)
        except Exception:
            pass
        if theme_changed:
            ctk.set_appearance_mode("light" if updated.theme == "light" else "dark")
            self.theme_selector.set("White" if updated.theme == "light" else "Dark")
            self._style_segmented_widget(self.theme_selector)
            self._style_segmented_text()
        self.search_service.update_config(self.config)
        queued = self.db.list_jobs("queued")
        if queued:
            history_prefs = self.db.get_history_skill_preferences()
            for j in queued:
                score_job(j, self.profile, config=self.config, history_prefs=history_prefs)
            self.db.upsert_jobs(queued)
        self._update_health_button()
        self._refresh_main_view()
        self.status_lbl.configure(
            text=f"Settings saved — {len(self.search_service.adapters)} active portal adapter(s), scores refreshed."
        )

    def _on_portal_health_clicked(self) -> None:
        PortalHealthModal(
            self,
            search_service=self.search_service,
            on_clear_cache=self._clear_http_cache,
            on_open_settings=self._on_settings_clicked,
        )

    def _on_help_clicked(self) -> None:
        HelpAboutModal(self, config=self.config, engine_status=self.needle.engine_status)

    def _update_health_button(self) -> None:
        health = self.search_service.last_portal_health
        if not health:
            n = len(self.search_service.adapters)
            self.health_btn.configure(text=f"Portals: {n} Ready", text_color=T.TEXT_SECONDARY)
            return
        ok = sum(1 for is_ok, _ in health.values() if is_ok)
        total = len(health)
        color = T.BADGE_HIGH_FG if ok == total else (T.BADGE_MID_FG if ok > 0 else T.BADGE_SKIPPED_FG)
        self.health_btn.configure(text=f"Portals: {ok}/{total} OK", text_color=color)

    def _on_tab_changed(self, tab_name: str) -> None:
        self._active_tab = tab_name
        self._visible_limit = self._page_size
        self._style_segmented_text()
        self._refresh_main_view()

    def _on_worldwide_remote_toggled(self) -> None:
        enabled = bool(self.worldwide_remote_var.get())
        self.profile.worldwide_remote = enabled
        self.db.save_profile(self.profile)
        self._visible_limit = self._page_size
        self._refresh_main_view()
        if enabled:
            self.status_lbl.configure(
                text="Filter enabled: Remote job around the world — click 'Reload Jobs' (F5) to fetch global remote openings."
            )
        else:
            self.status_lbl.configure(
                text=f"Switched back to India regional scope [{self.location_filter_menu.get()}]."
            )

    def _on_location_scope_changed(self, selected_scope: str) -> None:
        self.profile.region_scope = selected_scope
        self.db.save_profile(self.profile)
        self._visible_limit = self._page_size
        self._refresh_main_view()

        matching_cached = [
            j
            for j in self.db.list_jobs("queued")
            if matches_india_scope_or_global_remote(j.location, j.work_mode, selected_scope)
        ]
        if not matching_cached and not self._busy and (self.profile.primary_role or self.profile.skills):
            self._on_reload_jobs_clicked(bypass_cache=False)
        else:
            self.status_lbl.configure(
                text=f"Location Filter set to '{selected_scope}' — {len(matching_cached)} matching job(s)."
            )

    def _refresh_main_view(self) -> None:
        self._update_counters_and_followups()
        for child in self.feed_scroll.winfo_children():
            child.destroy()

        # Show contextual Stage filter only on Applied History tab
        if self._active_tab == "Applied History":
            if not self.stage_filter_wrap.winfo_ismapped():
                self.stage_filter_wrap.pack(side="left")
        else:
            if self.stage_filter_wrap.winfo_ismapped():
                self.stage_filter_wrap.pack_forget()

        if self._active_tab == "Needle 2 Trace":
            self.results_count_lbl.configure(text=f"{len(self.needle.traces)} trace(s)")
            self._render_trace_view()
            return

        status_map = {
            "Job Queue": "queued",
            "Applied History": "tracked",
            "Skipped": "skipped",
        }
        target_status = status_map.get(self._active_tab, "queued")
        jobs = self.db.list_jobs(target_status)

        selected_scope = self.location_filter_menu.get()
        kw = self.filter_entry.get().strip().lower()
        min_choice = self.min_score_menu.get()
        min_score = 70 if "70%" in min_choice else (50 if "50%" in min_choice else 0)
        max_days = DATE_FILTERS.get(self.date_filter_menu.get())
        type_choice = self.job_type_menu.get()
        mode_choice = self.work_mode_menu.get()
        stage_choice = self.stage_filter_menu.get().strip().lower()
        sort_choice = self.sort_menu.get()
        bookmarked_only = bool(self.bookmarked_only_var.get())
        fresher_only = bool(self.fresher_only_var.get())

        worldwide_remote = bool(self.worldwide_remote_var.get())
        filtered: list[JobOpportunity] = []
        for j in jobs:
            if bookmarked_only and not j.is_bookmarked:
                continue
            if mode_choice != "All Modes":
                wm_hay = f"{j.work_mode} {j.location}".lower()
                if mode_choice == "Remote" and "remote" not in wm_hay:
                    continue
                if mode_choice == "Hybrid" and "hybrid" not in wm_hay:
                    continue
                if mode_choice == "On-site" and "on-site" not in wm_hay and "onsite" not in wm_hay:
                    continue
            if fresher_only:
                exp_rng = extract_jd_experience_range(f"{j.title} {j.full_description}")
                if exp_rng is not None and exp_rng[0] > 2:
                    continue
                if any(tok in j.title.lower() for tok in ("senior", "sr.", "lead", "principal", "staff", "director", "architect")):
                    continue
            if target_status == "queued":
                if worldwide_remote:
                    if "remote" not in j.work_mode.lower() and "remote" not in j.location.lower():
                        continue
                elif not matches_india_scope_or_global_remote(j.location, j.work_mode, selected_scope):
                    continue
                if j.match_score < min_score:
                    continue
                if not is_within_days(j.published_at, max_days):
                    continue
            elif target_status == "tracked" and stage_choice != "all stages":
                if j.status.lower() != stage_choice:
                    continue
            if type_choice == "IT only" and j.category != "IT":
                continue
            if type_choice == "Non-IT only" and j.category == "IT":
                continue
            if kw:
                hay = (
                    f"{j.title} {j.company} {j.location} {j.source} {j.status} {j.notes} "
                    f"{' '.join(j.matched_skills)} {' '.join(j.tags)}"
                ).lower()
                if kw not in hay:
                    continue
            filtered.append(j)

        if sort_choice == "Newest First":
            filtered.sort(key=lambda j: (j.published_at or "", j.match_score), reverse=True)
        elif sort_choice == "Company A-Z":
            filtered.sort(key=lambda j: ((j.company or "").lower(), -j.match_score))
        elif target_status == "queued":
            if type_choice == "Non-IT only":
                filtered.sort(key=lambda j: -j.match_score)
            else:
                filtered.sort(key=lambda j: (j.category != "IT", -j.match_score))

        if not filtered:
            self.results_count_lbl.configure(text="0 jobs")
            self._render_empty_state(target_status, selected_scope)
            return

        visible_jobs = filtered[: self._visible_limit]
        if len(filtered) > len(visible_jobs):
            self.results_count_lbl.configure(text=f"Showing {len(visible_jobs)} of {len(filtered)}")
        else:
            self.results_count_lbl.configure(text=f"{len(filtered)} job{'s' if len(filtered) != 1 else ''}")

        for row_idx, job in enumerate(visible_jobs):
            card = JobCard(
                self.feed_scroll,
                job=job,
                on_view_full=self._open_full_jd,
                on_approve_apply=self._apply_to_job,
                on_skip=self._skip_job,
                on_requeue=self._requeue_job,
                on_tailor_resume=self._open_tailor_modal,
                on_update_tracking=self._update_job_tracking,
                on_toggle_bookmark=self._toggle_bookmark,
                on_outreach=self._open_outreach_modal,
                config=self.config,
            )
            card.grid(row=row_idx, column=0, sticky="ew", padx=10, pady=(0, 14))

        if len(filtered) > len(visible_jobs):
            remaining = len(filtered) - len(visible_jobs)
            ctk.CTkButton(
                self.feed_scroll,
                text=f"Load {min(self._page_size, remaining)} More Jobs ({remaining} remaining)",
                height=38,
                corner_radius=T.RADIUS_MD,
                fg_color=T.BTN_SECONDARY_BG,
                hover_color=T.BTN_SECONDARY_HOVER,
                border_width=1,
                border_color=T.BTN_SECONDARY_BORDER,
                text_color=T.TEXT_PRIMARY,
                font=ctk.CTkFont(T.FONT_UI, 12, "bold"),
                command=self._load_more_cards,
            ).grid(row=len(visible_jobs), column=0, pady=(4, 18))

    def _load_more_cards(self) -> None:
        self._visible_limit += self._page_size
        self._refresh_main_view()

    def _render_empty_state(self, status_bucket: str, selected_scope: str) -> None:
        box = ctk.CTkFrame(
            self.feed_scroll,
            fg_color=T.BG_CARD,
            corner_radius=T.RADIUS_LG,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        box.grid(row=0, column=0, sticky="ew", padx=40, pady=60)

        if status_bucket == "queued":
            has_profile = bool(self.profile.primary_role or self.profile.skills)
            if has_profile:
                headline = f"No Cached Jobs for '{selected_scope}' Matching Current Filters"
                sub = (
                    f"Click 'Reload Jobs' (or press F5) to search live portals in {selected_scope}, "
                    "or widen the Posted / Match / Keyword filters above."
                )
            else:
                headline = "Upload Your Resume to Review Profile & Discover India Jobs"
                sub = (
                    "1. Click 'Upload Resume (PDF / DOCX)' on the left (or 'Load Sample PDF').\n"
                    "2. Review your parsed role, years of experience, home state, and normalized skills.\n"
                    "3. Search official APIs + Indian portals with explainable 4-pillar scores & guarded resume tailoring."
                )
        elif status_bucket == "tracked":
            headline = "No Tracked Applications Yet"
            sub = "Jobs you apply to appear here—update stages (Interviewing, Offer, Rejected, Withdrawn) & follow-up reminders."
        else:
            headline = "No Skipped Jobs"
            sub = "Jobs you skip are archived here and can be moved back to the queue anytime."

        ctk.CTkLabel(
            box, text=headline, text_color=T.TEXT_PRIMARY, font=ctk.CTkFont(T.FONT_UI, 18, "bold")
        ).pack(padx=32, pady=(34, 10))
        ctk.CTkLabel(
            box, text=sub, text_color=T.TEXT_SECONDARY, font=ctk.CTkFont(T.FONT_UI, 13), justify="left"
        ).pack(padx=32, pady=(0, 22))

        if status_bucket == "queued" and (self.profile.primary_role or self.profile.skills):
            ctk.CTkButton(
                box,
                text=f"Reload Jobs for {selected_scope}",
                width=230,
                height=38,
                corner_radius=T.RADIUS_MD,
                fg_color=T.CTA_PRIMARY_BG,
                hover_color=T.CTA_PRIMARY_HOVER,
                text_color=T.CTA_PRIMARY_TEXT,
                font=ctk.CTkFont(T.FONT_UI, 13, "bold"),
                command=lambda: self._on_reload_jobs_clicked(bypass_cache=True),
            ).pack(pady=(0, 28))

    def _render_trace_view(self) -> None:
        hdr = ctk.CTkFrame(
            self.feed_scroll,
            fg_color=T.BG_CARD,
            corner_radius=T.RADIUS_MD,
            border_width=1,
            border_color=T.BADGE_MID_FG if self.needle.is_fallback else T.BORDER_SUBTLE,
        )
        hdr.grid(row=0, column=0, sticky="ew", padx=10, pady=(0, 12))
        mode_fg = T.BADGE_MID_FG if self.needle.is_fallback else T.BADGE_HIGH_FG
        health_str = self.search_service.format_health_summary() or "No portal calls yet"
        ctk.CTkLabel(
            hdr,
            text=(
                f"ENGINE: {self.needle.engine_status}   |   {len(self.needle.traces)} trace calls\n"
                f"PORTAL HEALTH: {health_str}"
            ),
            text_color=mode_fg,
            font=ctk.CTkFont(T.FONT_MONO, 12, "bold"),
            anchor="w",
            justify="left",
        ).pack(fill="x", padx=16, pady=12)

        log_box = ctk.CTkTextbox(
            self.feed_scroll,
            height=580,
            fg_color=T.BG_SURFACE_ALT,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(T.FONT_MONO, 12),
            wrap="word",
        )
        log_box.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 12))

        if not self.needle.traces:
            log_box.insert("1.0", "No Needle 2 trace entries yet. Upload a resume to watch live overlapping-chunk inference.")
        else:
            lines = [
                f"[{t.timestamp}] {t.operation}  ({t.latency_ms} ms • {t.engine_mode})\n"
                f"  IN : {t.input_preview}\n"
                f"  OUT: {t.output_summary}\n" + ("─" * 84)
                for t in self.needle.traces
            ]
            log_box.insert("1.0", "\n".join(lines))
        log_box.configure(state="disabled")

    # =========================================================================
    # User Actions & Background Workers
    # =========================================================================

    def _set_busy(self, busy: bool, message: str = "", cancellable: bool = False) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.upload_btn.configure(state=state)
        self.sample_btn.configure(state=state)
        self.search_btn.configure(state=state)
        self.reload_btn.configure(state=state, text="Reloading…" if busy else "Reload Jobs")

        if busy:
            self.progress_lbl.configure(text=message or "Processing with Needle 2…")
            self.cancel_search_btn.configure(
                state="normal" if cancellable else "disabled",
                text="Cancel",
            )
            self.progress_frame.grid(row=2, column=0, sticky="ew", padx=26, pady=(10, 0))
            self.progress_bar.start()
        else:
            self.progress_bar.stop()
            self.progress_frame.grid_forget()

    def _on_cancel_search_clicked(self) -> None:
        if not self._busy:
            return
        self._cancel_search_event.set()
        self.cancel_search_btn.configure(state="disabled", text="Stopping…")
        self.progress_lbl.configure(text="Cancelling search… finishing active requests.")
        self.status_lbl.configure(text="Cancelling search…")

    def _on_upload_resume_clicked(self) -> None:
        if self._busy:
            return
        file_path = filedialog.askopenfilename(
            title="Select Your Resume (PDF, DOCX, TXT)",
            filetypes=[
                ("Resume Documents", "*.pdf *.docx *.txt *.md"),
                ("PDF Files", "*.pdf"),
                ("Word Documents", "*.docx"),
                ("Text Files", "*.txt *.md"),
            ],
        )
        if not file_path:
            return
        self._start_resume_extract_only(Path(file_path))

    def _on_load_sample_clicked(self) -> None:
        if self._busy:
            return
        try:
            target = self.config.data_dir() / "sample_resume_alex_rivera.pdf"
            bundled = resolve_asset("sample_data/sample_resume_alex_rivera.pdf")
            if bundled.exists():
                shutil.copy2(bundled, target)
                sample_pdf = target
            else:
                from sample_data.generate_sample_resume import create_sample_resume

                sample_pdf = create_sample_resume(output_path=target)
            self._start_resume_extract_only(sample_pdf)
        except Exception as exc:
            messagebox.showerror("Sample Resume Error", f"Could not load sample resume:\n{exc}")

    def _start_resume_extract_only(self, resume_path: Path) -> None:
        """Step 1 of human-in-the-loop upload: parse resume, then pop up ReviewProfileModal before searching."""
        selected_scope = self.location_filter_menu.get()
        self._set_busy(True, f"Analyzing {resume_path.name} with overlapping micro-chunks…")
        threading.Thread(
            target=self._extract_resume_worker,
            args=(resume_path, selected_scope),
            daemon=True,
        ).start()

    def _extract_resume_worker(self, resume_path: Path, selected_scope: str) -> None:
        try:
            def report(msg: str) -> None:
                self._ui_queue.put(("progress", msg))

            prof = self.needle.analyze_resume(resume_path, progress_cb=report)
            prof.region_scope = selected_scope
            prof.home_state = self.config.home_state
            if not prof.location or classify_indian_region(prof.location) is None:
                prof.location = "India"
            self.db.save_profile(prof)
            self._ui_queue.put(("review_profile", prof))
        except Exception as exc:
            self._logger.exception("Resume extraction failed")
            self._ui_queue.put(("error", f"Resume analysis failed:\n{exc}"))

    def _on_profile_reviewed(self, prof: CandidateProfile, run_search: bool) -> None:
        self.profile = prof
        self.config.home_state = prof.home_state
        try:
            save_config(self.config)
        except Exception:
            pass
        self.db.save_profile(self.profile)
        self._populate_sidebar_from_profile()
        if run_search:
            self._on_reload_jobs_clicked(bypass_cache=False)
        else:
            self.status_lbl.configure(text="Profile saved. Click 'Reload Jobs' (F5) when ready to search.")

    def _on_reload_jobs_clicked(self, bypass_cache: bool = True) -> None:
        if self._busy:
            return
        prof = self._sync_profile_from_sidebar()
        self._search_days = DATE_FILTERS.get(self.date_filter_menu.get())
        if not prof.primary_role and not prof.skills:
            messagebox.showinfo(
                "Resume or Role Needed",
                "Please upload a resume first (or enter a Target Job Role / Skills on the left).",
            )
            return
        mode_txt = "live refresh" if bypass_cache else "cached/live"
        scope_label = "Worldwide Remote" if prof.worldwide_remote else prof.region_scope
        self._cancel_search_event.clear()
        self._set_busy(True, f"Searching portals [{scope_label}] ({mode_txt})…", cancellable=True)
        threading.Thread(
            target=self._search_only_worker,
            args=(prof, bypass_cache),
            daemon=True,
        ).start()

    def _warmup_worker(self) -> None:
        status = self.needle.warmup()
        self._ui_queue.put(("engine_status", status))

    def _summary(self, jobs: list[JobOpportunity], scope: str) -> str:
        it = sum(1 for j in jobs if j.category == "IT")
        health = self.search_service.format_health_summary()
        fb = " [FALLBACK PARSER]" if self.needle.is_fallback else ""
        return f"Loaded {len(jobs)} job(s) [{scope}] ({it} IT, {len(jobs) - it} Non-IT){fb}  |  {health}"

    def _search_only_worker(self, prof: CandidateProfile, bypass_cache: bool) -> None:
        try:
            def report(msg: str) -> None:
                self._ui_queue.put(("progress", msg))

            plan = self.needle.plan_web_search(prof)
            plan.posted_within_days = self._search_days
            plan.worldwide_remote = bool(prof.worldwide_remote)
            history_prefs = self.db.get_history_skill_preferences()

            jobs = self.search_service.search_jobs(
                plan,
                prof,
                progress_cb=report,
                bypass_cache=bypass_cache,
                history_prefs=history_prefs,
                cancel_event=self._cancel_search_event,
            )
            scope_label = "Worldwide Remote" if prof.worldwide_remote else prof.region_scope
            if self.search_service.last_was_cancelled:
                if jobs:
                    self.db.mark_existing_jobs_seen()
                    self.db.upsert_jobs(jobs)
                self._ui_queue.put(
                    ("pipeline_done", f"Search cancelled — kept existing queue ({len(jobs)} partial result(s)).")
                )
                return

            # Offline safety: never wipe cached queue if every portal failed with 0 results
            if not jobs and not self.search_service.last_had_healthy_portal:
                self._ui_queue.put(
                    (
                        "pipeline_done",
                        f"Offline or all portals unreachable [{scope_label}] — kept your existing cached jobs.",
                    )
                )
                return

            self.db.mark_existing_jobs_seen()
            self.db.clear_queued_jobs()
            if jobs:
                self.needle.enrich_jobs_with_jd_briefs(jobs, max_enrich=6, progress_cb=report)
                self.db.upsert_jobs(jobs)

            self._ui_queue.put(("pipeline_done", self._summary(jobs, scope_label)))
        except Exception as exc:
            self._logger.exception("Job reload failed")
            self._ui_queue.put(("error", f"Job reload failed:\n{exc}"))

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self._ui_queue.get_nowait()
                if kind == "engine_status":
                    color = T.BADGE_MID_FG if self.needle.is_fallback else T.BADGE_HIGH_FG
                    self.engine_badge.configure(text=str(payload), text_color=color)
                    if self.needle.is_fallback:
                        self.status_lbl.configure(
                            text=f"Notice: {payload} — heuristic extraction active (check Needle 2 Trace tab)."
                        )
                elif kind == "progress":
                    self.progress_lbl.configure(text=str(payload))
                    self.status_lbl.configure(text=str(payload))
                elif kind == "review_profile":
                    self._set_busy(False)
                    prof: CandidateProfile = payload  # type: ignore[assignment]
                    self.profile = prof
                    self._populate_sidebar_from_profile()
                    color = T.BADGE_MID_FG if self.needle.is_fallback else T.BADGE_HIGH_FG
                    self.engine_badge.configure(text=self.needle.engine_status, text_color=color)
                    ReviewProfileModal(
                        self,
                        profile=prof,
                        engine_status=self.needle.engine_status,
                        is_fallback=self.needle.is_fallback,
                        on_confirm=self._on_profile_reviewed,
                    )
                elif kind == "pipeline_done":
                    self._set_busy(False)
                    self._visible_limit = self._page_size
                    self.tab_selector.set("Job Queue")
                    self._active_tab = "Job Queue"
                    self._style_segmented_text()
                    self._update_health_button()
                    self._refresh_main_view()
                    self.status_lbl.configure(text=str(payload))
                elif kind == "full_jd_ready":
                    self._set_busy(False)
                    hydrated_job: JobOpportunity = payload  # type: ignore[assignment]
                    score_job(
                        hydrated_job,
                        self.profile,
                        config=self.config,
                        history_prefs=self.db.get_history_skill_preferences(),
                    )
                    self.db.upsert_jobs([hydrated_job])
                    self._refresh_main_view()
                    FullJDModal(
                        self,
                        job=hydrated_job,
                        on_approve_apply=self._apply_to_job,
                        on_skip=self._skip_job,
                        on_tailor_resume=self._open_tailor_modal,
                        on_outreach=self._open_outreach_modal,
                        config=self.config,
                    )
                elif kind == "error":
                    self._set_busy(False)
                    self.status_lbl.configure(text="Operation encountered an error.")
                    messagebox.showerror("FindJobs4me", str(payload))
        except queue.Empty:
            pass
        if not self._closing:
            self._poll_after_id = self.after(45, self._poll_queue)

    # =========================================================================
    # Job Card Callbacks
    # =========================================================================

    def _open_full_jd(self, job: JobOpportunity) -> None:
        if needs_full_jd(job) and not self._busy:
            self._set_busy(True, f"Fetching full Job Description for {job.title} @ {job.company}…")

            def _fetch_worker() -> None:
                updated = self.search_service.fetch_full_jd_if_needed(job)
                self._ui_queue.put(("full_jd_ready", updated))

            threading.Thread(target=_fetch_worker, daemon=True).start()
            return

        FullJDModal(
            self,
            job=job,
            on_approve_apply=self._apply_to_job,
            on_skip=self._skip_job,
            on_tailor_resume=self._open_tailor_modal,
            on_outreach=self._open_outreach_modal,
            config=self.config,
        )

    def _open_tailor_modal(self, job: JobOpportunity) -> None:
        prof = self._sync_profile_from_sidebar()
        TailorResumeModal(
            self,
            job=job,
            profile=prof,
            tailor_service=self.tailor_service,
            on_exported=self._on_tailored_resume_exported,
        )

    def _on_tailored_resume_exported(self, job: JobOpportunity, out_path: Path) -> None:
        job.tailored_resume_path = str(out_path)
        self.db.link_tailored_resume(job.job_id, out_path)
        self._refresh_main_view()
        self.status_lbl.configure(text=f"Tailored resume saved & linked to {job.company}: {out_path.name}")

    def _on_more_portals_clicked(self) -> None:
        prof = self._sync_profile_from_sidebar()
        scope = self.location_filter_menu.get()
        place = scope if scope in ALL_STATES else (prof.location or "India")
        if scope == SCOPE_ALL:
            place = "India"
        PortalLinksModal(
            self,
            prof.primary_role or "Software Engineer",
            place,
            portal_links(prof.primary_role or "Software Engineer", place),
        )

    def _on_copy_kit_toggled(self) -> None:
        """Persist the Apply Kit clipboard preference chosen in the sidebar."""
        self.config.copy_apply_kit = bool(self.copy_kit_var.get())
        try:
            save_config(self.config)
        except Exception:
            pass
        state = "enabled" if self.config.copy_apply_kit else "disabled"
        self.status_lbl.configure(text=f"Apply Kit clipboard copy {state}.")

    def _apply_to_job(self, job: JobOpportunity) -> None:
        res = self.applicator.open_portal(job, self.profile, copy_kit=bool(self.copy_kit_var.get()))
        if res.success:
            self.db.update_job_status(
                job.job_id,
                "applied",
                notes=f"[{res.mode_used}]",
                auto_followup_days=self.config.followup_default_days,
            )
            self._refresh_main_view()
        self.status_lbl.configure(text=res.message)

    def _update_job_tracking(self, job: JobOpportunity, new_status: str, notes: str, follow_up_date: str) -> None:
        self.db.update_job_status(
            job.job_id,
            new_status,  # type: ignore[arg-type]
            notes=notes,
            follow_up_date=follow_up_date,
            clear_notes=(notes == ""),
            clear_follow_up=(follow_up_date == ""),
        )
        self._refresh_main_view()
        fu_note = f" | Follow-up: {follow_up_date}" if follow_up_date else ""
        self.status_lbl.configure(text=f"Updated {job.company} → {new_status.upper()}{fu_note}")

    def _skip_job(self, job: JobOpportunity) -> None:
        self.db.update_job_status(job.job_id, "skipped", notes="Skipped by user")
        self._refresh_main_view()
        counts = self.db.get_counts()
        self.status_lbl.configure(
            text=f"Skipped '{job.title}' @ {job.company} — {counts.get('queued', 0)} job(s) left in queue."
        )

    def _requeue_job(self, job: JobOpportunity) -> None:
        self.db.update_job_status(job.job_id, "queued", notes="Moved back to queue")
        self._refresh_main_view()
        self.status_lbl.configure(text=f"Moved '{job.title}' @ {job.company} back to Job Queue.")

    def _export_csv(self) -> None:
        target = filedialog.asksaveasfilename(
            title="Export Tracked & Skipped Jobs CSV",
            defaultextension=".csv",
            initialfile="findjobs4me_job_applications.csv",
            filetypes=[("CSV Spreadsheet", "*.csv")],
        )
        if not target:
            return
        count = self.db.export_history_csv(Path(target))
        self.status_lbl.configure(text=f"Exported {count} tracked job decision(s) to {target}")
        messagebox.showinfo("Export Complete", f"Saved {count} job record(s) to:\n{target}")

    def _on_delete_all_data_clicked(self) -> None:
        confirmed = messagebox.askyesno(
            "Delete All My Data",
            "This will permanently delete your stored resume profile, job history, saved searches, "
            "HTTP cache, and generated tailored resumes.\n\nContinue?",
        )
        if not confirmed:
            return
        summary = self.db.delete_all_user_data(
            tailored_dir=self.config.tailored_dir(),
            cache_db_path=self.config.cache_db_path(),
        )
        self.profile = CandidateProfile(home_state=self.config.home_state)
        self.needle.traces.clear()
        self._populate_sidebar_from_profile()
        self._refresh_saved_searches_menu()
        self._refresh_main_view()
        self.status_lbl.configure(
            text=f"All local user data deleted ({summary['tailored_files_deleted']} tailored resume file(s) removed)."
        )
