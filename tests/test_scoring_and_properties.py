"""Scoring boundary unit tests, skill synonyms, must-have vs nice-to-have tiers, and property invariants."""

from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from job_pilot.config import AppConfig
from job_pilot.job_search import extract_jd_skill_tiers, normalize_skill, normalize_skill_list
from job_pilot.models import CandidateProfile, JobOpportunity, SearchQueryPlan
from job_pilot.scoring import format_score_breakdown, score_job


def _make_job(
    title: str = "Python Backend Engineer",
    location: str = "Patna, Bihar, India",
    work_mode: str = "On-site",
    desc: str = "",
) -> JobOpportunity:
    return JobOpportunity(
        job_id="j_test",
        title=title,
        company="TestCorp",
        location=location,
        work_mode=work_mode,
        source="LinkedIn",
        ats_type="LinkedIn",
        apply_url="https://example.com/job/1",
        full_description=desc,
    )


def test_skill_synonym_normalization() -> None:
    assert normalize_skill("JS") == "JavaScript"
    assert normalize_skill("Postgres") == "PostgreSQL"
    assert normalize_skill("Selenium WebDriver") == "Selenium"
    assert normalize_skill("k8s") == "Kubernetes"
    assert normalize_skill("GenAI") == "LLMs"
    assert normalize_skill("nodejs") == "Node.js"
    assert normalize_skill("reactjs") == "React"
    deduped = normalize_skill_list(["JS", "javascript", "Postgres", "PostgreSQL", "Selenium WebDriver"])
    assert deduped == ["JavaScript", "PostgreSQL", "Selenium"]


def test_must_have_vs_nice_to_have_extraction_and_penalty() -> None:
    jd = (
        "Requirements:\n"
        "- Strong experience with Python, FastAPI, PostgreSQL, and Docker.\n\n"
        "Nice to have:\n"
        "- Familiarity with Kubernetes and Apache Kafka is a plus.\n"
    )
    must, nice = extract_jd_skill_tiers("Python Backend Developer", jd)
    assert {"Python", "FastAPI", "PostgreSQL", "Docker"}.issubset(set(must))
    assert "Kubernetes" in nice
    assert "Kubernetes" not in must

    cfg = AppConfig()
    # Candidate A has all must-haves, misses nice-to-have Kubernetes/Kafka
    prof_a = CandidateProfile(
        primary_role="Python Backend Developer",
        years_experience=4,
        home_state="Bihar",
        skills=["Python", "FastAPI", "PostgreSQL", "Docker"],
    )
    # Candidate B has nice-to-haves + Python, misses must-haves FastAPI/PostgreSQL/Docker
    prof_b = CandidateProfile(
        primary_role="Python Backend Developer",
        years_experience=4,
        home_state="Bihar",
        skills=["Python", "Kubernetes", "Apache Kafka"],
    )
    job_a = _make_job(desc=jd)
    job_b = _make_job(desc=jd)
    score_a, bd_a = score_job(job_a, prof_a, config=cfg)
    score_b, bd_b = score_job(job_b, prof_b, config=cfg)
    assert bd_a["skills"] > bd_b["skills"]
    assert score_a > score_b


def test_non_it_cap_exact_boundary() -> None:
    cfg = AppConfig()
    prof = CandidateProfile(
        primary_role="Senior Python Engineer",
        years_experience=6,
        home_state="Bihar",
        skills=["Python", "FastAPI", "SQL", "AWS", "Docker"],
    )
    # Non-IT Civil Engineer in home state matching experience & location — still capped strictly at 38%
    civil = _make_job(
        title="Civil Site Engineer",
        location="Patna, Bihar, India",
        desc="Require 3+ years experience in civil construction, RCC, AutoCAD, SQL, Python reporting.",
    )
    score, _ = score_job(civil, prof, config=cfg)
    assert civil.category == "NON_IT"
    assert score <= cfg.weights.non_it_cap == 38


def test_experience_gap_boundaries() -> None:
    cfg = AppConfig()
    jd = "Requirements: Minimum 5 years of experience building Python and FastAPI APIs."

    scores: dict[int, int] = {}
    for yrs in (2, 3, 4, 5, 6):
        prof = CandidateProfile(primary_role="Python Developer", years_experience=yrs, skills=["Python", "FastAPI"])
        job = _make_job(desc=jd)
        _, bd = score_job(job, prof, config=cfg)
        scores[yrs] = bd["exp"]

    assert scores[5] == 15  # exact match
    assert scores[6] == 15  # exceeds minimum
    assert scores[4] == 11  # -1 year gap
    assert scores[3] == 7   # -2 year gap
    assert scores[2] == 3   # -3 year gap


def test_all_indian_states_have_equal_preference_by_default() -> None:
    """With default equal-preference mode, every Indian state gets identical full region points."""
    cfg = AppConfig()
    prof = CandidateProfile(
        primary_role="Python Developer",
        years_experience=4,
        skills=["Python", "FastAPI"],
    )
    cities = [
        "Patna, Bihar, India",
        "Bengaluru, Karnataka, India",
        "Pune, Maharashtra, India",
        "Chennai, Tamil Nadu, India",
        "Guwahati, Assam, India",
        "New Delhi, Delhi, India",
        "Kochi, Kerala, India",
    ]
    region_scores = []
    for loc in cities:
        _, bd = score_job(_make_job(location=loc, work_mode="On-site"), prof, config=cfg)
        region_scores.append(bd["region"])
    assert len(set(region_scores)) == 1
    assert region_scores[0] == cfg.weights.region_max == 15


