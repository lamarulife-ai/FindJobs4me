"""Skill normalization with synonyms, HTML JD cleaning, must-have vs nice-to-have extraction, and ATS classification."""

from __future__ import annotations

import html
import re

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# ============================================================================
# Technical & Domain Skill Vocabulary + Synonym Normalization Map
# ============================================================================

KNOWN_SKILLS: dict[str, str] = {
    # Languages
    "python": "Python",
    "python3": "Python",
    "py": "Python",
    "java": "Java",
    "core java": "Java",
    "javascript": "JavaScript",
    "js": "JavaScript",
    "es6": "JavaScript",
    "ecmascript": "JavaScript",
    "typescript": "TypeScript",
    "ts": "TypeScript",
    "c++": "C++",
    "cpp": "C++",
    "c#": "C#",
    "csharp": "C#",
    ".net": ".NET",
    "dotnet": ".NET",
    "asp.net": ".NET",
    "golang": "Go",
    "go lang": "Go",
    "rust": "Rust",
    "kotlin": "Kotlin",
    "swift": "Swift",
    "ruby": "Ruby",
    "ruby on rails": "Ruby",
    "php": "PHP",
    "laravel": "Laravel",
    "scala": "Scala",
    # Databases & Data Stores
    "sql": "SQL",
    "t-sql": "SQL",
    "mssql": "SQL",
    "ms sql": "SQL",
    "postgresql": "PostgreSQL",
    "postgres": "PostgreSQL",
    "psql": "PostgreSQL",
    "mysql": "MySQL",
    "mariadb": "MySQL",
    "mongodb": "MongoDB",
    "mongo": "MongoDB",
    "redis": "Redis",
    "sqlite": "SQLite",
    "oracle": "Oracle DB",
    "oracle db": "Oracle DB",
    "pl/sql": "Oracle DB",
    "elasticsearch": "Elasticsearch",
    "elastic search": "Elasticsearch",
    "snowflake": "Snowflake",
    "bigquery": "BigQuery",
    # Frontend & Web
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "next.js": "Next.js",
    "nextjs": "Next.js",
    "vue": "Vue.js",
    "vuejs": "Vue.js",
    "vue.js": "Vue.js",
    "angular": "Angular",
    "angularjs": "Angular",
    "svelte": "Svelte",
    "html": "HTML5",
    "html5": "HTML5",
    "css": "CSS3",
    "css3": "CSS3",
    "tailwind": "Tailwind CSS",
    "tailwindcss": "Tailwind CSS",
    # Backend & APIs
    "node.js": "Node.js",
    "nodejs": "Node.js",
    "node": "Node.js",
    "fastapi": "FastAPI",
    "django": "Django",
    "django rest framework": "Django",
    "drf": "Django",
    "flask": "Flask",
    "spring boot": "Spring Boot",
    "springboot": "Spring Boot",
    "spring": "Spring",
    "express": "Express.js",
    "expressjs": "Express.js",
    "express.js": "Express.js",
    "graphql": "GraphQL",
    "rest api": "REST APIs",
    "rest apis": "REST APIs",
    "restful": "REST APIs",
    "restful api": "REST APIs",
    "grpc": "gRPC",
    "microservices": "Microservices",
    "system design": "System Design",
    # Cloud & DevOps
    "aws": "AWS",
    "amazon web services": "AWS",
    "aws lambda": "AWS",
    "ec2": "AWS",
    "azure": "Azure",
    "microsoft azure": "Azure",
    "gcp": "GCP",
    "google cloud": "GCP",
    "google cloud platform": "GCP",
    "docker": "Docker",
    "kubernetes": "Kubernetes",
    "k8s": "Kubernetes",
    "terraform": "Terraform",
    "ansible": "Ansible",
    "jenkins": "Jenkins",
    "github actions": "GitHub Actions",
    "ci/cd": "CI/CD",
    "cicd": "CI/CD",
    "linux": "Linux",
    "unix": "Linux",
    "git": "Git",
    "github": "Git",
    # AI / ML / Data Engineering
    "pytorch": "PyTorch",
    "tensorflow": "TensorFlow",
    "scikit-learn": "Scikit-learn",
    "sklearn": "Scikit-learn",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "spark": "Apache Spark",
    "pyspark": "Apache Spark",
    "kafka": "Apache Kafka",
    "airflow": "Airflow",
    "dbt": "dbt",
    "llm": "LLMs",
    "llms": "LLMs",
    "genai": "LLMs",
    "generative ai": "LLMs",
    "rag": "RAG",
    "langchain": "LangChain",
    "machine learning": "Machine Learning",
    "deep learning": "Deep Learning",
    "nlp": "NLP",
    "computer vision": "Computer Vision",
    "mlops": "MLOps",
    # QA & Test Automation
    "playwright": "Playwright",
    "selenium": "Selenium",
    "selenium webdriver": "Selenium",
    "webdriver": "Selenium",
    "cypress": "Cypress",
    "pytest": "Pytest",
    "junit": "JUnit",
    "testng": "JUnit",
    "appium": "Appium",
    "postman": "Postman",
    "qa": "QA Automation",
    "qa automation": "QA Automation",
    "test automation": "Test Automation",
    "automation testing": "Test Automation",
    # Mobile & Product
    "android": "Android",
    "jetpack compose": "Jetpack Compose",
    "ios": "iOS",
    "flutter": "Flutter",
    "react native": "React Native",
    "figma": "Figma",
    "agile": "Agile",
    "scrum": "Scrum",
    "jira": "Jira",
    "power bi": "Power BI",
    "powerbi": "Power BI",
    "tableau": "Tableau",
    "excel": "Excel",
    # Non-IT & Business (India finance, marketing, sales, HR, operations, core engineering)
    "tally": "Tally",
    "tally prime": "Tally",
    "tally erp": "Tally",
    "gst": "GST",
    "taxation": "Taxation",
    "accounting": "Accounting",
    "bookkeeping": "Accounting",
    "financial modeling": "Financial Modeling",
    "mis reporting": "MIS Reporting",
    "sap": "SAP",
    "salesforce": "Salesforce",
    "crm": "CRM",
    "digital marketing": "Digital Marketing",
    "seo": "SEO",
    "sem": "SEM",
    "google ads": "Google Ads",
    "meta ads": "Meta Ads",
    "social media marketing": "Social Media Marketing",
    "content writing": "Content Writing",
    "copywriting": "Copywriting",
    "b2b sales": "B2B Sales",
    "lead generation": "Lead Generation",
    "recruitment": "Recruitment",
    "talent acquisition": "Recruitment",
    "hr operations": "HR Operations",
    "payroll": "Payroll",
    "supply chain": "Supply Chain",
    "logistics": "Logistics",
    "procurement": "Procurement",
    "customer support": "Customer Support",
    "zendesk": "Zendesk",
    "freshdesk": "Freshdesk",
    "autocad": "AutoCAD",
    "solidworks": "SolidWorks",
    "revit": "Revit",
    "staad pro": "STAAD.Pro",
    "photoshop": "Photoshop",
    "illustrator": "Illustrator",
    "canva": "Canva",
    "premiere pro": "Video Editing",
}

