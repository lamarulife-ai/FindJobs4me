"""Domain models and Needle 2 grammar-constrained Pydantic extraction schemas."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

# ============================================================================
# Needle 2 Grammar-Constrained Schemas (kept compact for 256-token window)
# ============================================================================

class ContactExtractSchema(BaseModel):
    """Span-grounded contact details extracted from the resume header chunk."""

    full_name: str | None = Field(default=None, description="Candidate full name")
    email: str | None = Field(default=None, description="Email address")
    phone: str | None = Field(default=None, description="Phone number")
    location: str | None = Field(default=None, description="City, State or Country")
    linkedin_url: str | None = Field(default=None, description="LinkedIn profile URL")
    portfolio_url: str | None = Field(default=None, description="GitHub or portfolio URL")


class RoleSkillsExtractSchema(BaseModel):
    """Span-grounded professional identity and technical skills from a resume chunk."""

    primary_role: str | None = Field(default=None, description="Job title or target role")
    seniority: Literal["Intern", "Junior", "Mid", "Senior", "Lead", "Principal"] | None = Field(
        default=None, description="Experience seniority tier"
    )
    years_experience: int | None = Field(default=None, description="Total years of work experience")
    top_skills: list[str] = Field(default_factory=list, description="Technical skills, tools, frameworks")


class JDBriefExtractSchema(BaseModel):
    """Span-grounded brief metadata extracted by Needle 2 from a job description lead chunk."""

    role_focus: str | None = Field(default=None, description="Core responsibility or domain focus")
    work_mode: Literal["Remote", "Hybrid", "On-site", "Flexible"] | None = Field(
        default=None, description="Workplace arrangement"
    )
    experience_required: str | None = Field(default=None, description="Required years or seniority")
    must_have_skills: list[str] = Field(default_factory=list, description="Key required technologies")
    compensation_hint: str | None = Field(default=None, description="Mentioned salary or compensation range")


class FormFieldMappingSchema(BaseModel):
    """Maps a web job form field label to a candidate profile attribute."""

    target_field: Literal[
        "full_name",
        "first_name",
        "last_name",
        "email",
        "phone",
        "location",
        "linkedin_url",
        "portfolio_url",
        "current_title",
        "years_experience",
        "unknown",
    ] = Field(description="Matching candidate attribute or unknown")


# ============================================================================
# Application Domain Models
# ============================================================================

@dataclass
class CandidateProfile:
    """Synthesized candidate profile merged across all overlapping resume micro-chunks."""

    full_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = "India"
    home_state: str = "All India (Equal)"
    region_scope: str = "All India"
    linkedin_url: str = ""
    portfolio_url: str = ""
    primary_role: str = ""
    seniority: str = "Mid"
    years_experience: int = 0
    skills: list[str] = field(default_factory=list)
    education_summary: str = ""
    resume_path: str = ""
    raw_text_preview: str = ""
    preferred_remote_only: bool = False
    worldwide_remote: bool = False

    @property
    def first_name(self) -> str:
        parts = self.full_name.strip().split()
        return parts[0] if parts else ""

    @property
    def last_name(self) -> str:
        parts = self.full_name.strip().split()
        return " ".join(parts[1:]) if len(parts) > 1 else ""

    def to_dict(self) -> dict:
        return {
            "full_name": self.full_name,
            "email": self.email,
            "phone": self.phone,
            "location": self.location,
            "home_state": self.home_state,
            "region_scope": self.region_scope,
            "linkedin_url": self.linkedin_url,
            "portfolio_url": self.portfolio_url,
            "primary_role": self.primary_role,
            "seniority": self.seniority,
            "years_experience": self.years_experience,
            "skills": list(self.skills),
            "education_summary": self.education_summary,
            "resume_path": self.resume_path,
            "raw_text_preview": self.raw_text_preview,
            "preferred_remote_only": self.preferred_remote_only,
            "worldwide_remote": self.worldwide_remote,
        }

    @classmethod
    def from_dict(cls, data: dict) -> CandidateProfile:
        return cls(
            full_name=str(data.get("full_name") or ""),
            email=str(data.get("email") or ""),
            phone=str(data.get("phone") or ""),
            location=str(data.get("location") or "India"),
            home_state=str(data.get("home_state") or "All India (Equal)"),
            region_scope=str(data.get("region_scope") or "All India"),
            linkedin_url=str(data.get("linkedin_url") or ""),
            portfolio_url=str(data.get("portfolio_url") or ""),
            primary_role=str(data.get("primary_role") or ""),
            seniority=str(data.get("seniority") or "Mid"),
            years_experience=int(data.get("years_experience") or 0),
            skills=list(data.get("skills") or []),
            education_summary=str(data.get("education_summary") or ""),
            resume_path=str(data.get("resume_path") or ""),
            raw_text_preview=str(data.get("raw_text_preview") or ""),
            preferred_remote_only=bool(data.get("preferred_remote_only", False)),
            worldwide_remote=bool(data.get("worldwide_remote", False)),
        )


@dataclass
class SearchQueryPlan:
    """Structured web job query emitted by Needle 2 tool calling."""

    role_query: str
    skill_keywords: list[str] = field(default_factory=list)
    location: str = "India"
    region_scope: str = "All India"
    remote_only: bool = False
    worldwide_remote: bool = False
    posted_within_days: int | None = None
    rationale: str = ""


JobStatus = Literal[
    "queued",
    "applied",
    "interviewing",
    "offer",
    "rejected",
    "withdrawn",
    "skipped",
    "in_review",
]

TRACKED_APPLICATION_STATUSES: tuple[str, ...] = (
    "applied",
    "interviewing",
    "offer",
    "rejected",
    "withdrawn",
)


@dataclass
class JobOpportunity:
    """Normalized job listing enriched with explainable 4-pillar score, source links, and tracker fields."""

    job_id: str
    title: str
    company: str
    location: str
    work_mode: str  # Remote / Hybrid / On-site
    source: str
    ats_type: str
    apply_url: str
    published_at: str = ""
    salary: str = ""
    tags: list[str] = field(default_factory=list)
    brief_note: str = ""
    needle_highlights: list[str] = field(default_factory=list)
    full_description: str = ""
    match_score: int = 0
    matched_skills: list[str] = field(default_factory=list)
    missing_skills: list[str] = field(default_factory=list)
    must_have_skills: list[str] = field(default_factory=list)
    nice_to_have_skills: list[str] = field(default_factory=list)
    score_breakdown: dict[str, int] = field(default_factory=dict)
    source_links: dict[str, str] = field(default_factory=dict)
    status: JobStatus = "queued"
    applied_at: str = ""
    notes: str = ""
    category: str = "IT"  # IT | NON_IT
    tailored_resume_path: str = ""
    follow_up_date: str = ""
    is_new: bool = True
    is_bookmarked: bool = False

    def __post_init__(self) -> None:
        if not self.source_links and self.source and self.apply_url:
            self.source_links = {self.source: self.apply_url}


@dataclass
class SavedSearch:
    """A named, reusable job filter preset stored in SQLite."""

    search_id: str
    name: str
    role_query: str
    region_scope: str
    posted_filter: str = "Any time"
    job_type: str = "IT first, then Non-IT"
    created_at: str = ""


@dataclass
class NeedleTraceEntry:
    """Diagnostic log entry capturing every Needle 2 chunk extraction or tool invocation."""

    timestamp: str
    operation: str
    input_preview: str
    output_summary: str
    latency_ms: float
    engine_mode: str

    @classmethod
    def create(
        cls,
        operation: str,
        input_preview: str,
        output_summary: str,
        latency_ms: float,
        engine_mode: str,
    ) -> NeedleTraceEntry:
        return cls(
            timestamp=datetime.now().strftime("%H:%M:%S"),
            operation=operation,
            input_preview=input_preview.replace("\n", " ")[:140],
            output_summary=output_summary[:220],
            latency_ms=round(latency_ms, 1),
            engine_mode=engine_mode,
        )
