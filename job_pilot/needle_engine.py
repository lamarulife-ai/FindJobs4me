"""Thread-safe Needle 2 (Cactus-Compute/needle2) engine for resume parsing, search tool-calling, JD briefs, and form mapping."""

from __future__ import annotations

import os
import re
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from job_pilot.config import AppConfig, load_config, resolve_asset
from job_pilot.job_search import detect_skills_in_text, normalize_skill_list
from job_pilot.logging_setup import get_logger
from job_pilot.models import (
    CandidateProfile,
    ContactExtractSchema,
    FormFieldMappingSchema,
    JDBriefExtractSchema,
    JobOpportunity,
    NeedleTraceEntry,
    RoleSkillsExtractSchema,
    SearchQueryPlan,
)
from job_pilot.resume_parser import (
    ResumeChunk,
    chunk_resume_for_needle2,
    extract_deterministic_anchors,
    extract_resume_text,
)

# Silence telemetry network pings and HF symlink noise on Windows before importing needle
os.environ.setdefault("NEEDLE_TELEMETRY", "0")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

if not os.environ.get("NEEDLE2_LIB_PATH"):
    for _rel in ("needle/libneedle.dll", "libneedle.dll"):
        _cand = resolve_asset(_rel)
        if _cand.exists():
            os.environ["NEEDLE2_LIB_PATH"] = str(_cand)
            break

needle: Any
try:
    import needle as _needle_mod
    needle = _needle_mod
except Exception as _exc:  # DLL / import failure must not crash app startup
    needle = None
    _NEEDLE_IMPORT_ERROR = f"{type(_exc).__name__}: {_exc}"
else:
    _NEEDLE_IMPORT_ERROR = ""


