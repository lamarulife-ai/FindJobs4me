"""Explainable, configurable 4-pillar job-to-profile scoring engine with must-have vs nice-to-have tiers & history tuning."""

from __future__ import annotations

import re

from rapidfuzz import fuzz

from job_pilot.config import AppConfig, load_config
from job_pilot.job_search import (
    NON_IT_SKILLS,
    detect_skills_in_text,
    extract_jd_skill_tiers,
    normalize_skill,
    normalize_skill_list,
)
from job_pilot.models import CandidateProfile, JobOpportunity, SearchQueryPlan
from job_pilot.regions import classify_indian_region, neighbors_for_state
from job_pilot.relevance import classify_job_category

_ROLE_STOPWORDS = {"senior", "junior", "mid", "lead", "principal", "staff", "sr", "jr"}
_GENERIC_TITLES = {"engineer", "developer", "executive", "manager", "analyst", "associate", "intern", "trainee"}
_WEAK_IT_SKILLS = {"Excel", "Agile", "Scrum", "Jira"}
_SOFTWARE_ROLE_TOKENS = frozenset({
    "software", "backend", "frontend", "fullstack", "full", "stack", "web", "mobile",
    "application", "applications", "api", "platform", "devops", "cloud", "sre",
    "qa", "test", "testing", "sdet", "python", "java", "javascript", "typescript",
    "react", "angular", "vue", "node", "nodejs", "php", "dotnet", "kotlin", "swift",
    "ruby", "golang", "rust", "scala", "android", "ios", "flutter", "embedded",
    "firmware", "aws", "azure", "gcp", "kubernetes", "docker",
})


def profile_is_it(profile: CandidateProfile) -> bool:
    """Return True if candidate profile is predominantly IT / software engineering."""
    norm_skills = normalize_skill_list(profile.skills)
    excluded = _WEAK_IT_SKILLS | NON_IT_SKILLS
    strong = [s for s in detect_skills_in_text(" ".join(norm_skills)) if s not in excluded]
    return len(strong) >= 2 or classify_job_category(profile.primary_role or "", "", None) == "IT"


def extract_jd_experience_range(text: str) -> tuple[int, int | None] | None:
    """Parse required minimum (and optional maximum) years of experience from a JD."""
    lower = (text or "").lower()
    yrs = r"(?:years?|yrs?\.?)"
    m = re.search(rf"(\d{{1,2}})\s*(?:to|-|–)\s*(\d{{1,2}})\s*\+?\s*{yrs}", lower)
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
        if lo <= hi <= 35:
            return lo, hi
    m2 = re.search(rf"(\d{{1,2}})\s*\+?\s*{yrs}(?:\s+of)?(?:\s+\w+){{0,2}}\s+experience", lower)
    if m2:
        val = int(m2.group(1))
        if val <= 35:
            return val, None
    m3 = re.search(rf"(?:minimum|at\s+least|min\.?)\s+(\d{{1,2}})\s*\+?\s*{yrs}", lower)
    if m3:
        val = int(m3.group(1))
        if val <= 35:
            return val, None
    m4 = re.search(rf"experience\s*(?:of|:|–|-|=)?\s*(\d{{1,2}})\s*\+?\s*{yrs}", lower)
    if m4:
        val = int(m4.group(1))
        if val <= 35:
            return val, None
    if re.search(rf"\b(?:fresher|0\s*[-–]\s*1\s*{yrs}|entry[- ]level)\b", lower):
        return 0, 1
    return None