# Skills that belong primarily to Non-IT / Business / Core Engineering domains so
# IT vs Non-IT classification does not mislabel non-IT roles as software roles.
NON_IT_SKILLS: frozenset[str] = frozenset({
    "Tally",
    "GST",
    "Taxation",
    "Accounting",
    "Financial Modeling",
    "MIS Reporting",
    "CRM",
    "Digital Marketing",
    "SEO",
    "SEM",
    "Google Ads",
    "Meta Ads",
    "Social Media Marketing",
    "Content Writing",
    "Copywriting",
    "B2B Sales",
    "Lead Generation",
    "Recruitment",
    "HR Operations",
    "Payroll",
    "Supply Chain",
    "Logistics",
    "Procurement",
    "Customer Support",
    "Zendesk",
    "Freshdesk",
    "AutoCAD",
    "SolidWorks",
    "Revit",
    "STAAD.Pro",
    "Photoshop",
    "Illustrator",
    "Canva",
    "Video Editing",
})

# Pre-compile regexes sorted longest-first so "selenium webdriver" matches before "selenium"
_SORTED_SKILL_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?<![A-Za-z0-9])" + re.escape(tok) + r"(?![A-Za-z0-9])", re.I), canonical)
    for tok, canonical in sorted(KNOWN_SKILLS.items(), key=lambda kv: len(kv[0]), reverse=True)
]