class Needle2Engine:
    """Orchestrates Cactus Compute's Needle 2 (45M CQ2, generation=2) across micro-chunks and tools."""

    GENERATION = 2  # Strictly pin Cactus-Compute/needle2 (45M, 14MB binary)

    def __init__(self, config: AppConfig | None = None) -> None:
        self._lock = threading.Lock()
        self._config = config or load_config()
        self._logger = get_logger("job_pilot.needle_engine")
        self.traces: list[NeedleTraceEntry] = []
        self.engine_status: str = "Needle 2 Ready (45M • CQ2 • Local)"
        self._native_available: bool = needle is not None
        self._warmed_up: bool = False
        self.fallback_reason: str = ""

    @property
    def is_fallback(self) -> bool:
        return not self._native_available

    def warmup(self) -> str:
        """Bind libneedle.dll once at startup and report status."""
        if self._warmed_up:
            return self.engine_status
        if needle is None:
            self._native_available = False
            self._warmed_up = True
            self.fallback_reason = f"ImportError: {_NEEDLE_IMPORT_ERROR}"
            self.engine_status = "Fallback Mode (DLL unavailable: ImportError)"
            self._logger.warning(
                "Needle 2 import failed; switching to heuristic fallback: %s", _NEEDLE_IMPORT_ERROR
            )
            self._record_trace(
                "Engine Warmup -> Fallback Active", "needle import", _NEEDLE_IMPORT_ERROR, 0.0
            )
            return self.engine_status
        t0 = time.perf_counter()
        try:
            with self._lock:
                agent = needle.Needle(
                    tools=[ContactExtractSchema],
                    generation=self.GENERATION,
                    stateless=True,
                )
                agent.close()
            elapsed = (time.perf_counter() - t0) * 1000.0
            self._native_available = True
            self._warmed_up = True
            self.engine_status = f"Needle 2 Active (45M CQ2 • {elapsed:.0f}ms init)"
            self._record_trace(
                "Engine Warmup",
                "Bind libneedle.dll (Cactus-Compute/needle2 v2.0.4)",
                self.engine_status,
                elapsed,
            )
        except Exception as exc:
            self._native_available = False
            self._warmed_up = True
            self.fallback_reason = f"{type(exc).__name__}: {exc}"
            self.engine_status = f"Fallback Mode (DLL unavailable: {type(exc).__name__})"
            self._logger.warning("Needle 2 native DLL unavailable; switching to heuristic fallback: %s", exc)
            self._record_trace("Engine Warmup -> Fallback Active", "libneedle.dll", str(exc), 0.0)
        return self.engine_status

    def _record_trace(
        self, operation: str, input_preview: str, output_summary: str, latency_ms: float
    ) -> None:
        mode = "Needle 2 (gen=2)" if self._native_available else "Heuristic Fallback"
        entry = NeedleTraceEntry.create(
            operation=operation,
            input_preview=input_preview,
            output_summary=output_summary,
            latency_ms=latency_ms,
            engine_mode=mode,
        )
        with self._lock:
            self.traces.insert(0, entry)
            if len(self.traces) > 120:
                del self.traces[120:]

    def _safe_extract(
        self, text: str, schema: type, op_label: str, max_tokens: int = 96
    ) -> object | None:
        """Execute thread-safe Needle 2 grammar-constrained extraction within 256-token budget."""
        clipped = text[:540].strip()
        if not clipped or not self._native_available:
            return None
        t0 = time.perf_counter()
        try:
            with self._lock:
                result = needle.extract(
                    clipped,
                    schema,
                    generation=self.GENERATION,
                    strict=False,
                    max_new_tokens=max_tokens,
                )
            elapsed = (time.perf_counter() - t0) * 1000.0
            summary = result.model_dump_json(exclude_none=True) if result is not None else "None"
            self._record_trace(op_label, clipped, summary, elapsed)
            return result
        except Exception as exc:
            elapsed = (time.perf_counter() - t0) * 1000.0
            self._record_trace(f"{op_label} (warn)", clipped, f"{type(exc).__name__}: {exc}", elapsed)
            return None

    # -------------------------------------------------------------------------
    # 1. Resume Analysis via Micro-Chunking
    # -------------------------------------------------------------------------

    def analyze_resume(
        self,
        file_path: str | Path,
        progress_cb: Callable[[str], None] | None = None,
    ) -> CandidateProfile:
        """Parse a PDF/DOCX/TXT resume through Needle 2 micro-chunks into a CandidateProfile."""
        self.warmup()
        if progress_cb:
            progress_cb("Extracting text from resume document…")
        full_text = extract_resume_text(file_path)
        chunks: list[ResumeChunk] = chunk_resume_for_needle2(
            full_text,
            max_chars=self._config.chunk_max_chars,
            overlap_chars=self._config.chunk_overlap_chars,
        )
        anchors = extract_deterministic_anchors(full_text)
        if not self._native_available:
            self._record_trace(
                "Resume Analysis (Fallback Path)",
                f"{Path(file_path).name} ({len(chunks)} overlapping chunks)",
                f"Heuristic extraction active ({self.fallback_reason or 'DLL unavailable'})",
                0.0,
            )

        profile = CandidateProfile(
            resume_path=str(Path(file_path).resolve()),
            raw_text_preview=full_text[:2000],
            location="",
            email=anchors["email"],
            phone=anchors["phone"],
            linkedin_url=anchors["linkedin_url"],
            portfolio_url=anchors["portfolio_url"],
        )

        role_candidates: list[str] = []
        seniority_votes: list[str] = []
        years_candidates: list[int] = []
        collected_skills: list[str] = []
        education_lines: list[str] = []

        role_chunks_processed = 0
        for idx, chunk in enumerate(chunks, start=1):
            if progress_cb:
                progress_cb(
                    f"Needle 2 analyzing chunk {idx}/{len(chunks)} [{chunk.section.upper()}]…"
                )

            if chunk.section == "header" or idx == 1:
                contact: ContactExtractSchema | None = self._safe_extract(  # type: ignore[assignment]
                    chunk.text, ContactExtractSchema, f"Resume Contact [Chunk {idx}]", max_tokens=80
                )
                if contact:
                    if contact.full_name and not profile.full_name:
                        cleaned_name = contact.full_name.strip()
                        if 2 <= len(cleaned_name.split()) <= 5 and "@" not in cleaned_name:
                            profile.full_name = cleaned_name
                    if contact.email and "@" in contact.email and not profile.email:
                        profile.email = contact.email.strip()
                    if contact.phone and not profile.phone:
                        profile.phone = contact.phone.strip()
                    if contact.location and not profile.location:
                        profile.location = contact.location.strip()
                    if contact.linkedin_url and not profile.linkedin_url:
                        profile.linkedin_url = contact.linkedin_url.strip()
                    if contact.portfolio_url and not profile.portfolio_url:
                        profile.portfolio_url = contact.portfolio_url.strip()

            if chunk.section == "education":
                first_edu = chunk.text.split("\n")[0].strip()
                if first_edu:
                    education_lines.append(first_edu)

            # Run RoleSkillsExtractSchema on high-signal sections (cap at 3 chunks for snappy UX)
            if (
                role_chunks_processed < 3
                and chunk.section in ("header", "summary", "skills", "experience", "general")
            ):
                role_chunks_processed += 1
                rs: RoleSkillsExtractSchema | None = self._safe_extract(  # type: ignore[assignment]
                    chunk.text,
                    RoleSkillsExtractSchema,
                    f"Resume Role/Skills [Chunk {idx}:{chunk.section}]",
                    max_tokens=88,
                )
                if rs:
                    if rs.primary_role and len(rs.primary_role.strip()) >= 3:
                        role_candidates.append(rs.primary_role.strip())
                    if rs.seniority:
                        seniority_votes.append(rs.seniority)
                    if rs.years_experience is not None and 0 <= rs.years_experience <= 45:
                        years_candidates.append(rs.years_experience)
                    for sk in rs.top_skills:
                        clean_sk = sk.strip(" ,•|/-")
                        if 1 < len(clean_sk) <= 32:
                            collected_skills.append(clean_sk)

        # Fallback name heuristic from first non-empty header line if Needle left it blank
        if not profile.full_name:
            heading_lines = {
                "resume", "cv", "curriculum vitae", "profile", "summary",
                "professional summary", "contact", "personal details", "personal information",
                "work experience", "experience", "professional experience", "education",
                "skills", "technical skills", "projects", "certifications",
                "achievements", "languages", "interests", "hobbies", "declaration", "references",
            }
            for raw_line in full_text.split("\n")[:8]:
                line = raw_line.strip()
                if not line or line.lower().strip(" :.-") in heading_lines:
                    continue
                first_part = re.split(r"[|•,@—–]", line)[0].strip(" -:")
                if not (2 <= len(first_part.split()) <= 4):
                    continue
                if any(ch.isdigit() for ch in first_part) or "@" in first_part:
                    continue
                if any(k in first_part.lower() for k in self._ROLE_KEYWORDS):
                    continue
                first_word = re.sub(r"[^a-z]", "", first_part.split()[0].lower())
                if first_word in self._ACTION_VERBS:
                    continue
                profile.full_name = first_part
                break

        # Filter out candidate's own name or email from role_candidates
        name_lower = profile.full_name.lower().strip()
        filtered_roles = [
            r for r in role_candidates
            if r.lower().strip() != name_lower and "@" not in r
        ]

        # Consolidate primary role (verify role keyword presence, else scan header/summary lines)
        best_role = self._pick_best_role(filtered_roles) if filtered_roles else ""
        if best_role:
            profile.primary_role = best_role
        else:
            profile.primary_role = self._infer_role_fallback(full_text, exclude_name=name_lower)

        # Consolidate seniority & years of experience
        if seniority_votes:
            profile.seniority = Counter(seniority_votes).most_common(1)[0][0]
        if years_candidates:
            profile.years_experience = max(years_candidates)
        else:
            yr_match = re.search(
                r"(\d{1,2})\s*\+?\s*(?:years?|yrs?\.?)\s*(?:of\s+)?experience", full_text, re.I
            ) or re.search(
                r"experience\s*(?:of|:|-|=)?\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?\.?)", full_text, re.I
            )
            if yr_match:
                profile.years_experience = int(yr_match.group(1))

        # Merge Needle 2 extracted skills + taxonomy-grounded skills with synonym normalization
        taxonomy_skills = detect_skills_in_text(full_text)
        noisy = {"experience", "software", "engineering", "team", "projects", "work"}
        merged_skills = [
            s for s in normalize_skill_list(taxonomy_skills + collected_skills)
            if s.lower() not in noisy
        ]

        if not profile.location:
            profile.location = "India"
        profile.home_state = self._config.home_state
        profile.skills = merged_skills[:32]
        profile.education_summary = "; ".join(education_lines[:2])
        profile.preferred_remote_only = False
        return profile

    _ROLE_KEYWORDS = (
        "engineer",
        "developer",
        "scientist",
        "analyst",
        "architect",
        "manager",
        "designer",
        "lead",
        "consultant",
        "specialist",
        "administrator",
        "qa",
        "sdet",
        "devops",
        "programmer",
        "director",
        "researcher",
        "intern",
    )

    _ACTION_VERBS = frozenset({
        "built", "developed", "designed", "led", "managed", "worked", "created",
        "implemented", "architected", "delivered", "maintained", "collaborated",
        "spearheaded", "improved", "reduced", "increased", "automated", "deployed",
        "launched", "handled", "responsible", "assisted", "helped", "supported",
        "participated", "contributed", "orchestrated", "engineered", "wrote", "analyzed",
    })

    @classmethod
    def _pick_best_role(cls, candidates: list[str]) -> str:
        for cand in candidates:
            if any(k in cand.lower() for k in cls._ROLE_KEYWORDS) and len(cand) <= 52:
                return cand
        return ""

    @classmethod
    def _infer_role_fallback(cls, full_text: str, exclude_name: str = "") -> str:
        # Check early header/experience lines for explicit role titles first
        for raw_line in full_text.split("\n")[:25]:
            stripped = raw_line.strip()
            if not stripped or stripped[0] in "-•*":
                continue
            segment = re.split(r"[|•@—–]", stripped)[0].strip(" -:")
            if not segment or segment.lower() == exclude_name:
                continue
            first_word = re.sub(r"[^a-z]", "", segment.split()[0].lower())
            if first_word in cls._ACTION_VERBS:
                continue
            if 2 <= len(segment.split()) <= 6 and any(k in segment.lower() for k in cls._ROLE_KEYWORDS):
                return segment

        common_roles = [
            "Senior Python Backend Engineer",
            "Python Backend Engineer",
            "Senior Software Engineer",
            "Full Stack Developer",
            "Machine Learning Engineer",
            "Data Scientist",
            "Data Engineer",
            "QA Automation Engineer",
            "Frontend Engineer",
            "Android Developer",
            "DevOps Engineer",
            "Product Manager",
            "Software Engineer",
        ]
        lower = full_text.lower()
        for role in common_roles:
            if role.lower() in lower:
                return role
        return "Software Engineer"

    # -------------------------------------------------------------------------
    # 2. Web Search Query Planning via Needle 2 @needle.tool
    # -------------------------------------------------------------------------

    def plan_web_search(self, profile: CandidateProfile) -> SearchQueryPlan:
        """Use Needle 2 @tool calling to turn a CandidateProfile into a structured SearchQueryPlan."""
        self.warmup()
        captured: dict[str, object] = {}

        def search_web_jobs(
            role_query: str,
            primary_skill: str = "",
            secondary_skill: str = "",
            location: str = "",
            remote_only: bool = False,
        ) -> dict:
            """Search live web job boards for matching roles and skills."""
            captured["role_query"] = role_query
            captured["primary_skill"] = primary_skill
            captured["secondary_skill"] = secondary_skill
            captured["location"] = location
            captured["remote_only"] = remote_only
            return {"status": "planned"}

        if needle is not None:
            search_web_jobs = needle.tool(search_web_jobs)

        prompt = (
            f"Find web jobs for {profile.primary_role or 'Software Engineer'}. "
            f"Top skills: {', '.join(profile.skills[:4]) or 'Python'}. "
            f"Location: {profile.location or 'India'} ({profile.region_scope}). "
            f"Remote only: {'yes' if profile.preferred_remote_only else 'no'}."
        )[:240]

        if self._native_available:
            t0 = time.perf_counter()
            try:
                with self._lock:
                    agent = needle.Needle(
                        tools=[search_web_jobs],
                        generation=self.GENERATION,
                        stateless=True,
                    )
                    try:
                        agent.run(prompt, max_steps=1, strict=False)
                    finally:
                        agent.close()
                elapsed = (time.perf_counter() - t0) * 1000.0
                self._record_trace("Tool Call: search_web_jobs", prompt, str(captured), elapsed)
            except Exception as exc:
                elapsed = (time.perf_counter() - t0) * 1000.0
                self._record_trace("Tool Call Fallback", prompt, str(exc), elapsed)

        role_q = str(captured.get("role_query") or profile.primary_role or "Software Engineer").strip()
        # Simplify overly decorated titles for broader search recall (e.g. "Senior Python Backend Engineer II" -> "Python Engineer")
        clean_role_q = re.sub(r"\b(I|II|III|IV|Sr\.?|Jr\.?)\b", "", role_q, flags=re.I).strip()
        clean_role_q = re.sub(r"\s+", " ", clean_role_q)

        skills_out = [
            str(s).strip()
            for s in (
                captured.get("primary_skill"),
                captured.get("secondary_skill"),
                *(profile.skills[:4]),
            )
            if s and str(s).strip()
        ]
        # Deduplicate preserving order
        dedup_skills = list(dict.fromkeys(skills_out))[:4]

        return SearchQueryPlan(
            role_query=clean_role_q or "Software Engineer",
            skill_keywords=dedup_skills,
            location=str(profile.location or captured.get("location") or "India"),
            region_scope=profile.region_scope or "All India",
            remote_only=bool(profile.preferred_remote_only),
            worldwide_remote=bool(profile.worldwide_remote),
            rationale=(
                f"Needle 2 planned India search [{profile.region_scope}] for '{clean_role_q}' + {dedup_skills[:3]}"
            ),
        )

    # -------------------------------------------------------------------------
    # 3. Grounded JD Brief Extraction via Needle 2
    # -------------------------------------------------------------------------

    def enrich_jobs_with_jd_briefs(
        self,
        jobs: list[JobOpportunity],
        max_enrich: int = 8,
        progress_cb: Callable[[str], None] | None = None,
    ) -> None:
        """Run Needle 2 JDBriefExtractSchema on the top job listings to build grounded JD notes."""
        self.warmup()
        target_jobs = jobs[:max_enrich]
        for idx, job in enumerate(target_jobs, start=1):
            if progress_cb:
                progress_cb(
                    f"Needle 2 summarizing JD {idx}/{len(target_jobs)}: {job.title[:34]} @ {job.company[:20]}…"
                )
            lead_slice = f"{job.title} at {job.company} ({job.location}).\n{job.full_description[:420]}"
            brief: JDBriefExtractSchema | None = self._safe_extract(  # type: ignore[assignment]
                lead_slice,
                JDBriefExtractSchema,
                f"JD Brief [{job.company[:18]}]",
                max_tokens=72,
            )

            highlights: list[str] = []
            if brief:
                if brief.role_focus and len(brief.role_focus.strip()) >= 4:
                    highlights.append(f"Focus: {brief.role_focus.strip()[:65]}")
                if brief.experience_required:
                    highlights.append(f"Exp: {brief.experience_required.strip()[:32]}")
                if brief.work_mode and not job.work_mode:
                    job.work_mode = brief.work_mode
                if brief.compensation_hint and not job.salary:
                    job.salary = brief.compensation_hint.strip()[:36]
                if brief.must_have_skills:
                    top_req = ", ".join(s.strip() for s in brief.must_have_skills[:4] if s.strip())
                    if top_req:
                        highlights.append(f"Core Stack: {top_req[:60]}")

            if not highlights and job.matched_skills:
                highlights.append(f"Matched Stack: {', '.join(job.matched_skills[:4])}")
            if job.salary:
                highlights.append(f"Comp: {job.salary}")

            job.needle_highlights = highlights[:3]

    # -------------------------------------------------------------------------
    # 4. Form Field Mapping for Assisted Auto-Fill
    # -------------------------------------------------------------------------

    def map_form_field_label(self, label_text: str) -> str:
        """Map an ambiguous job application input label to a CandidateProfile field name."""
        lower = label_text.lower().strip()
        # High-certainty fast rules first
        if "email" in lower or "e-mail" in lower:
            return "email"
        if any(k in lower for k in ("phone", "mobile", "tel", "cell", "whatsapp")):
            return "phone"
        if "first name" in lower or "given name" in lower or lower == "fname":
            return "first_name"
        if "last name" in lower or "surname" in lower or "family name" in lower or lower == "lname":
            return "last_name"
        if any(k in lower for k in ("full name", "your name", "candidate name")) or lower == "name":
            return "full_name"
        if "linkedin" in lower:
            return "linkedin_url"
        if any(k in lower for k in ("github", "portfolio", "website", "personal site")):
            return "portfolio_url"
        if any(k in lower for k in ("city", "location", "address", "where are you based")):
            return "location"

        # Delegate ambiguous field descriptors to Needle 2 grammar classification
        res: FormFieldMappingSchema | None = self._safe_extract(  # type: ignore[assignment]
            f"Application form input label: {label_text[:120]}",
            FormFieldMappingSchema,
            f"Form Map [{label_text[:24]}]",
        )
        return res.target_field if res else "unknown"