def score_job(
    job: JobOpportunity,
    profile: CandidateProfile,
    plan: SearchQueryPlan | None = None,
    config: AppConfig | None = None,
    history_prefs: dict[str, set[str]] | None = None,
) -> tuple[int, dict[str, int]]:
    """Compute explainable 0-100 score and populate job breakdown/skill fields in-place."""
    cfg = config or load_config()
    w = cfg.weights

    job.category = classify_job_category(job.title, job.full_description, job.tags)

    # Extract must-have vs nice-to-have skills from JD
    must_skills, nice_skills = extract_jd_skill_tiers(job.title, job.full_description, job.tags)
    all_jd_skills = normalize_skill_list(must_skills + nice_skills)

    # Normalize candidate skills (both direct tokens & canonical synonyms)
    cand_norm = normalize_skill_list(profile.skills)
    cand_lower = {s.lower() for s in cand_norm}
    for detected in detect_skills_in_text(" ".join(profile.skills)):
        cand_lower.add(detected.lower())

    matched: list[str] = []
    missing_must: list[str] = []
    missing_nice: list[str] = []

    for sk in must_skills:
        if sk.lower() in cand_lower:
            matched.append(sk)
        else:
            missing_must.append(sk)
    for sk in nice_skills:
        if sk.lower() in cand_lower:
            if sk.lower() not in {m.lower() for m in matched}:
                matched.append(sk)
        else:
            missing_nice.append(sk)

    # Also match custom non-taxonomy candidate skills appearing as whole tokens in JD
    lower_jd = f"{job.title} {job.full_description}".lower()
    for raw_sk in cand_norm:
        if len(raw_sk) >= 2 and raw_sk.lower() not in {m.lower() for m in matched}:
            pattern = r"(?<![a-z0-9])" + re.escape(raw_sk.lower()) + r"(?![a-z0-9])"
            if re.search(pattern, lower_jd):
                matched.append(raw_sk)

    # 1. Role & Domain Fit (0..role_max)
    target_role = (profile.primary_role or (plan.role_query if plan else "") or "Software Engineer").lower()
    role_tokens = {w_tok for w_tok in re.findall(r"[a-z0-9+#.]{2,}", target_role) if w_tok not in _ROLE_STOPWORDS}
    title_tokens = set(re.findall(r"[a-z0-9+#.]{2,}", job.title.lower()))
    sim = fuzz.token_set_ratio(target_role, job.title.lower())

    # Cap similarity when the domain-specific tokens don't overlap at all.
    # e.g. "Data Engineer" vs "Civil Engineer" — both share "engineer" (generic)
    # but have no domain overlap ("data" / "civil"), so cap the score hard.
    domain_tokens = role_tokens - _GENERIC_TITLES
    shares_software_domain = bool(
        domain_tokens & _SOFTWARE_ROLE_TOKENS and title_tokens & _SOFTWARE_ROLE_TOKENS
    )
    if domain_tokens and not (domain_tokens & title_tokens) and not shares_software_domain:
        sim = min(sim, 34.0)
    elif not domain_tokens and not ((role_tokens - _GENERIC_TITLES) & title_tokens):
        # Fully generic role (e.g. "Engineer") — still apply the structural cap
        sim = min(sim, 34.0)
    role_pts = int(round((sim / 100.0) * w.role_max))

    # 2. Must-Have vs Nice-to-Have Skill Coverage (0..skills_max)
    title_lower = job.title.lower()
    if all_jd_skills:
        total_weight = 0.0
        hit_weight = 0.0
        for sk in must_skills:
            wt = 3.0 if sk.lower() in title_lower else 2.0
            total_weight += wt
            if sk.lower() in cand_lower:
                hit_weight += wt
        for sk in nice_skills:
            wt = 1.0
            total_weight += wt
            if sk.lower() in cand_lower:
                hit_weight += wt

        denom = max(4.0, min(total_weight, 14.0))
        coverage = min(1.0, hit_weight / denom)
        # Explicit penalty when missing critical must-have skills
        must_miss_penalty = min(0.25, len(missing_must) * 0.04) if must_skills else 0.0
        effective = max(0.0, coverage - must_miss_penalty * (1.0 - coverage))
        skill_pts = int(round(effective * w.skills_max))
    else:
        skill_pts = min(int(round(w.skills_max * 0.65)), len(matched) * 8 + (6 if matched else 0))

    # 3. Seniority & Experience Fit (0..exp_max)
    exp_pts = int(round(w.exp_max * 0.73))  # neutral ~11/15 when JD omits years
    exp_range = extract_jd_experience_range(lower_jd)
    cand_years = max(0, int(profile.years_experience or 0))
    if exp_range is not None:
        req_min, req_max = exp_range
        if cand_years >= req_min:
            if req_max is not None and (cand_years - req_max) > 5:
                exp_pts = int(round(w.exp_max * 0.80))  # slightly overqualified
            else:
                exp_pts = w.exp_max
        else:
            gap = req_min - cand_years
            if gap == 1:
                exp_pts = int(round(w.exp_max * 0.73))  # 11/15
            elif gap == 2:
                exp_pts = int(round(w.exp_max * 0.47))  # 7/15
            else:
                exp_pts = int(round(w.exp_max * 0.20))  # 3/15
    elif any(k in title_lower for k in ("principal", "staff", "director", "architect")) and cand_years < 5:
        exp_pts = int(round(w.exp_max * 0.27))

    # 4. Region Proximity (0..region_max) — All Indian states have equal preference by default
    home_state = (profile.home_state or cfg.home_state or "All India (Equal)").strip()
    equal_all_india = home_state in ("", "All India (Equal)", "All India")
    region = classify_indian_region(job.location)
    loc_lower = (job.location or "").lower()
    is_remote = "remote" in (job.work_mode or "").lower() or "remote" in loc_lower
    is_worldwide_remote = is_remote and (
        bool(plan and plan.worldwide_remote)
        or any(tok in loc_lower for tok in ("worldwide", "anywhere", "global", "international"))
    )

    if equal_all_india:
        if region is not None:
            region_pts = w.region_max  # Equal full score for every Indian state
        elif is_worldwide_remote:
            region_pts = min(w.region_max, w.remote_proximity_points)
        else:
            region_pts = 0
    else:
        if region == home_state:
            region_pts = w.region_max
        elif is_remote and (region is not None or is_worldwide_remote):
            region_pts = min(w.region_max, w.remote_proximity_points)
        elif region in neighbors_for_state(home_state):
            region_pts = int(round(w.region_max * 0.73))  # 11/15
        elif region is not None:
            region_pts = int(round(w.region_max * 0.40))  # 6/15
        else:
            region_pts = 0

    # 5. Optional History Learning Boost (-3..+5)
    history_boost = 0
    if history_prefs:
        applied_sk = {normalize_skill(s).lower() for s in history_prefs.get("applied_skills", set())}
        skipped_sk = {normalize_skill(s).lower() for s in history_prefs.get("skipped_skills", set())}
        job_sk_lower = {s.lower() for s in all_jd_skills}
        pos_hits = len(job_sk_lower & applied_sk)
        neg_only_hits = len((job_sk_lower & skipped_sk) - applied_sk)
        history_boost = min(5, pos_hits * 2) - min(3, neg_only_hits)

    raw_total = role_pts + skill_pts + exp_pts + region_pts + history_boost

    # Cap non-IT roles strictly for IT candidates
    if job.category == "NON_IT" and profile_is_it(profile):
        final_score = min(raw_total, w.non_it_cap)
    else:
        final_score = raw_total

    final_score = max(0, min(100, int(final_score)))

    breakdown = {
        "role": max(0, min(w.role_max, role_pts)),
        "skills": max(0, min(w.skills_max, skill_pts)),
        "exp": max(0, min(w.exp_max, exp_pts)),
        "region": max(0, min(w.region_max, region_pts)),
        "history": history_boost,
    }

    job.must_have_skills = must_skills[:10]
    job.nice_to_have_skills = nice_skills[:8]
    job.matched_skills = matched[:10]
    # Order missing skills with must-haves first!
    job.missing_skills = (missing_must + missing_nice)[:8]
    job.score_breakdown = breakdown
    job.match_score = final_score
    return final_score, breakdown


def format_score_breakdown(job: JobOpportunity, config: AppConfig | None = None) -> str:
    """Format an explainable single-line score breakdown for JobCard / FullJDModal."""
    cfg = config or load_config()
    w = cfg.weights
    bd = job.score_breakdown or {}
    if not bd:
        return f"Match {job.match_score}%"

    parts = [
        f"Role {bd.get('role', 0)}/{w.role_max}",
        f"Skills {bd.get('skills', 0)}/{w.skills_max}",
        f"Exp {bd.get('exp', 0)}/{w.exp_max}",
        f"Region {bd.get('region', 0)}/{w.region_max}",
    ]
    hist = bd.get("history", 0)
    if hist > 0:
        parts.append(f"History +{hist}")
    elif hist < 0:
        parts.append(f"History {hist}")
    if job.missing_skills:
        parts.append("Missing: " + ", ".join(job.missing_skills[:3]))
    return " · ".join(parts)
