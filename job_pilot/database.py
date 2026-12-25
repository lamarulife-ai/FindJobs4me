"""Thread-safe SQLite persistence for candidate profile, rich job tracker, tailored resume links, saved searches, and privacy wipe."""

from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from job_pilot.config import AppConfig, load_config
from job_pilot.models import (
    TRACKED_APPLICATION_STATUSES,
    CandidateProfile,
    JobOpportunity,
    JobStatus,
    SavedSearch,
)


class JobPilotDatabase:
    """Local SQLite store preserving profile, jobs, extended application stages, follow-ups, and saved searches."""

    def __init__(self, db_path: Path | None = None, config: AppConfig | None = None) -> None:
        cfg = config or load_config()
        if db_path is not None:
            db_path.parent.mkdir(parents=True, exist_ok=True)
            self.db_path = db_path
        else:
            self.db_path = cfg.db_path()
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        """Commit/rollback the transaction and always close the handle (avoids Windows file locks)."""
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connection() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS candidate_profile (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    location TEXT NOT NULL,
                    work_mode TEXT NOT NULL,
                    source TEXT NOT NULL,
                    ats_type TEXT NOT NULL,
                    apply_url TEXT NOT NULL,
                    published_at TEXT NOT NULL,
                    salary TEXT NOT NULL,
                    tags_json TEXT NOT NULL,
                    brief_note TEXT NOT NULL,
                    needle_highlights_json TEXT NOT NULL,
                    full_description TEXT NOT NULL,
                    match_score INTEGER NOT NULL,
                    matched_skills_json TEXT NOT NULL,
                    missing_skills_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    applied_at TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS saved_searches (
                    search_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    role_query TEXT NOT NULL,
                    region_scope TEXT NOT NULL,
                    posted_filter TEXT NOT NULL DEFAULT 'Any time',
                    job_type TEXT NOT NULL DEFAULT 'IT first, then Non-IT',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
                CREATE INDEX IF NOT EXISTS idx_jobs_score ON jobs(match_score DESC);
                """
            )
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(jobs)").fetchall()}
            migrations: list[tuple[str, str]] = [
                ("category", "TEXT NOT NULL DEFAULT 'IT'"),
                ("source_links_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("score_breakdown_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("must_have_skills_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("nice_to_have_skills_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("tailored_resume_path", "TEXT NOT NULL DEFAULT ''"),
                ("follow_up_date", "TEXT NOT NULL DEFAULT ''"),
                ("is_new", "INTEGER NOT NULL DEFAULT 1"),
                ("is_bookmarked", "INTEGER NOT NULL DEFAULT 0"),
            ]
            for col_name, col_def in migrations:
                if col_name not in cols:
                    conn.execute(f"ALTER TABLE jobs ADD COLUMN {col_name} {col_def}")

    def save_profile(self, profile: CandidateProfile) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        payload = json.dumps(profile.to_dict(), ensure_ascii=False)
        with self._lock, self._connection() as conn:
            conn.execute(
                """
                INSERT INTO candidate_profile (id, payload_json, updated_at)
                VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (payload, now),
            )

    def load_profile(self) -> CandidateProfile | None:
        with self._lock, self._connection() as conn:
            row = conn.execute("SELECT payload_json FROM candidate_profile WHERE id = 1").fetchone()
            if not row:
                return None
            return CandidateProfile.from_dict(json.loads(row["payload_json"]))

    def mark_existing_jobs_seen(self) -> None:
        """Mark previously stored jobs as seen before a new search run so truly new listings carry the NEW badge."""
        with self._lock, self._connection() as conn:
            conn.execute("UPDATE jobs SET is_new = 0 WHERE is_new = 1")

    def upsert_jobs(self, jobs: list[JobOpportunity]) -> tuple[int, int]:
        """Insert new jobs (is_new=1) while preserving user status, notes, follow-up, and tailored resume links."""
        inserted = 0
        updated = 0
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connection() as conn:
            for job in jobs:
                existing = conn.execute(
                    """
                    SELECT status, applied_at, notes, tailored_resume_path, follow_up_date, is_new, is_bookmarked
                    FROM jobs WHERE job_id = ?
                    """,
                    (job.job_id,),
                ).fetchone()
                if existing:
                    job.status = existing["status"]
                    job.applied_at = existing["applied_at"]
                    job.notes = existing["notes"]
                    if not job.tailored_resume_path:
                        job.tailored_resume_path = existing["tailored_resume_path"]
                    if not job.follow_up_date:
                        job.follow_up_date = existing["follow_up_date"]
                    job.is_new = bool(existing["is_new"])
                    job.is_bookmarked = bool(existing["is_bookmarked"]) or bool(job.is_bookmarked)
                    updated += 1
                else:
                    job.is_new = True
                    inserted += 1

                conn.execute(
                    """
                    INSERT INTO jobs (
                        job_id, title, company, location, work_mode, source, ats_type,
                        apply_url, published_at, salary, tags_json, brief_note,
                        needle_highlights_json, full_description, match_score,
                        matched_skills_json, missing_skills_json, status,
                        applied_at, notes, updated_at, category,
                        source_links_json, score_breakdown_json,
                        must_have_skills_json, nice_to_have_skills_json,
                        tailored_resume_path, follow_up_date, is_new, is_bookmarked
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(job_id) DO UPDATE SET
                        title = excluded.title,
                        company = excluded.company,
                        location = excluded.location,
                        work_mode = excluded.work_mode,
                        source = excluded.source,
                        ats_type = excluded.ats_type,
                        apply_url = excluded.apply_url,
                        published_at = excluded.published_at,
                        salary = excluded.salary,
                        tags_json = excluded.tags_json,
                        brief_note = excluded.brief_note,
                        needle_highlights_json = excluded.needle_highlights_json,
                        full_description = excluded.full_description,
                        match_score = excluded.match_score,
                        matched_skills_json = excluded.matched_skills_json,
                        missing_skills_json = excluded.missing_skills_json,
                        category = excluded.category,
                        source_links_json = excluded.source_links_json,
                        score_breakdown_json = excluded.score_breakdown_json,
                        must_have_skills_json = excluded.must_have_skills_json,
                        nice_to_have_skills_json = excluded.nice_to_have_skills_json,
                        tailored_resume_path = CASE
                            WHEN excluded.tailored_resume_path != '' THEN excluded.tailored_resume_path
                            ELSE jobs.tailored_resume_path
                        END,
                        follow_up_date = CASE
                            WHEN excluded.follow_up_date != '' THEN excluded.follow_up_date
                            ELSE jobs.follow_up_date
                        END,
                        is_bookmarked = MAX(jobs.is_bookmarked, excluded.is_bookmarked),
                        updated_at = excluded.updated_at
                    """,
                    (
                        job.job_id,
                        job.title,
                        job.company,
                        job.location,
                        job.work_mode,
                        job.source,
                        job.ats_type,
                        job.apply_url,
                        job.published_at,
                        job.salary,
                        json.dumps(job.tags, ensure_ascii=False),
                        job.brief_note,
                        json.dumps(job.needle_highlights, ensure_ascii=False),
                        job.full_description,
                        job.match_score,
                        json.dumps(job.matched_skills, ensure_ascii=False),
                        json.dumps(job.missing_skills, ensure_ascii=False),
                        job.status,
                        job.applied_at,
                        job.notes,
                        now,
                        job.category,
                        json.dumps(job.source_links, ensure_ascii=False),
                        json.dumps(job.score_breakdown, ensure_ascii=False),
                        json.dumps(job.must_have_skills, ensure_ascii=False),
                        json.dumps(job.nice_to_have_skills, ensure_ascii=False),
                        job.tailored_resume_path,
                        job.follow_up_date,
                        1 if job.is_new else 0,
                        1 if job.is_bookmarked else 0,
                    ),
                )
        return inserted, updated

    def update_job_status(
        self,
        job_id: str,
        status: JobStatus,
        notes: str = "",
        follow_up_date: str | None = None,
        auto_followup_days: int = 0,
        *,
        clear_notes: bool = False,
        clear_follow_up: bool = False,
    ) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        applied_at = now if status == "applied" else ""
        if follow_up_date is None and not clear_follow_up and status == "applied" and auto_followup_days > 0:
            follow_up_date = (date.today() + timedelta(days=auto_followup_days)).isoformat()
        fu = "" if clear_follow_up else (follow_up_date or "")
        notes_val = "" if clear_notes else notes
        with self._lock, self._connection() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = ?,
                    applied_at = CASE WHEN ? != '' THEN ? ELSE applied_at END,
                    notes = CASE WHEN ? OR ? != '' THEN ? ELSE notes END,
                    follow_up_date = CASE WHEN ? OR ? != '' THEN ? ELSE follow_up_date END,
                    is_new = 0,
                    updated_at = ?
                WHERE job_id = ?
                """,
                (
                    status,
                    applied_at,
                    applied_at,
                    1 if clear_notes else 0,
                    notes_val,
                    notes_val,
                    1 if clear_follow_up else 0,
                    fu,
                    fu,
                    now,
                    job_id,
                ),
            )

    def get_job(self, job_id: str) -> JobOpportunity | None:
        with self._lock, self._connection() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return self._row_to_job(row) if row else None

    def delete_job(self, job_id: str) -> bool:
        with self._lock, self._connection() as conn:
            cur = conn.execute("DELETE FROM jobs WHERE job_id = ?", (job_id,))
            return bool(cur.rowcount)

    def set_bookmark(self, job_id: str, bookmarked: bool) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connection() as conn:
            conn.execute(
                "UPDATE jobs SET is_bookmarked = ?, updated_at = ? WHERE job_id = ?",
                (1 if bookmarked else 0, now, job_id),
            )

    def toggle_bookmark(self, job_id: str) -> bool:
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connection() as conn:
            row = conn.execute("SELECT is_bookmarked FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if not row:
                return False
            new_val = 0 if int(row["is_bookmarked"] or 0) else 1
            conn.execute(
                "UPDATE jobs SET is_bookmarked = ?, updated_at = ? WHERE job_id = ?",
                (new_val, now, job_id),
            )
            return bool(new_val)

    def add_manual_job(
        self,
        *,
        title: str,
        company: str,
        location: str = "India",
        work_mode: str = "On-site / Hybrid",
        source: str = "External",
        apply_url: str = "",
        salary: str = "",
        status: JobStatus = "applied",
        notes: str = "",
        follow_up_date: str = "",
        full_description: str = "",
        auto_followup_days: int = 7,
    ) -> JobOpportunity:
        """Create and persist a manually logged external job (e.g. Naukri, referral, walk-in)."""
        clean_title = title.strip() or "Job Role"
        clean_company = company.strip() or "Company"
        clean_source = source.strip() or "External"
        now = datetime.now().isoformat(timespec="seconds")
        key_seed = f"{clean_company}|{clean_title}|{apply_url.strip() or now}"
        job_id = "manual_" + hashlib.sha1(key_seed.encode("utf-8")).hexdigest()[:14]
        applied_at = now if status in TRACKED_APPLICATION_STATUSES else ""
        if not follow_up_date and status == "applied" and auto_followup_days > 0:
            follow_up_date = (date.today() + timedelta(days=auto_followup_days)).isoformat()
        desc = full_description.strip() or f"{clean_title} at {clean_company} ({location.strip() or 'India'})."
        job = JobOpportunity(
            job_id=job_id,
            title=clean_title,
            company=clean_company,
            location=location.strip() or "India",
            work_mode=work_mode.strip() or "On-site / Hybrid",
            source=clean_source,
            ats_type=clean_source,
            apply_url=apply_url.strip(),
            published_at=date.today().isoformat(),
            salary=salary.strip(),
            brief_note=desc[:260],
            full_description=desc,
            status=status,
            applied_at=applied_at,
            notes=notes.strip(),
            follow_up_date=follow_up_date.strip(),
            is_new=False,
        )
        self.upsert_jobs([job])
        return job

    def link_tailored_resume(self, job_id: str, resume_path: str | Path) -> None:
        """Associate an exported tailored PDF/DOCX file path with its job record."""
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connection() as conn:
            conn.execute(
                "UPDATE jobs SET tailored_resume_path = ?, updated_at = ? WHERE job_id = ?",
                (str(Path(resume_path)), now, job_id),
            )

    def clear_queued_jobs(self) -> None:
        """Remove unactioned, unbookmarked queued jobs while keeping bookmarks, tracked & skipped history."""
        with self._lock, self._connection() as conn:
            conn.execute("DELETE FROM jobs WHERE status = 'queued' AND is_bookmarked = 0")

    def delete_queued_jobs_by_ids(self, job_ids: list[str]) -> int:
        """Delete specific queued jobs by id without touching tracked history."""
        if not job_ids:
            return 0
        with self._lock, self._connection() as conn:
            cur = conn.executemany(
                "DELETE FROM jobs WHERE job_id = ? AND status = 'queued'",
                [(jid,) for jid in job_ids],
            )
            return int(cur.rowcount or 0)

    def list_jobs(self, status_filter: str | None = None) -> list[JobOpportunity]:
        with self._lock, self._connection() as conn:
            if status_filter == "tracked":
                placeholders = ",".join("?" for _ in TRACKED_APPLICATION_STATUSES)
                rows = conn.execute(
                    f"SELECT * FROM jobs WHERE status IN ({placeholders}) ORDER BY updated_at DESC, match_score DESC",
                    TRACKED_APPLICATION_STATUSES,
                ).fetchall()
            elif status_filter and status_filter != "all":
                rows = conn.execute(
                    "SELECT * FROM jobs WHERE status = ? ORDER BY match_score DESC, updated_at DESC",
                    (status_filter,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM jobs ORDER BY match_score DESC, updated_at DESC"
                ).fetchall()
            return [self._row_to_job(r) for r in rows]

    def get_due_followups(self, today: date | None = None) -> list[JobOpportunity]:
        """Return active applications whose follow_up_date is today or overdue."""
        cutoff = (today or date.today()).isoformat()
        with self._lock, self._connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM jobs
                WHERE status IN ('applied', 'interviewing', 'in_review')
                  AND follow_up_date != ''
                  AND follow_up_date <= ?
                ORDER BY follow_up_date ASC
                """,
                (cutoff,),
            ).fetchall()
            return [self._row_to_job(r) for r in rows]

    def get_history_skill_preferences(self) -> dict[str, set[str]]:
        """Derive preferred vs avoided skill sets from prior applied/interviewing/offer vs skipped history."""
        applied_skills: set[str] = set()
        skipped_skills: set[str] = set()
        with self._lock, self._connection() as conn:
            pos_rows = conn.execute(
                "SELECT matched_skills_json FROM jobs WHERE status IN ('applied', 'interviewing', 'offer')"
            ).fetchall()
            for r in pos_rows:
                for sk in json.loads(r["matched_skills_json"] or "[]"):
                    applied_skills.add(str(sk))
            neg_rows = conn.execute(
                "SELECT matched_skills_json FROM jobs WHERE status = 'skipped'"
            ).fetchall()
            for r in neg_rows:
                for sk in json.loads(r["matched_skills_json"] or "[]"):
                    skipped_skills.add(str(sk))
        return {"applied_skills": applied_skills, "skipped_skills": skipped_skills}

    def get_counts(self) -> dict[str, int]:
        counts = {
            "queued": 0,
            "applied": 0,
            "interviewing": 0,
            "offer": 0,
            "rejected": 0,
            "withdrawn": 0,
            "skipped": 0,
            "in_review": 0,
            "tracked": 0,
            "total": 0,
        }
        with self._lock, self._connection() as conn:
            rows = conn.execute("SELECT status, COUNT(*) AS cnt FROM jobs GROUP BY status").fetchall()
            for r in rows:
                st = str(r["status"])
                cnt = int(r["cnt"])
                counts[st] = cnt
                if st in TRACKED_APPLICATION_STATUSES:
                    counts["tracked"] += cnt
                counts["total"] += cnt
        return counts

    # ------------------------------------------------------------------ Saved Searches
    def save_search(
        self,
        name: str,
        role_query: str,
        region_scope: str,
        posted_filter: str = "Any time",
        job_type: str = "IT first, then Non-IT",
    ) -> SavedSearch:
        clean_name = name.strip() or f"{role_query.strip() or 'Jobs'} ({region_scope})"
        sid = hashlib.sha1(clean_name.lower().encode("utf-8")).hexdigest()[:12]
        now = datetime.now().isoformat(timespec="seconds")
        saved = SavedSearch(
            search_id=sid,
            name=clean_name,
            role_query=role_query.strip(),
            region_scope=region_scope,
            posted_filter=posted_filter,
            job_type=job_type,
            created_at=now,
        )
        with self._lock, self._connection() as conn:
            conn.execute(
                """
                INSERT INTO saved_searches (search_id, name, role_query, region_scope, posted_filter, job_type, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(search_id) DO UPDATE SET
                    name = excluded.name,
                    role_query = excluded.role_query,
                    region_scope = excluded.region_scope,
                    posted_filter = excluded.posted_filter,
                    job_type = excluded.job_type
                """,
                (saved.search_id, saved.name, saved.role_query, saved.region_scope, saved.posted_filter, saved.job_type, saved.created_at),
            )
        return saved

    def list_saved_searches(self) -> list[SavedSearch]:
        with self._lock, self._connection() as conn:
            rows = conn.execute("SELECT * FROM saved_searches ORDER BY created_at DESC").fetchall()
            return [
                SavedSearch(
                    search_id=r["search_id"],
                    name=r["name"],
                    role_query=r["role_query"],
                    region_scope=r["region_scope"],
                    posted_filter=r["posted_filter"],
                    job_type=r["job_type"],
                    created_at=r["created_at"],
                )
                for r in rows
            ]

    def delete_saved_search(self, search_id: str) -> None:
        with self._lock, self._connection() as conn:
            conn.execute("DELETE FROM saved_searches WHERE search_id = ?", (search_id,))

    @staticmethod
    def _csv_safe(value: object) -> object:
        """Neutralize spreadsheet formula injection in exported text cells."""
        if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + value
        return value

    # ------------------------------------------------------------------ Export & Privacy Wipe
    def export_history_csv(self, target_path: Path) -> int:
        jobs = [
            j
            for j in self.list_jobs("all")
            if j.status in (*TRACKED_APPLICATION_STATUSES, "skipped", "in_review")
        ]
        with target_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "Status",
                    "Match %",
                    "Category",
                    "Title",
                    "Company",
                    "Work Mode",
                    "Location",
                    "Source",
                    "Salary",
                    "Applied At",
                    "Follow-Up Date",
                    "Tailored Resume",
                    "Apply URL",
                    "Notes",
                ]
            )
            for j in jobs:
                writer.writerow(
                    [
                        self._csv_safe(v)
                        for v in (
                            j.status.upper(),
                            j.match_score,
                            j.category,
                            j.title,
                            j.company,
                            j.work_mode,
                            j.location,
                            j.source,
                            j.salary,
                            j.applied_at,
                            j.follow_up_date,
                            j.tailored_resume_path,
                            j.apply_url,
                            j.notes,
                        )
                    ]
                )
        return len(jobs)

    def delete_all_user_data(
        self,
        tailored_dir: Path | None = None,
        cache_db_path: Path | None = None,
    ) -> dict[str, int]:
        """Privacy action: wipe profile, jobs, saved searches, HTTP cache, and generated tailored resumes."""
        removed_files = 0
        with self._lock:
            with self._connection() as conn:
                conn.execute("DELETE FROM candidate_profile")
                conn.execute("DELETE FROM jobs")
                conn.execute("DELETE FROM saved_searches")
            # Checkpoint WAL and VACUUM outside a transaction so wiped resume/job text
            # does not linger in the database file or WAL journal.
            with closing(self._connect()) as conn:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                conn.execute("VACUUM")

        if tailored_dir and tailored_dir.exists():
            for fp in tailored_dir.iterdir():
                if fp.is_file():
                    try:
                        fp.unlink()
                        removed_files += 1
                    except Exception:
                        pass

        if cache_db_path and cache_db_path.exists():
            try:
                with closing(sqlite3.connect(str(cache_db_path))) as conn:
                    with conn:
                        conn.execute("DELETE FROM http_cache")
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    conn.execute("VACUUM")
            except Exception:
                pass

        return {"tailored_files_deleted": removed_files}

    @staticmethod
    def _row_to_job(row: sqlite3.Row) -> JobOpportunity:
        source_links = json.loads(row["source_links_json"] or "{}")
        if not source_links and row["source"] and row["apply_url"]:
            source_links = {row["source"]: row["apply_url"]}
        return JobOpportunity(
            job_id=row["job_id"],
            title=row["title"],
            company=row["company"],
            location=row["location"],
            work_mode=row["work_mode"],
            source=row["source"],
            ats_type=row["ats_type"],
            apply_url=row["apply_url"],
            published_at=row["published_at"],
            salary=row["salary"],
            tags=json.loads(row["tags_json"]),
            brief_note=row["brief_note"],
            needle_highlights=json.loads(row["needle_highlights_json"]),
            full_description=row["full_description"],
            match_score=int(row["match_score"]),
            matched_skills=json.loads(row["matched_skills_json"]),
            missing_skills=json.loads(row["missing_skills_json"]),
            must_have_skills=json.loads(row["must_have_skills_json"] or "[]"),
            nice_to_have_skills=json.loads(row["nice_to_have_skills_json"] or "[]"),
            score_breakdown=json.loads(row["score_breakdown_json"] or "{}"),
            source_links=source_links,
            status=row["status"],
            applied_at=row["applied_at"],
            notes=row["notes"],
            category=row["category"],
            tailored_resume_path=row["tailored_resume_path"] or "",
            follow_up_date=row["follow_up_date"] or "",
            is_new=bool(row["is_new"]),
            is_bookmarked=bool(row["is_bookmarked"]) if "is_bookmarked" in row.keys() else False,
        )