def test_configurable_home_state_and_remote_proximity_tiers() -> None:
    cfg = AppConfig(home_state="Maharashtra")
    prof = CandidateProfile(
        primary_role="Python Developer",
        years_experience=4,
        home_state="Maharashtra",
        skills=["Python", "FastAPI"],
    )

    _, bd_home = score_job(_make_job(location="Pune, Maharashtra, India"), prof, config=cfg)
    _, bd_remote = score_job(_make_job(location="Bengaluru, Karnataka, India", work_mode="Remote"), prof, config=cfg)
    _, bd_neighbor = score_job(_make_job(location="Ahmedabad, Gujarat, India", work_mode="On-site"), prof, config=cfg)
    _, bd_other = score_job(_make_job(location="Patna, Bihar, India", work_mode="On-site"), prof, config=cfg)
    _, bd_foreign = score_job(_make_job(location="Berlin, Germany", work_mode="On-site"), prof, config=cfg)

    assert bd_home["region"] == 15
    assert bd_remote["region"] == 12
    assert bd_neighbor["region"] == 11
    assert bd_other["region"] == 6
    assert bd_foreign["region"] == 0


def test_zero_vs_all_skills_and_history_boost_and_breakdown_format() -> None:
    cfg = AppConfig()
    jd = "Need Python, FastAPI, PostgreSQL, Docker, AWS. 3+ years experience."

    prof_none = CandidateProfile(primary_role="Python Backend Engineer", years_experience=4, home_state="Bihar", skills=[])
    prof_all = CandidateProfile(
        primary_role="Python Backend Engineer",
        years_experience=4,
        home_state="Bihar",
        skills=["Python", "FastAPI", "PostgreSQL", "Docker", "AWS"],
    )
    job_none = _make_job(desc=jd)
    job_all = _make_job(desc=jd)

    s_none, bd_none = score_job(job_none, prof_none, config=cfg)
    s_all, bd_all = score_job(job_all, prof_all, config=cfg)
    assert bd_none["skills"] == 0
    assert bd_all["skills"] == 40
    assert s_all > s_none

    # History boost should increase score for applied skills
    job_hist = _make_job(desc=jd)
    s_hist, bd_hist = score_job(
        job_hist,
        prof_none,
        config=cfg,
        history_prefs={"applied_skills": {"Python", "FastAPI"}, "skipped_skills": set()},
    )
    assert bd_hist["history"] > 0
    assert s_hist >= s_none

    # Explainable score breakdown format
    formatted = format_score_breakdown(job_none, config=cfg)
    assert "Role " in formatted and "/30" in formatted
    assert "Skills 0/40" in formatted
    assert "Missing:" in formatted


def test_property_score_always_within_0_to_100() -> None:
    """Property-based invariant: across hundreds of randomized inputs, score is always in [0, 100]."""
    rng = random.Random(42)
    roles = ["Python Developer", "Civil Engineer", "Sales Executive", "Staff Architect", "QA Automation", ""]
    locations = ["Patna, Bihar, India", "Pune, Maharashtra", "Remote - India", "Berlin, Germany", ""]
    modes = ["Remote", "Hybrid", "On-site", ""]
    skill_pool = ["Python", "JS", "Postgres", "Docker", "AWS", "k8s", "Selenium WebDriver", "Java", "Excel", "AutoCAD"]
    cfg = AppConfig()

    for _ in range(250):
        cand_skills = rng.sample(skill_pool, k=rng.randint(0, len(skill_pool)))
        jd_skills = rng.sample(skill_pool, k=rng.randint(0, len(skill_pool)))
        prof = CandidateProfile(
            primary_role=rng.choice(roles),
            years_experience=rng.randint(0, 25),
            home_state=rng.choice(["Bihar", "Maharashtra", "Karnataka", "Delhi"]),
            skills=cand_skills,
        )
        req_yrs = rng.choice(["", "0-1 years", "2-4 years", "5+ years experience", "10+ years"])
        jd = f"Requirements: {', '.join(jd_skills[:4])}. {req_yrs}\nNice to have: {', '.join(jd_skills[4:])}"
        job = _make_job(
            title=rng.choice(roles) or "Engineer",
            location=rng.choice(locations),
            work_mode=rng.choice(modes),
            desc=jd,
        )
        hist = {
            "applied_skills": set(rng.sample(skill_pool, k=rng.randint(0, 4))),
            "skipped_skills": set(rng.sample(skill_pool, k=rng.randint(0, 4))),
        }
        score, bd = score_job(job, prof, SearchQueryPlan(role_query=prof.primary_role or "Dev"), config=cfg, history_prefs=hist)
        assert 0 <= score <= 100
        assert 0 <= bd["role"] <= cfg.weights.role_max
        assert 0 <= bd["skills"] <= cfg.weights.skills_max
        assert 0 <= bd["exp"] <= cfg.weights.exp_max
        assert 0 <= bd["region"] <= cfg.weights.region_max
