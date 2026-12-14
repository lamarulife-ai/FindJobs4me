"""Tests for overlapping micro-chunks, 5 golden resumes, forced DLL fallback, and guarded resume tailoring."""

from __future__ import annotations

import sys
from pathlib import Path

from docx import Document

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from job_pilot.models import CandidateProfile, JobOpportunity
from job_pilot.needle_engine import Needle2Engine
from job_pilot.resume_parser import chunk_resume_for_needle2
from job_pilot.resume_tailor import ResumeTailorService


def test_overlapping_chunks_preserve_split_skill_and_date_boundaries() -> None:
    # Construct a long single experience paragraph where "Python, Selenium, Playwright" and "2021 - 2024" sit across boundary
    filler_a = "Developed distributed backend services and telemetry modules. " * 9  # ~540 chars
    boundary_phrase = "Key stack: Python, Selenium, Playwright (2021 - 2024). "
    filler_b = "Delivered automated CI pipelines across cloud environments. " * 6
    text = f"EXPERIENCE\n{filler_a}{boundary_phrase}{filler_b}"

    chunks = chunk_resume_for_needle2(text, max_chars=540, overlap_chars=90)
    assert len(chunks) >= 2
    # At least one chunk must hold the entire intact boundary phrase (not broken across boundary!)
    assert any("Python, Selenium, Playwright" in ch.text for ch in chunks)
    assert any("2021 - 2024" in ch.text for ch in chunks)


def test_forced_dll_unavailable_fallback_and_five_golden_resumes(tmp_path: Path, monkeypatch) -> None:
    """Force libneedle.dll to raise OSError(WinError 4551) and verify heuristic fallback across 5 golden resumes."""
    import needle

    def _blocked_dll(*_args, **_kwargs):
        raise OSError("[WinError 4551] An application control policy has blocked libneedle.dll")

    monkeypatch.setattr(needle, "Needle", _blocked_dll)
    monkeypatch.setattr(needle, "extract", _blocked_dll)

    engine = Needle2Engine()
    status = engine.warmup()
    assert engine.is_fallback is True
    assert "Fallback" in status

    # 1. Golden Resume: Fresher IT
    r1 = tmp_path / "golden_fresher.txt"
    r1.write_text(
        "Riya Kumari\nJunior Software Developer\nriya.dev@example.com | +91 91234 56789 | Patna, Bihar\n\n"
        "SKILLS\nPython, JS, Postgres, Git, HTML, CSS\n\n"
        "EDUCATION\nB.Tech Computer Science, NIT Patna (2026)\n",
        encoding="utf-8",
    )
    p1 = engine.analyze_resume(r1)
    assert p1.full_name == "Riya Kumari"
    assert p1.email == "riya.dev@example.com"
    assert "Python" in p1.skills and "JavaScript" in p1.skills and "PostgreSQL" in p1.skills

    # 2. Golden Resume: Senior Backend Engineer
    r2 = tmp_path / "golden_senior.txt"
    r2.write_text(
        "Vikram Singh\nSenior Python Backend Engineer\nvikram@cloud.in | 7 years of experience\n\n"
        "TECHNICAL SKILLS\nPython, FastAPI, Django, Docker, k8s, AWS, Redis\n\n"
        "WORK EXPERIENCE\nSenior Python Backend Engineer | TechCorp | 2020 - Present\n"
        "- Scaled FastAPI microservices on AWS EKS.\n",
        encoding="utf-8",
    )
    p2 = engine.analyze_resume(r2)
    assert p2.years_experience == 7
    assert "Kubernetes" in p2.skills and "FastAPI" in p2.skills

    # 3. Golden Resume: Non-IT Civil Engineer
    r3 = tmp_path / "golden_non_it.txt"
    r3.write_text(
        "Manoj Verma\nCivil Site Engineer\nmanoj.civil@example.com | 5 years of experience\n\n"
        "SKILLS\nAutoCAD, RCC Estimation, Site Supervision, Excel\n",
        encoding="utf-8",
    )
    p3 = engine.analyze_resume(r3)
    assert "civil" in p3.primary_role.lower()
    assert p3.years_experience == 5

    # 4. Golden Resume: Messy spacing & synonyms
    r4 = tmp_path / "golden_messy.txt"
    r4.write_text(
        "   Ankit   Jha   |   QA Automation Engineer  \n"
        "  ankit.qa@example.com   |   3+ years of experience\n"
        "Tools:   Selenium WebDriver ,   Playwright ,   Pytest ,   CICD ,  GenAI \n",
        encoding="utf-8",
    )
    p4 = engine.analyze_resume(r4)
    assert {"Selenium", "Playwright", "Pytest", "CI/CD", "LLMs"}.issubset(set(p4.skills))

    # 5. Golden Resume: Two-column DOCX table layout
    r5 = tmp_path / "golden_twocol.docx"
    doc = Document()
    doc.add_paragraph("Priya Nair — Data Engineer")
    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "priya.data@example.com"
    tbl.cell(0, 1).text = "Skills: PySpark, SQL, Airflow, Snowflake"
    tbl.cell(1, 0).text = "4 years of experience"
    tbl.cell(1, 1).text = "Built ETL pipelines in Apache Kafka and dbt."
    doc.save(str(r5))
    p5 = engine.analyze_resume(r5)
    assert p5.email == "priya.data@example.com"
    assert {"Apache Spark", "SQL", "Airflow", "Snowflake"}.issubset(set(p5.skills))

    # Tool-call planner must also gracefully succeed under fallback mode
    plan = engine.plan_web_search(p2)
    assert "engineer" in plan.role_query.lower() or "python" in plan.role_query.lower()
    assert any(t.engine_mode == "Heuristic Fallback" for t in engine.traces)


