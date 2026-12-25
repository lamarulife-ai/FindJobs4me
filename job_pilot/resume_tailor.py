"""Guarded offline ATS-friendly tailored resume generator (PDF & DOCX) with grounding check, gap report, and before/after diff."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape as _xml_escape

from job_pilot.config import AppConfig, load_config
from job_pilot.job_search import detect_skills_in_text, normalize_skill, normalize_skill_list
from job_pilot.models import CandidateProfile, JobOpportunity
from job_pilot.resume_parser import extract_resume_text


@dataclass
class TailoredResumePlan:
    """Editable tailored resume content guarded against invented/ungrounded skills."""

    headline: str
    summary: str
    prioritized_skills: list[str] = field(default_factory=list)
    ranked_bullets: list[str] = field(default_factory=list)
    education: str = ""
    gap_report: list[str] = field(default_factory=list)
    rejected_ungrounded_skills: list[str] = field(default_factory=list)
    source_resume_text: str = ""
    before_after_diff: str = ""


def _safe_filename(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")
    return cleaned[:42] or "Role"


_PDF_TRANSLITERATIONS = {
    "₹": "INR ", "→": "->", "←": "<-", "↔": "<->", "✓": "[x]", "✔": "[x]",
    "✗": "[ ]", "✘": "[ ]", "★": "*", "☆": "*", "≥": ">=", "≤": "<=",
    "≠": "!=", "×": "x", "−": "-", "–": "-", "—": "-", "‘": "'", "’": "'",
    "“": '"', "”": '"', "…": "...", "•": "-", "\u00a0": " ", "\u200b": "",
    "ﬁ": "fi", "ﬂ": "fl", "‑": "-",
}


def _pdf_safe(text: str) -> str:
    """Map glyphs Helvetica/WinAnsi cannot render to safe ASCII equivalents."""
    out = str(text or "")
    for bad, good in _PDF_TRANSLITERATIONS.items():
        out = out.replace(bad, good)
    return out.encode("cp1252", errors="replace").decode("cp1252")


class ResumeTailorService:
    """Re-orders candidate skills & experience bullets to match a target JD while strictly forbidding invented skills."""

    def __init__(self, output_dir: Path | None = None, config: AppConfig | None = None) -> None:
        cfg = config or load_config()
        self.output_dir = output_dir or cfg.tailored_dir()
        self.output_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _load_source_resume_text(profile: CandidateProfile) -> str:
        if profile.resume_path and Path(profile.resume_path).exists():
            try:
                return extract_resume_text(profile.resume_path)
            except Exception:
                pass
        return profile.raw_text_preview or ""

    @staticmethod
    def verify_grounding(
        candidate_skills: list[str],
        source_resume_text: str,
        profile: CandidateProfile,
    ) -> tuple[list[str], list[str]]:
        """Verify every output skill exists in the source resume text or parsed profile skills.

        Returns (grounded_skills, rejected_ungrounded_skills). Never invents missing JD keywords.
        """
        src_text_lower = (source_resume_text or "").lower()
        has_full_file = bool(profile.resume_path and Path(profile.resume_path).exists())
        grounded_pool: set[str] = {
            normalize_skill(s).lower() for s in detect_skills_in_text(source_resume_text or "")
        }
        # When a full resume file exists, anchor strictly to its extracted text;
        # when working from an in-memory profile without a file on disk, allow verified profile.skills
        # while still blocking any unverified JD / extra skills.
        if not has_full_file:
            for sk in profile.skills:
                grounded_pool.add(normalize_skill(sk).lower())
        else:
            for sk in profile.skills:
                norm = normalize_skill(sk)
                if re.search(r"(?<![a-z0-9])" + re.escape(sk.lower()) + r"(?![a-z0-9])", src_text_lower):
                    grounded_pool.add(norm.lower())
                elif re.search(r"(?<![a-z0-9])" + re.escape(norm.lower()) + r"(?![a-z0-9])", src_text_lower):
                    grounded_pool.add(norm.lower())

        verified: list[str] = []
        rejected: list[str] = []
        seen: set[str] = set()
        for raw_sk in candidate_skills:
            norm = normalize_skill(raw_sk)
            if not norm or norm.lower() in seen:
                continue
            seen.add(norm.lower())
            in_text = bool(
                src_text_lower
                and (
                    re.search(r"(?<![a-z0-9])" + re.escape(raw_sk.strip().lower()) + r"(?![a-z0-9])", src_text_lower)
                    or re.search(r"(?<![a-z0-9])" + re.escape(norm.lower()) + r"(?![a-z0-9])", src_text_lower)
                )
            )
            if norm.lower() in grounded_pool or in_text:
                verified.append(norm)
            else:
                rejected.append(norm)
        return verified, rejected

    @staticmethod
    def build_gap_report(job: JobOpportunity, profile: CandidateProfile, source_text: str = "") -> list[str]:
        """Produce honest skill gap advisories instead of injecting unverified keywords."""
        must_set = {s.lower() for s in job.must_have_skills}
        nice_set = {s.lower() for s in job.nice_to_have_skills}
        report: list[str] = []
        for sk in job.missing_skills:
            if sk.lower() in must_set:
                report.append(f"MUST-HAVE GAP: JD requires {sk}; your resume doesn't mention it.")
            elif sk.lower() in nice_set:
                report.append(f"NICE-TO-HAVE GAP: JD prefers {sk}; your resume doesn't mention it.")
            else:
                report.append(f"SKILL GAP: JD mentions {sk}; your resume doesn't mention it.")
        if not report:
            report.append("Strong alignment — no major skill gaps detected against this JD.")
        return report

    @staticmethod
    def build_before_after_diff(
        profile: CandidateProfile,
        plan: TailoredResumePlan,
        original_bullets: list[str],
    ) -> str:
        """Create a clear before/after diff preview so the user reviews every edit before export."""
        orig_headline = profile.primary_role or "(No headline)"
        orig_skills = ", ".join(normalize_skill_list(profile.skills)[:12]) or "(None)"
        new_skills = ", ".join(plan.prioritized_skills[:12]) or "(None)"

        lines = [
            "HEADLINE",
            f"  - Before: {orig_headline}",
            f"  + After : {plan.headline}",
            "",
            "SKILL ORDER (Grounded Only — Reordered for ATS Relevance)",
            f"  - Before: {orig_skills}",
            f"  + After : {new_skills}",
        ]
        if plan.rejected_ungrounded_skills:
            lines.extend(
                [
                    "",
                    "GUARDRAIL BLOCKED (Not Found in Source Resume)",
                    "  ! Stripped: " + ", ".join(plan.rejected_ungrounded_skills),
                ]
            )
        if original_bullets and plan.ranked_bullets:
            lines.extend(
                [
                    "",
                    "TOP EXPERIENCE BULLET",
                    f"  - Before #1: {original_bullets[0][:110]}",
                    f"  + After  #1: {plan.ranked_bullets[0][:110]}",
                ]
            )
        return "\n".join(lines)

    def build_plan(
        self,
        profile: CandidateProfile,
        job: JobOpportunity,
        extra_skills: list[str] | None = None,
    ) -> TailoredResumePlan:
        """Build a grounded TailoredResumePlan prioritizing matched skills without inventing content."""
        raw_text = self._load_source_resume_text(profile)

        # Candidate order: matched skills first, then any requested extras, then remaining profile skills
        proposed = list(job.matched_skills) + list(extra_skills or []) + list(profile.skills)
        grounded_skills, rejected = self.verify_grounding(proposed, raw_text, profile)
        if not grounded_skills:
            grounded_skills = normalize_skill_list(profile.skills)[:18]

        top_skills = ", ".join(grounded_skills[:4]) or (profile.primary_role or "Software Development")
        role = (profile.primary_role or job.title).strip()
        headline = f"{role} | {top_skills}"
        exp_str = f"{profile.years_experience}+ years of experience" if profile.years_experience else "hands-on experience"
        seniority = (profile.seniority or "").strip()
        role_lower = role.lower()
        starts_with_seniority = role_lower.startswith(
            ("senior ", "sr ", "sr. ", "junior ", "jr ", "jr. ", "lead ", "principal ", "staff ", "associate ")
        )
        if seniority and not starts_with_seniority and not role_lower.startswith(seniority.lower()):
            summary_role = f"{seniority} {role}"
        elif starts_with_seniority or (seniority and role_lower.startswith(seniority.lower())):
            summary_role = role
        else:
            summary_role = f"Experienced {role}"
        summary = (
            f"{summary_role} with {exp_str} "
            f"working with {top_skills}. "
            f"Focused on delivering impact for {job.title} at {job.company} ({job.location})."
        )

        orig_bullets = self._extract_original_lines(raw_text)
        ranked_bullets = self._extract_and_rank_bullets(raw_text, grounded_skills, job.full_description)
        gap_report = self.build_gap_report(job, profile, raw_text)

        plan = TailoredResumePlan(
            headline=headline,
            summary=summary,
            prioritized_skills=grounded_skills[:18],
            ranked_bullets=ranked_bullets,
            education=profile.education_summary or "",
            gap_report=gap_report,
            rejected_ungrounded_skills=rejected,
            source_resume_text=raw_text,
        )
        plan.before_after_diff = self.build_before_after_diff(profile, plan, orig_bullets)
        return plan

    @staticmethod
    def _extract_original_lines(raw_text: str) -> list[str]:
        return [
            ln.lstrip("-•* ").strip()
            for ln in raw_text.split("\n")
            if len(ln.strip()) >= 18
        ][:10]

    @staticmethod
    def _extract_and_rank_bullets(
        raw_text: str, prioritized_skills: list[str], jd_text: str
    ) -> list[str]:
        """Preserve full resume experience/project sections while bubbling JD-relevant bullets up within each block."""
        lines = [ln.strip() for ln in raw_text.split("\n") if ln.strip()]
        if not lines:
            return []

        kw_set = {s.lower() for s in prioritized_skills}
        jd_words = set(re.findall(r"[a-z0-9+#.]{3,}", (jd_text or "").lower()))

        def _bullet_score(txt: str) -> int:
            low = txt.lower()
            kw_hits = sum(
                3 for k in kw_set
                if k and re.search(r"(?<![a-z0-9+#])" + re.escape(k) + r"(?![a-z0-9+#])", low)
            )
            return kw_hits + min(5, len(set(re.findall(r"[a-z0-9+#.]{3,}", low)) & jd_words))

        section_lines: list[str] = []
        bullet_buf: list[str] = []
        in_body = False

        def flush_bullets() -> None:
            if bullet_buf:
                bullet_buf.sort(key=_bullet_score, reverse=True)
                section_lines.extend(bullet_buf)
                bullet_buf.clear()

        for ln in lines:
            upper = ln.upper().strip(" :-•|#*")
            is_bullet = ln.startswith(("-", "•", "*"))
            if (
                not is_bullet
                and len(ln) <= 45
                and any(
                    upper.startswith(h)
                    for h in ("WORK EXPERIENCE", "EXPERIENCE", "EMPLOYMENT", "PROJECTS", "KEY PROJECTS", "CERTIFICATIONS")
                )
            ):
                flush_bullets()
                in_body = True
                section_lines.append(f"[{upper}]")
                continue
            if not is_bullet and len(ln) <= 45 and upper.startswith(("EDUCATION", "ACADEMIC")):
                flush_bullets()
                in_body = False
                continue
            if in_body:
                if ln.startswith(("-", "•", "*")):
                    bullet_buf.append(ln.lstrip("-•* ").strip())
                else:
                    flush_bullets()
                    section_lines.append(ln)
        flush_bullets()

        if not section_lines:
            raw_bullets = [ln.lstrip("-•* ").strip() for ln in lines if len(ln.strip()) >= 18]
            section_lines = sorted(raw_bullets, key=_bullet_score, reverse=True)

        return section_lines[:28]

    def _enforce_grounding_before_export(
        self, profile: CandidateProfile, plan: TailoredResumePlan
    ) -> list[str]:
        """Strict pre-export guardrail: strip any skill not grounded in the source resume."""
        source_text = plan.source_resume_text or self._load_source_resume_text(profile)
        verified, rejected = self.verify_grounding(plan.prioritized_skills, source_text, profile)
        plan.prioritized_skills = verified
        plan.rejected_ungrounded_skills = rejected
        return rejected

    def export_pdf(self, profile: CandidateProfile, job: JobOpportunity, plan: TailoredResumePlan) -> Path:
        # Lazy-import ReportLab so app cold startup doesn't pay PDF layout import cost
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import LETTER
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import inch
        from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

        self._enforce_grounding_before_export(profile, plan)
        fname = f"Tailored_{_safe_filename(job.company)}_{_safe_filename(job.title)}.pdf"
        target = self.output_dir / fname

        def _p(text: str) -> str:
            return _xml_escape(_pdf_safe(text))

        doc = SimpleDocTemplate(
            str(target),
            pagesize=LETTER,
            leftMargin=0.65 * inch,
            rightMargin=0.65 * inch,
            topMargin=0.6 * inch,
            bottomMargin=0.6 * inch,
            title=f"{profile.full_name or 'Candidate'} - {job.title}",
        )

        ink = colors.HexColor("#0F172A")
        slate = colors.HexColor("#334155")
        muted = colors.HexColor("#475569")
        accent = colors.HexColor("#0F766E")
        rule_color = colors.HexColor("#CBD5E1")

        st_name = ParagraphStyle("Name", fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=ink)
        st_headline = ParagraphStyle(
            "Headline", fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=accent, spaceAfter=3
        )
        st_contact = ParagraphStyle(
            "Contact", fontName="Helvetica", fontSize=9, leading=12.5, textColor=muted, spaceAfter=10
        )
        st_sec = ParagraphStyle(
            "Section",
            fontName="Helvetica-Bold",
            fontSize=10.5,
            leading=14,
            textColor=ink,
            spaceBefore=10,
            spaceAfter=2,
        )
        st_sub = ParagraphStyle(
            "SubHead",
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=13.5,
            textColor=ink,
            spaceBefore=6,
            spaceAfter=2,
        )
        st_body = ParagraphStyle("Body", fontName="Helvetica", fontSize=9.8, leading=13.8, textColor=slate, spaceAfter=4)
        st_bullet = ParagraphStyle(
            "Bullet",
            fontName="Helvetica",
            fontSize=9.6,
            leading=13.5,
            textColor=slate,
            leftIndent=14,
            firstLineIndent=-8,
            spaceAfter=2.5,
        )

        story: list = [
            Paragraph(_p(profile.full_name or "Candidate Resume"), st_name),
            Paragraph(_p(plan.headline), st_headline),
        ]
        contact_parts = [
            p for p in (profile.email, profile.phone, profile.location, profile.linkedin_url, profile.portfolio_url) if p
        ]
        if contact_parts:
            story.append(Paragraph(_p("  |  ".join(contact_parts)), st_contact))

        def _add_section(title: str) -> None:
            story.append(Paragraph(_p(title), st_sec))
            story.append(HRFlowable(width="100%", thickness=0.8, color=rule_color, spaceBefore=0, spaceAfter=5))

        _add_section("PROFESSIONAL SUMMARY")
        story.append(Paragraph(_p(plan.summary), st_body))

        _add_section("RELEVANT TECHNICAL SKILLS")
        story.append(Paragraph(_p(", ".join(plan.prioritized_skills)), st_body))

        if plan.ranked_bullets:
            _add_section("EXPERIENCE & PROJECTS")
            for b in plan.ranked_bullets:
                if b.startswith("[") and b.endswith("]"):
                    story.append(Paragraph(_p(b.strip("[]")), st_sub))
                elif "|" in b and len(b) <= 105:
                    story.append(Paragraph(_p(b), st_sub))
                else:
                    story.append(Paragraph(f"-  {_p(b)}", st_bullet))

        if plan.education:
            _add_section("EDUCATION")
            story.append(Paragraph(_p(plan.education), st_body))

        story.append(Spacer(1, 4))
        doc.build(story)
        return target

    def export_docx(self, profile: CandidateProfile, job: JobOpportunity, plan: TailoredResumePlan) -> Path:
        # Lazy-import python-docx only when exporting Word resumes
        from docx import Document
        from docx.shared import Pt

        self._enforce_grounding_before_export(profile, plan)
        fname = f"Tailored_{_safe_filename(job.company)}_{_safe_filename(job.title)}.docx"
        target = self.output_dir / fname
        doc = Document()

        title_p = doc.add_paragraph()
        r = title_p.add_run(profile.full_name or "Candidate Resume")
        r.bold = True
        r.font.size = Pt(18)

        hl_p = doc.add_paragraph()
        r2 = hl_p.add_run(plan.headline)
        r2.bold = True
        r2.font.size = Pt(11)

        contact_parts = [
            p for p in (profile.email, profile.phone, profile.location, profile.linkedin_url, profile.portfolio_url) if p
        ]
        if contact_parts:
            doc.add_paragraph(" | ".join(contact_parts))

        doc.add_heading("Professional Summary", level=2)
        doc.add_paragraph(plan.summary)

        doc.add_heading("Relevant Technical Skills", level=2)
        doc.add_paragraph(", ".join(plan.prioritized_skills))

        if plan.ranked_bullets:
            doc.add_heading("Experience & Projects", level=2)
            for b in plan.ranked_bullets:
                if b.startswith("[") and b.endswith("]"):
                    doc.add_heading(b.strip("[]").title(), level=3)
                else:
                    doc.add_paragraph(b, style="List Bullet")

        if plan.education:
            doc.add_heading("Education", level=2)
            doc.add_paragraph(plan.education)

        doc.save(str(target))
        return target
