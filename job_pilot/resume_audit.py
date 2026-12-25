"""Offline ATS Resume Health Audit and Grounded Outreach / Cover-Note Templates (zero hallucinations)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from job_pilot.job_search import detect_skills_in_text, normalize_skill_list
from job_pilot.models import CandidateProfile, JobOpportunity
from job_pilot.resume_parser import extract_resume_text

_STRONG_VERBS = frozenset({
    "architected", "automated", "built", "created", "cut", "delivered", "deployed",
    "designed", "developed", "drove", "engineered", "established", "executed",
    "expanded", "generated", "grew", "implemented", "improved", "increased",
    "launched", "led", "managed", "mentored", "migrated", "modernized", "optimized",
    "orchestrated", "owned", "pioneered", "reduced", "refactored", "resolved",
    "scaled", "shipped", "simplified", "spearheaded", "streamlined", "tested",
    "transformed", "upgraded", "verified",
})
_WEAK_PHRASES = (
    "responsible for",
    "worked on",
    "helped with",
    "assisted in",
    "duties included",
    "tasked with",
)
_METRIC_RX = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*%|\b(?:rs\.?|inr|₹|\$)\s*\d[\d,.]*\s*(?:k|l|lac|lakh|cr|m|b)?\b|"
    r"\b\d[\d,]*\s*\+?\s*(?:users|customers|clients|requests|rps|qps|ms|seconds|hours|days|"
    r"projects|pipelines|tests|services|engineers|members|teams|tickets|accounts|leads)\b|"
    r"\b\d+(?:\.\d+)?x\b)",
    re.I,
)
_SECTION_HEADERS = {
    "summary": re.compile(r"^(?:professional\s+)?(?:summary|profile|objective|about)\b", re.I),
    "skills": re.compile(r"^(?:technical\s+|core\s+|key\s+)?(?:skills|technologies|competencies|tools)\b", re.I),
    "experience": re.compile(r"^(?:work\s+|professional\s+)?(?:experience|employment|career|work\s+history)\b", re.I),
    "education": re.compile(r"^(?:education|academic|qualifications|certifications)\b", re.I),
}


@dataclass
class AuditCheck:
    """Single deterministic ATS / recruiter readiness check."""

    label: str
    status: str  # "pass" | "warn" | "fail"
    points: int
    max_points: int
    detail: str
    tip: str = ""


@dataclass
class ResumeAuditReport:
    """Complete offline resume readiness audit report."""

    score: int
    grade: str
    word_count: int
    metrics_found: int
    skills_count: int
    bullet_count: int
    checks: list[AuditCheck] = field(default_factory=list)

    def to_plain_text(self) -> str:
        lines = [
            f"ATS RESUME HEALTH CHECK — {self.score}/100 ({self.grade})",
            f"Words: {self.word_count}  |  Quantified Metrics: {self.metrics_found}  |  "
            f"Skills: {self.skills_count}  |  Bullets: {self.bullet_count}",
            "",
        ]
        icons = {"pass": "[PASS]", "warn": "[IMPROVE]", "fail": "[FIX]"}
        for chk in self.checks:
            lines.append(f"{icons.get(chk.status, '[INFO]')} {chk.label} ({chk.points}/{chk.max_points})")
            lines.append(f"  {chk.detail}")
            if chk.tip:
                lines.append(f"  Tip: {chk.tip}")
        return "\n".join(lines)


def _load_text_for_audit(profile: CandidateProfile, raw_text: str = "") -> str:
    if raw_text and raw_text.strip():
        return raw_text.strip()
    if profile.resume_path and Path(profile.resume_path).exists():
        try:
            return extract_resume_text(profile.resume_path)
        except Exception:
            pass
    return (profile.raw_text_preview or "").strip()


def audit_resume(profile: CandidateProfile, raw_text: str = "") -> ResumeAuditReport:
    """Run 7 offline, deterministic ATS & recruiter readiness checks on a candidate's resume."""
    text = _load_text_for_audit(profile, raw_text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    words = re.findall(r"[A-Za-z0-9+#.-]+", text)
    word_count = len(words)

    bullets = [ln.lstrip("-•* ").strip() for ln in lines if ln.startswith(("-", "•", "*")) and len(ln) > 12]
    metrics_found = len(_METRIC_RX.findall(text))
    detected_skills = normalize_skill_list(list(profile.skills) + detect_skills_in_text(text))
    skills_count = len(detected_skills)

    checks: list[AuditCheck] = []

    # 1. Contact Information (15 pts)
    missing_contact: list[str] = []
    contact_pts = 0
    if profile.full_name.strip():
        contact_pts += 4
    else:
        missing_contact.append("Full Name")
    if profile.email.strip() and "@" in profile.email:
        contact_pts += 5
    else:
        missing_contact.append("Email")
    if profile.phone.strip():
        contact_pts += 4
    else:
        missing_contact.append("Phone")
    if profile.linkedin_url.strip() or profile.portfolio_url.strip():
        contact_pts += 2
    else:
        missing_contact.append("LinkedIn / GitHub")
    checks.append(
        AuditCheck(
            label="Contact Anchors",
            status="pass" if contact_pts >= 13 else ("warn" if contact_pts >= 8 else "fail"),
            points=contact_pts,
            max_points=15,
            detail="All key contact details found."
            if not missing_contact
            else f"Missing: {', '.join(missing_contact)}.",
            tip="" if not missing_contact else "Put name, email, phone, and LinkedIn clearly in the top header.",
        )
    )

    # 2. Target Role & Experience Clarity (10 pts)
    role_pts = 0
    if profile.primary_role.strip():
        role_pts += 6
    if profile.years_experience > 0 or re.search(r"\b(?:fresher|intern|graduate|202\d)\b", text, re.I):
        role_pts += 4
    checks.append(
        AuditCheck(
            label="Role & Experience Clarity",
            status="pass" if role_pts == 10 else ("warn" if role_pts >= 6 else "fail"),
            points=role_pts,
            max_points=10,
            detail=f"Role: '{profile.primary_role or 'Not set'}', Experience: {profile.years_experience} yr(s).",
            tip="" if role_pts == 10 else "Add a clear target job title under your name and mention total years (or Fresher/Graduate).",
        )
    )

    # 3. Standard ATS Section Headers (15 pts)
    found_sections = {
        sec
        for sec, rx in _SECTION_HEADERS.items()
        if any(len(ln) <= 45 and rx.match(ln.strip(" :-•|#*")) for ln in lines)
    }
    missing_sections = [s.title() for s in ("summary", "skills", "experience", "education") if s not in found_sections]
    sec_pts = min(15, round((len(found_sections) / 4.0) * 15))
    checks.append(
        AuditCheck(
            label="Standard ATS Sections",
            status="pass" if len(found_sections) >= 3 else ("warn" if len(found_sections) == 2 else "fail"),
            points=sec_pts,
            max_points=15,
            detail=f"Detected sections: {', '.join(s.title() for s in sorted(found_sections)) or 'None'}.",
            tip=""
            if not missing_sections
            else f"Use plain headings ({', '.join(missing_sections)}) so ATS parsers read your resume cleanly.",
        )
    )

    # 4. Quantified Impact Metrics (20 pts)
    if metrics_found >= 4:
        met_pts, met_st = 20, "pass"
        met_tip = ""
    elif metrics_found >= 2:
        met_pts, met_st = 13, "warn"
        met_tip = "Add 2–3 more numbers (%, latency reduced, users served, revenue/savings, or tests automated)."
    elif metrics_found == 1:
        met_pts, met_st = 7, "warn"
        met_tip = "Quantify achievements with concrete numbers (e.g., 'Reduced load time by 35%' or 'Handled 50+ daily tickets')."
    else:
        met_pts, met_st = 0, "fail"
        met_tip = "No measurable impact numbers detected. Add %, ₹/$, counts, or scale metrics to your top bullets."
    checks.append(
        AuditCheck(
            label="Quantified Achievements",
            status=met_st,
            points=met_pts,
            max_points=20,
            detail=f"Found {metrics_found} measurable metric(s) in resume text.",
            tip=met_tip,
        )
    )

    # 5. Action Verbs & Bullet Quality (15 pts)
    strong_hits = 0
    weak_hits = 0
    for b in bullets:
        first_w = re.sub(r"[^a-z]", "", (b.split()[0].lower() if b.split() else ""))
        if first_w in _STRONG_VERBS:
            strong_hits += 1
        low_b = b.lower()
        if any(p in low_b for p in _WEAK_PHRASES):
            weak_hits += 1
    if not bullets:
        verb_pts, verb_st = 5, "warn"
        verb_detail = "No bullet lines (- or •) detected in resume text."
        verb_tip = "Use concise bullet points under each role/project starting with strong action verbs (Built, Automated, Led)."
    else:
        ratio = strong_hits / max(1, len(bullets))
        verb_pts = max(0, min(15, round(ratio * 15) - min(4, weak_hits * 2)))
        verb_st = "pass" if verb_pts >= 11 else ("warn" if verb_pts >= 6 else "fail")
        verb_detail = f"{strong_hits}/{len(bullets)} bullets start with strong verbs; {weak_hits} passive phrase(s)."
        verb_tip = "" if verb_st == "pass" else "Replace 'Responsible for / Worked on' with impact verbs like Built, Automated, Delivered, Reduced."
    checks.append(
        AuditCheck(
            label="Action Verbs & Bullets",
            status=verb_st,
            points=verb_pts,
            max_points=15,
            detail=verb_detail,
            tip=verb_tip,
        )
    )

    # 6. Skill Coverage & Keyword Balance (15 pts)
    if 6 <= skills_count <= 32:
        sk_pts, sk_st = 15, "pass"
        sk_tip = ""
    elif 3 <= skills_count < 6:
        sk_pts, sk_st = 9, "warn"
        sk_tip = "List 6–18 core tools, frameworks, or domain skills you genuinely know in a dedicated Skills section."
    elif skills_count > 32:
        sk_pts, sk_st = 11, "warn"
        sk_tip = "Over 32 skills listed—trim outdated tools so your core strengths stand out to recruiters."
    else:
        sk_pts, sk_st = 3, "fail"
        sk_tip = "Very few recognizable skills detected. Add a clear Skills section with standard industry terms."
    checks.append(
        AuditCheck(
            label="Keyword & Skill Balance",
            status=sk_st,
            points=sk_pts,
            max_points=15,
            detail=f"{skills_count} canonical skill(s) recognized.",
            tip=sk_tip,
        )
    )

    # 7. Resume Length & Readability (10 pts)
    if 250 <= word_count <= 950:
        len_pts, len_st = 10, "pass"
        len_tip = ""
    elif 120 <= word_count < 250 or 950 < word_count <= 1400:
        len_pts, len_st = 6, "warn"
        len_tip = (
            "Resume is brief—expand project outcomes and technical details."
            if word_count < 250
            else "Resume is long (>950 words)—keep it tight (1–2 pages) for faster recruiter screening."
        )
    else:
        len_pts, len_st = 2, "fail"
        len_tip = (
            "Upload your full PDF/DOCX resume so FindJobs4me can audit the complete text."
            if word_count < 120
            else "Resume exceeds 1,400 words—trim older details to stay within 2 pages."
        )
    checks.append(
        AuditCheck(
            label="Length & ATS Readability",
            status=len_st,
            points=len_pts,
            max_points=10,
            detail=f"{word_count} words extracted.",
            tip=len_tip,
        )
    )

    total = max(0, min(100, sum(c.points for c in checks)))
    grade = "Strong" if total >= 80 else ("Good" if total >= 60 else "Needs Polish")
    return ResumeAuditReport(
        score=total,
        grade=grade,
        word_count=word_count,
        metrics_found=metrics_found,
        skills_count=skills_count,
        bullet_count=len(bullets),
        checks=checks,
    )


def build_grounded_outreach(profile: CandidateProfile, job: JobOpportunity) -> dict[str, str]:
    """Build strictly grounded Cover Note, Email, LinkedIn DM, and Follow-Up templates.

    Uses only verified skills present in profile/matched_skills—never invents missing JD keywords.
    """
    name = profile.full_name.strip() or "[Your Name]"
    role = profile.primary_role.strip() or job.title
    company = job.company.strip() or "your team"
    title = job.title.strip() or "this role"

    # Strictly ground skills to what the candidate actually has
    profile_norm = normalize_skill_list(profile.skills)
    profile_lower = {s.lower() for s in profile_norm}
    verified_matched = [s for s in job.matched_skills if s.lower() in profile_lower]
    highlight_skills = verified_matched[:5] or profile_norm[:5]
    skills_phrase = ", ".join(highlight_skills) if highlight_skills else role

    exp_phrase = (
        f"with {profile.years_experience}+ years of experience"
        if profile.years_experience
        else "with hands-on project experience"
    )
    contact_lines = [p for p in (profile.email.strip(), profile.phone.strip(), profile.linkedin_url.strip()) if p]
    signature = "\n".join([name, *contact_lines])

    cover_note = (
        f"Dear Hiring Team at {company},\n\n"
        f"I am applying for the {title} opening ({job.location or 'India'}). "
        f"As a {role} {exp_phrase} in {skills_phrase}, my background aligns closely with what your team is looking for.\n\n"
        f"I have attached my tailored resume highlighting relevant experience and measurable outcomes. "
        f"I would welcome the opportunity to discuss how I can contribute to {company}.\n\n"
        f"Best regards,\n{signature}"
    )

    application_email = (
        f"Subject: Application for {title} — {name}\n\n"
        f"Hello Hiring Team at {company},\n\n"
        f"I came across the {title} opportunity on {job.source or 'your careers page'} and would love to be considered. "
        f"I am a {role} {exp_phrase}, bringing verified experience in {skills_phrase}.\n\n"
        f"My resume is attached for your review. Please let me know a convenient time to connect.\n\n"
        f"Warm regards,\n{signature}"
    )

    linkedin_dm = (
        f"Hi! I just applied for the {title} role at {company}. "
        f"I'm a {role} {exp_phrase} working with {skills_phrase}. "
        f"Would love to connect or share my resume if you're hiring for this team. Thanks! — {name}"
    )

    applied_ref = f" on {job.applied_at[:10]}" if job.applied_at else " recently"
    follow_up = (
        f"Subject: Following up on {title} application — {name}\n\n"
        f"Hello Hiring Team at {company},\n\n"
        f"I hope you're doing well. I applied for the {title} position{applied_ref} and wanted to politely follow up "
        f"on the status of my application. I remain very excited about the role and the chance to bring my background "
        f"in {skills_phrase} to {company}.\n\n"
        f"Please let me know if I can share any additional details.\n\n"
        f"Best regards,\n{signature}"
    )

    return {
        "cover_note": cover_note,
        "application_email": application_email,
        "linkedin_dm": linkedin_dm,
        "follow_up": follow_up,
    }