def test_tailor_resume_grounding_guardrail_blocks_invented_skills(tmp_path: Path) -> None:
    resume_txt = (
        "Aarav Sharma\nPython Backend Engineer\n\n"
        "SKILLS\nPython, FastAPI, PostgreSQL, Docker\n\n"
        "WORK EXPERIENCE\nBackend Engineer | CloudCo | 2022 - Present\n"
        "- Built React dashboards for internal reporting.\n"
        "- Architected async FastAPI and PostgreSQL APIs in Docker.\n"
    )
    resume_file = tmp_path / "source.txt"
    resume_file.write_text(resume_txt, encoding="utf-8")

    prof = CandidateProfile(
        full_name="Aarav Sharma",
        email="aarav@example.com",
        primary_role="Python Backend Engineer",
        years_experience=4,
        skills=["Python", "FastAPI", "PostgreSQL", "Docker"],
        resume_path=str(resume_file),
    )
    job = JobOpportunity(
        job_id="g1",
        title="Python Backend Developer",
        company="Patna Cloud",
        location="Patna, Bihar, India",
        work_mode="On-site",
        source="LinkedIn",
        ats_type="LinkedIn",
        apply_url="https://example.test/1",
        matched_skills=["Python", "FastAPI", "PostgreSQL"],
        missing_skills=["Kubernetes", "Rust"],
        must_have_skills=["Python", "FastAPI", "Kubernetes"],
        nice_to_have_skills=["Rust"],
        full_description="Requirements: Python, FastAPI, Kubernetes.\nNice to have: Rust.",
    )

    svc = ResumeTailorService(output_dir=tmp_path)
    # Try passing ungrounded skills — guardrail must strip them!
    plan = svc.build_plan(prof, job, extra_skills=["Kubernetes", "Rust"])
    assert "Kubernetes" not in plan.prioritized_skills
    assert "Rust" not in plan.prioritized_skills
    assert set(plan.rejected_ungrounded_skills) == {"Kubernetes", "Rust"}

    # Gap report explicitly advises about missing must-have/nice-to-have
    assert any("MUST-HAVE GAP" in line and "Kubernetes" in line for line in plan.gap_report)
    assert any("NICE-TO-HAVE GAP" in line and "Rust" in line for line in plan.gap_report)
    assert "Before:" in plan.before_after_diff and "After :" in plan.before_after_diff

    # Even if user manually injects an ungrounded skill before export, export strips it!
    plan.prioritized_skills.append("Blockchain")
    pdf_path = svc.export_pdf(prof, job, plan)
    docx_path = svc.export_docx(prof, job, plan)
    assert "Blockchain" not in plan.prioritized_skills
    assert pdf_path.exists() and pdf_path.stat().st_size > 500
    assert docx_path.exists() and docx_path.stat().st_size > 500