_NICE_HEADER_RX = re.compile(
    r"(?:nice\s+to\s+have|good\s+to\s+have|preferred(?:\s+qualifications|\s+skills)?|"
    r"bonus(?:\s+points|\s+skills)?|optional|desirable|plus(?:\s+points)?|added\s+advantage)\b",
    re.I,
)
_MAJOR_HEADER_RX = re.compile(
    r"^(?:about|responsibilities|what\s+you['’]?ll\s+do|requirements|must\s+have|"
    r"required\s+qualifications|benefits|perks|compensation|how\s+to\s+apply)\b",
    re.I,
)


def normalize_skill(raw: str) -> str:
    """Normalize a single skill token using the synonym map (e.g., 'JS' -> 'JavaScript', 'Postgres' -> 'PostgreSQL')."""
    cleaned = raw.strip(" ,•|/-:;()").strip()
    if not cleaned:
        return ""
    lower = cleaned.lower()
    if lower in KNOWN_SKILLS:
        return KNOWN_SKILLS[lower]
    # Check embedded canonical match (e.g. "Selenium WebDriver 4" -> "Selenium")
    for rx, canonical in _SORTED_SKILL_PATTERNS:
        if rx.search(lower):
            # Only collapse if the input is short/focused on that skill
            if len(cleaned.split()) <= 3:
                return canonical
    return cleaned


def normalize_skill_list(skills: list[str]) -> list[str]:
    """Normalize and deduplicate a list of skills while preserving first-seen order."""
    out: list[str] = []
    seen: set[str] = set()
    for sk in skills:
        norm = normalize_skill(sk)
        if not norm or norm.lower() in seen:
            continue
        seen.add(norm.lower())
        out.append(norm)
    return out


def detect_skills_in_text(text: str, extra_tags: list[str] | None = None) -> list[str]:
    """Identify canonical technical/domain skills present in a job description or resume."""
    combined = f"{text}\n{' '.join(extra_tags or [])}"
    found: list[str] = []
    seen: set[str] = set()
    for rx, canonical in _SORTED_SKILL_PATTERNS:
        if canonical in seen:
            continue
        if rx.search(combined):
            found.append(canonical)
            seen.add(canonical)
    return found


