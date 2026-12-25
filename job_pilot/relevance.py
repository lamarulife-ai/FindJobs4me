"""Job relevance: IT vs Non-IT classification and posted-date helpers."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

# ---------------------------------------------------------------------------
# IT / Non-IT classification (title is the strongest signal)
# ---------------------------------------------------------------------------

_IT_TITLE_TERMS = [
    r"software", r"programmer", r"sde", r"sdet", r"devops", r"sre", r"site reliability", r"full[- ]?stack",
    r"front[- ]?end", r"back[- ]?end", r"web developer", r"app developer", r"mobile app", r"android", r"\bios\b",
    r"flutter", r"react", r"angular", r"vue", r"node\.?js", r"java", r"javascript", r"typescript", r"python",
    r"golang", r"\bphp\b", r"\.net", r"c\+\+", r"c#", r"django", r"flask", r"fastapi", r"spring", r"laravel",
    r"wordpress", r"data scien", r"data engineer", r"data analyst", r"machine learning", r"\bml\b", r"\bai\b",
    r"artificial intelligence", r"\bnlp\b", r"\bllm\b", r"genai", r"generative ai", r"big data", r"\betl\b",
    r"cloud", r"\baws\b", r"azure", r"\bgcp\b", r"cyber", r"security analyst", r"infosec", r"\bsoc analyst",
    r"penetration", r"database", r"\bdba\b", r"\bsql\b", r"sysadmin", r"system administrator", r"network engineer",
    r"it support", r"it executive", r"it engineer", r"it manager", r"technical support", r"help ?desk",
    r"ui[/ ]?ux", r"ux designer", r"ui designer", r"product designer", r"scrum master", r"salesforce", r"\bsap\b",
    r"\berp\b", r"servicenow", r"power ?bi", r"tableau", r"blockchain", r"embedded", r"firmware", r"tech(nical)? lead",
    r"solutions? architect", r"software architect", r"information technology", r"computer", r"\bqa\b",
    r"quality assurance", r"software test", r"automation test", r"manual test", r"test engineer", r"\btester\b",
    r"developer", r"\bapi\b", r"microservices", r"\bit\b",
    r"test automation", r"platform engineer", r"mlops", r"analytics engineer", r"security engineer",
    r"release engineer", r"bi developer", r"bi analyst", r"playwright", r"selenium", r"appium",
    r"kotlin", r"swift", r"\bruby\b", r"\brust\b", r"\bscala\b", r"kubernetes", r"terraform",
    r"next\.js", r"api testing",
    r"\bweb(?:site)? (?:develop\w*|design\w*|engineer\w*|architect\w*|programm\w*|technolog\w*|applicat\w*|analyst|consultant)\b",
]
_NON_IT_TITLE_TERMS = [
    r"civil", r"mechanical", r"electrical", r"structural", r"construction", r"site engineer", r"site supervisor",
    r"quantity surveyor", r"surveyor", r"plumb", r"electrician", r"welder", r"fitter", r"mason", r"foreman",
    r"supervisor", r"driver", r"rider", r"delivery", r"warehouse", r"logistics", r"store ?keeper", r"security guard",
    r"housekeeping", r"\bcook\b", r"\bchef\b", r"waiter", r"nurse", r"doctor", r"pharmac", r"teacher", r"tutor",
    r"lecturer", r"professor", r"accountant", r"accounts", r"auditor", r"\btax\b", r"banking", r"\bbank\b", r"loan",
    r"insurance", r"\bsales\b", r"telecaller", r"tele caller", r"\bbpo\b", r"call cent", r"customer (support|care|service)",
    r"\bhr\b", r"human resource", r"recruit", r"talent acquisition", r"marketing", r"\bseo\b", r"content writer",
    r"copywriter", r"receptionist", r"front office", r"\badmin\b", r"administrat", r"back office", r"data entry",
    r"field (executive|officer|sales)", r"business development", r"relationship manager", r"retail", r"agricultur",
    r"hospital", r"chemical", r"quality (control|inspector)", r"production", r"maintenance", r"\bplant\b", r"boiler",
    r"hvac", r"mining", r"textile", r"garment", r"merchandis", r"\bhotel\b", r"graphic design", r"video edit",
    r"office assistant", r"peon", r"warehouse", r"procurement", r"purchase", r"\bnon[- ]it\b", r"real estate",
    r"estate agent", r"collection", r"recovery",
]
_IT_RX = [re.compile(p, re.I) for p in _IT_TITLE_TERMS]
_NON_IT_RX = [re.compile(p, re.I) for p in _NON_IT_TITLE_TERMS]

# Skills too generic to prove a job is IT
_WEAK_SKILLS = {"Excel", "Agile", "Scrum", "Jira", "Git", "Figma", "QA Automation", "Postman", "Linux"}


def _hit(rx_list: list[re.Pattern[str]], text: str) -> bool:
    return any(rx.search(text) for rx in rx_list)


def classify_job_category(title: str, description: str = "", tags: list[str] | None = None) -> str:
    """Return 'IT' (software / IT roles) or 'NON_IT'."""
    from job_pilot.job_search import NON_IT_SKILLS, detect_skills_in_text  # local import to avoid a cycle

    t = (title or "").lower().replace("business develop", "bizdev")
    it_title = _hit(_IT_RX, t)
    non_it_title = _hit(_NON_IT_RX, t) or "bizdev" in t

    non_strong = _WEAK_SKILLS | NON_IT_SKILLS
    strong_skills = [
        s for s in detect_skills_in_text(f"{title}\n{(description or '')[:3500]}", tags or []) if s not in non_strong
    ]
    if it_title and not non_it_title:
        return "IT"
    if non_it_title and not it_title:
        return "NON_IT"
    if it_title and non_it_title:
        return "IT" if len(strong_skills) >= 2 else "NON_IT"
    # generic title ("Engineer", "Analyst", "Manager", "Intern"...) -> description decides
    return "IT" if len(strong_skills) >= 3 else "NON_IT"


# ---------------------------------------------------------------------------
# Posted-date helpers
# ---------------------------------------------------------------------------

DATE_FILTERS: dict[str, int | None] = {
    "Any time": None,
    "Last 7 days": 7,
    "This month (30 days)": 30,
    "Last 3 months": 90,
}

_AGO_RX = re.compile(r"(\d+)\s*(minute|hour|day|week|month)s?\s*ago", re.I)


def parse_relative_date(text: str, today: date | None = None) -> str:
    """'3 days ago' / 'Just now' / 'Yesterday' -> 'YYYY-MM-DD' (or '')."""
    today = today or date.today()
    lower = (text or "").lower()
    if "just now" in lower or "today" in lower or "few hours" in lower:
        return today.isoformat()
    if "yesterday" in lower:
        return (today - timedelta(days=1)).isoformat()
    m = _AGO_RX.search(lower)
    if not m:
        return ""
    n, unit = int(m.group(1)), m.group(2)
    days = {"minute": 0, "hour": 0, "day": n, "week": n * 7, "month": n * 30}[unit]
    return (today - timedelta(days=days)).isoformat()


def is_within_days(published_at: str, max_days: int | None, today: date | None = None) -> bool:
    """True if there's no limit, the date is unknown, or the job is recent enough."""
    if not max_days:
        return True
    if not published_at:
        return True
    try:
        posted = datetime.strptime(published_at[:10], "%Y-%m-%d").date()
    except ValueError:
        return True
    age = (today or date.today()) - posted
    # Future-dated listings are not "recent" jobs. Treat them as out of range
    # instead of allowing negative ages to pass every date filter.
    if age < timedelta(0):
        return False
    return age <= timedelta(days=max_days)