def extract_jd_skill_tiers(
    title: str,
    jd_text: str,
    tags: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Split JD skills into (must_have_skills, nice_to_have_skills).

    Skills in the job title, tags, or main requirements belong to must_have.
    Skills appearing exclusively under 'Nice to have / Preferred / Bonus' sections
    belong to nice_to_have.

    When no explicit "nice to have" header exists, the last 25% of the JD text is
    treated as a soft-skills / bonus paragraph and its skills default to nice_to_have
    to avoid inflating must_have counts for jobs that inline their preferences.
    """
    must_lines: list[str] = [title or ""]
    if tags:
        must_lines.append(" ".join(tags))
    nice_lines: list[str] = []

    jd_body = (jd_text or "").strip()
    all_body_lines = [ln.strip() for ln in jd_body.split("\n") if ln.strip()]

    # Determine whether this JD uses explicit "nice to have" headers
    has_nice_header = any(_NICE_HEADER_RX.search(ln) for ln in all_body_lines)

    # When there's no explicit header, treat the last 25% of lines as nice_to_have
    tail_start: int | None = None
    if not has_nice_header and len(all_body_lines) >= 8:
        tail_start = int(len(all_body_lines) * 0.75)

    in_nice_section = False
    for idx, ln in enumerate(all_body_lines):
        if _NICE_HEADER_RX.search(ln):
            in_nice_section = True
            nice_lines.append(ln)
            continue
        if in_nice_section and len(ln) <= 60 and _MAJOR_HEADER_RX.match(ln.strip(" :-•#*")):
            in_nice_section = False
        if in_nice_section or (tail_start is not None and idx >= tail_start):
            nice_lines.append(ln)
        else:
            must_lines.append(ln)

    must_skills = detect_skills_in_text("\n".join(must_lines))
    must_lower = {s.lower() for s in must_skills}
    nice_only = [s for s in detect_skills_in_text("\n".join(nice_lines)) if s.lower() not in must_lower]
    return must_skills, nice_only


def clean_html_to_readable_text(raw_html: str) -> str:
    """Convert raw HTML job descriptions into clean, structured plain text for Full View."""
    if not raw_html:
        return ""
    text = raw_html
    text = re.sub(r"<\s*li[^>]*>", "\n• ", text, flags=re.I)
    text = re.sub(r"<\s*br\s*/?\s*>", "\n", text, flags=re.I)
    text = re.sub(r"</\s*(?:p|div|h[1-6]|ul|ol|section|article|tr)\s*>", "\n\n", text, flags=re.I)
    text = re.sub(r"<\s*h[1-6][^>]*>", "\n\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = text.replace("\xa0", " ").replace("\r", "\n")

    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    out: list[str] = []
    blanks = 0
    for ln in lines:
        if not ln:
            blanks += 1
            if blanks <= 1:
                out.append("")
        else:
            blanks = 0
            out.append(ln)
    return "\n".join(out).strip()


def classify_ats(url: str, source: str) -> str:
    """Detect the target Applicant Tracking System or Indian portal from an application URL."""
    lower = (url or "").lower()
    if "linkedin.com" in lower:
        return "LinkedIn India"
    if "naukri.com" in lower:
        return "Naukri"
    if "greenhouse.io" in lower:
        return "Greenhouse"
    if "lever.co" in lower:
        return "Lever"
    if "ashbyhq.com" in lower:
        return "Ashby"
    if "myworkdayjobs.com" in lower or "workday.com" in lower:
        return "Workday"
    if "smartrecruiters.com" in lower:
        return "SmartRecruiters"
    if "zohorecruit" in lower or "zoho.in" in lower:
        return "Zoho Recruit"
    if "darwinbox" in lower:
        return "Darwinbox"
    if "keka.com" in lower:
        return "Keka HR"
    return f"{source} Portal"


_BOILERPLATE_PREFIXES = (
    "cookie",
    "equal opportunity",
    "we are an equal opportunity",
    "privacy",
    "show more",
    "show less",
    "before you apply",
    "select your language",
    "skip to main",
    "sign in",
    "apply now",
    "about the job",
    "job description",
    "click here to",
    "join our talent",
)


def build_extractive_tldr(clean_jd: str, max_chars: int = 260) -> str:
    """Create a crisp 2-sentence overview from the cleaned JD text, skipping ATS boilerplate."""
    lines = [
        ln.lstrip("•-* ").strip()
        for ln in clean_jd.split("\n")
        if len(ln.strip()) >= 35
        and not ln.lstrip("•-* ").strip().lower().startswith(_BOILERPLATE_PREFIXES)
    ]
    if not lines:
        return clean_jd[:max_chars].strip()
    summary = " ".join(lines[:2])
    summary = re.sub(r"\s+", " ", summary).strip()
    if len(summary) <= max_chars:
        return summary
    clipped = summary[: max_chars - 1].rsplit(" ", 1)[0]
    return f"{clipped}…"
