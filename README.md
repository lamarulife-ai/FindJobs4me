<div align="center">

# 🔍 FindJobs4me

**A free, local-first, privacy-respecting job search & application tracker for India — no account, no subscription, no data upload.**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-blue?logo=python)](https://www.python.org/)
[![Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-blue?logo=windows)](https://www.microsoft.com/windows)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE)
[![Tests](https://img.shields.io/badge/Tests-80%20passing-brightgreen)](tests/)
[![Portals](https://img.shields.io/badge/Job%20Sources-16%20portals-orange)](#5-job-sources--portals)
[![Homepage](https://img.shields.io/badge/Homepage-GitHub%20Pages-34D399)](https://lamarulife-ai.github.io/FindJobs4me/)

</div>

---

FindJobs4me runs **entirely on your machine**. Upload your resume once → it auto-generates targeted search queries → pulls live listings from **16 job portals** in parallel → scores every job against your profile with an explainable 0–100 match score → helps you tailor your resume and track every application — all without touching a server or creating an account.

| Job queue & explainable scores | Check a Job (paste) — scam signs & resume fit |
|---|---|
| ![FindJobs4me main window](docs/screenshots/main.png) | ![Check a Job modal](docs/screenshots/check-a-job.png) |

---

## 📋 Table of Contents

1. [Why FindJobs4me?](#1-why-findjobs4me)
2. [Features at a Glance](#2-features-at-a-glance)
3. [Quick Start](#3-quick-start)
4. [Configuration](#4-configuration-configtoml)
5. [Job Sources & Portals](#5-job-sources--portals)
6. [Explainable Scoring Engine](#6-explainable-scoring-engine)
7. [Architecture Map](#7-architecture-map)
8. [Running Tests & Linting](#8-running-tests--linting)
9. [Contributing](#9-contributing)
10. [Roadmap](#10-roadmap)
11. [Changelog](#11-changelog)
12. [License](#12-license)

---

## 1. Why FindJobs4me?

| Pain Point | How FindJobs4me Solves It |
|------------|--------------------------|
| "I search 5 portals manually every day" | Searches **16 portals in parallel**, deduplicates across sources, returns up to 120 scored results |
| "Job boards show irrelevant results" | Parses your resume with AI, builds targeted queries, scores every job against your actual skills |
| "I don't know why a job scored high/low" | Breaks down every score: `Role 24/30 · Skills 31/40 · Missing: Kubernetes, Terraform` |
| "My resume data is on some server" | **Zero data upload.** Resume stays on your machine. No account. No telemetry. |
| "I lose track of what I applied to" | Full lifecycle tracker: `queued → applied → interviewing → offer → rejected`, with follow-up reminders |
| "Resume tailoring tools hallucinate skills" | Grounded tailor only reorders *existing* bullets — never invents experience you don't have |

---

## 2. Features at a Glance

### 🤖 AI Resume Parsing (Local, On-Device)
- Extracts name, email, phone, LinkedIn, GitHub, role, skills, experience, and education from `.pdf`, `.docx`, `.txt`, `.md` resumes
- Uses **Needle 2** (`Cactus-Compute/needle2`, 45M params, 14 MB binary) with overlapping `540-char` micro-chunks for Needle 2's 256-token window
- **Heuristic fallback** automatically activates if `libneedle.dll` is blocked by Windows Smart App Control — no crash, no data loss
- Extracts up to **32 canonical skills** with synonym normalization (`"JS"` → `"JavaScript"`, `"postgres"` → `"PostgreSQL"`)

### 🔎 Multi-Portal Search
- **16 adapters** running in parallel — official APIs, ATS direct boards, RSS feeds, and best-effort scrapers
- **Cross-portal deduplication** — same job from LinkedIn + Greenhouse = 1 card with all source links preserved
- **Worldwide Remote mode** — toggle to search globally instead of India-only
- Expandable **browser deep links** for portals that block programmatic access (Naukri, Indeed India, Foundit, Shine, etc.)

### 📊 Explainable 4-Pillar Match Score
- **Role & Domain Fit (30 pts)** — fuzzy title similarity with domain-mismatch guard
- **Must-Have vs Nice-to-Have Skills (40 pts)** — JD skill tiers, weighted coverage, miss penalty
- **Seniority & Experience (15 pts)** — JD experience range parsing vs. your years
- **Region Proximity (15 pts)** — India state neighbor graph + remote proximity
- **History Learning Boost (±5 pts)** — learns from your apply/skip history
- Strict `38%` cap on `NON_IT` roles for IT profiles

### ✍️ Grounded ATS Resume Tailor, Audit & Outreach
- **Offline ATS Resume Health Check** — scores your resume (0–100) across 7 deterministic checks (contact anchors, sections, quantified metrics, action verbs, skill balance, word count) with actionable tips
- **Grounded Resume Tailor** — reorders existing resume bullets to match the target JD (**zero hallucinations**), with an honest **Skill Gap Report**, **Before / After Diff**, and recruiter-ready **PDF** (`reportlab.platypus`) & **DOCX** export
- **Grounded Outreach & Cover Notes** — 1-click copyable *Cover Note*, *Application Email*, *LinkedIn DM*, and *Follow-Up Email* built strictly from your verified skills

### 🛡️ Check a Job (Paste Any Posting)
- Paste any job post into **Check a Job** for an instant offline **scam warning-sign check** — no AI or internet needed
- Flags requests for registration/security/training fees or deposits, free personal email addresses, WhatsApp/Telegram-only contact, OTP or bank/card details, "no interview / direct joining / guaranteed job" promises, and easy-money task offers
- Understands negations, so "we never charge a registration fee" is not flagged
- Shows **resume fit** (match score, skills you have, skills to check) when a resume or skills are loaded, with one-click Save to Queue or hand-off to the grounded resume tailor

### 📁 Full Application Lifecycle Tracker
- Stages: `queued` → `applied` → `interviewing` → `offer` → `rejected` → `withdrawn` → `skipped`
- **+ Add External Job / Referral** — manually log applications from Naukri, Indeed, walk-ins, or referrals alongside scraped listings
- **★ Saved Bookmarks** & **Work Mode / Fresher Filters** — shortlist jobs across refreshes and filter by Remote/Hybrid/On-site or entry-level (0–2 yrs)
- Follow-up reminder banners when deadlines approach + 1-click Follow-Up Email template
- **Saved Searches** — name, reuse, and delete filter presets
- **CSV Export** for external tracking
- **Delete All My Data** — one-click privacy wipe of all local SQLite data

### 🎨 Standalone Desktop Workstation
- **Single-File Windows `.exe`** (~66 MB, no Python install needed) or source launch via `Start FindJobs4me.bat`
- **Dark (Obsidian)** and **Light (Editorial White)** WCAG AA+ themes with native Windows taskbar/window icon and remembered window geometry
- **In-App Settings (`Ctrl+,`)** — configure free API keys (Adzuna, Jooble), ATS company slugs, scoring weights, cache TTL, and open data/log folders without hand-editing `config.toml`
- **Portal Health & Cache Modal** — inspect live adapter status, clear/compact the zlib-compressed HTTP cache (with 30-min 404 negative caching), and cancel long searches cleanly
- **Built-in Help & Shortcuts (`?`)** — quick keyboard shortcuts (`F5`, `Ctrl+F`, `Ctrl+O`, `Ctrl+,`, `Ctrl+Shift+V`), 1-click user guide launcher, and manual-only **Check Updates**
- **Automatic Safety Indicators** — surfaces offline scam warning signs right on job cards and full JD views
- **Needle 2 Trace Viewer** — inspect every AI extraction operation

---

## 3. Quick Start

### Option A — Download Standalone `.exe` (Easiest, No Python Needed)

1. Go to [**Releases**](https://github.com/lamarulife-ai/FindJobs4me/releases/latest) and download **`FindJobs4me.exe`** (and optionally [`HOW_TO_USE.txt`](HOW_TO_USE.txt)).
2. Double-click **`FindJobs4me.exe`**.
   - If Windows SmartScreen appears, click **More info → Run anyway**.
3. Everything (Python, libraries, icon, guides, and Needle 2 runtime) is bundled inside the single `.exe`. Data is stored locally in `%APPDATA%\FindJobs4me`.

### Option B — Run from Source

#### Prerequisites

| Requirement | Details |
|-------------|---------|
| **OS** | Windows 10 / 11 (64-bit) |
| **Python** | 3.12 or higher (verified on 3.14); must include `tkinter` |
| **VC++ Runtime** | [Microsoft Visual C++ Redistributable x64](https://aka.ms/vs/17/release/vc_redist.x64.exe) — required by `libneedle.dll` |

#### ⚡ One-Click Launch (no terminal needed)

Double-click **`Start FindJobs4me.bat`**.

On first run it automatically:
1. Creates a local `.venv`
2. Installs all dependencies
3. Starts the app

Subsequent launches are instant. See [`HOW_TO_USE.txt`](HOW_TO_USE.txt) or [`HOW_TO_USE.html`](HOW_TO_USE.html) for plain-language guides.

### Developer Install

```powershell
# Clone the repo
git clone https://github.com/lamarulife-ai/FindJobs4me.git
cd FindJobs4me

# Install dependencies
pip install -r requirements.txt

# Run
python main.py
```

### Build Standalone `.exe` (Optional)

```powershell
pip install pyinstaller
.\build_exe.ps1 -OneFile     # Lean single-file FindJobs4me.exe (~66 MB) + SHA256SUMS.txt + --check smoke test
.\build_exe.ps1 -Zip         # Fast-starting folder build + ZIP archive
```

Frozen `.exe` builds automatically bundle the app icon, user guides (`HOW_TO_USE.html`, `HOW_TO_USE.txt`), sample resume, and cached `libneedle.dll` (wired offline via `NEEDLE2_LIB_PATH`), exclude unused scientific/dev packages, store user data safely in `%APPDATA%\FindJobs4me` (or portable `data\` if a `portable.flag` file is placed next to the `.exe`), and log startup/runtime crashes cleanly.

---

## 4. Configuration (`config.toml`)

All settings live in [`config.toml`](config.toml) at the project root. The UI writes this file when you save settings — your customizations persist across launches.

```toml
[general]
home_state = "All India (Equal)"   # or any Indian state/UT for proximity boost
theme      = "dark"                # "dark" | "light"
page_size  = 20                    # results per page

[network]
cache_ttl_seconds = 14400          # 4-hour HTTP cache (jobs don't change per-minute)
http_retries      = 2

[scoring]
role_max               = 30        # max points for role/title match
skills_max             = 40        # max points for skill coverage
exp_max                = 15        # max points for experience fit
region_max             = 15        # max points for location proximity
remote_proximity_points = 12       # points for remote roles (sub-max of region_max)
non_it_cap             = 38        # hard cap for non-IT jobs shown to IT profiles

[portals]
# Zero-auth ATS boards — live-verified India & remote-open employers (customize freely)
greenhouse_boards         = ["okta", "mongodb", "zscaler", "databricks", "stripe", "rubrik", "gitlab", "hackerrank", "fivetran", "twilio", "elastic", "turing", "groww", "datadog"]
lever_companies           = ["paytm", "meesho", "cred", "coupa", "outreach"]
ashby_companies           = ["openai", "ramp", "plaid", "notion", "supabase", "perplexity", "elevenlabs", ...]
workable_companies        = ["apna"]
smartrecruiters_companies = ["BoschGroup", "Eurofins", "Swiggy", "Sutherland", "NielsenIQ", "Experian", ...]

# Optional free-tier API keys (register in 2 minutes)
adzuna_app_id  = ""    # https://developer.adzuna.com
adzuna_app_key = ""
jooble_api_key = ""    # https://jooble.org/api/about
```

> **Tip:** `storage.use_appdata = true` moves all data files to `%APPDATA%\FindJobs4me` for a cleaner install. Override the path with `FINDJOBS4ME_DATA_DIR` environment variable.

---

## 5. Job Sources & Portals

FindJobs4me searches **16 live sources** in parallel on every search.

### Zero-Auth Official APIs (always active, no key needed)

| Source | Type | Coverage |
|--------|------|----------|
| **Remotive** | JSON API | Worldwide remote tech roles |
| **Jobicy** | JSON API | Remote jobs with `geo=india` + `industry` filters |
| **Arbeitnow** | JSON API | Remote + visa-sponsored, keyword-filtered |
| **Himalayas** | JSON API | Remote jobs with `UTC+05:30` timezone filter for India-friendly roles + salary data |
| **Remote OK** | JSON API | Large remote board, keyword-filtered |
| **We Work Remotely** | RSS feed | Tech remote board |
| **Greenhouse** | ATS board API | 14 live-verified India-hiring boards (Okta, MongoDB, Zscaler, Databricks, Stripe, Rubrik, GitLab, HackerRank, Groww…) |
| **Ashby** | ATS board API | 15 live-verified remote/global boards (OpenAI, Ramp, Plaid, Notion, Supabase, Perplexity, Linear, Sentry…) |
| **Workable** | ATS v3 POST API | Live-verified India Workable boards (Apna + customizable slugs) |
| **SmartRecruiters** | ATS board API | 9 live-verified India employers via `country=in` (BoschGroup, Eurofins, Swiggy, Sutherland, NielsenIQ, Experian…) |
| **Lever** | ATS board API | 5 live-verified India boards in `config.toml` (Paytm, Meesho, CRED, Coupa, Outreach) |

### Best-Effort Scrapers (active, may be rate-limited)

| Source | Coverage |
|--------|----------|
| **LinkedIn India** | India jobs, serialized requests to avoid HTTP 429 |
| **Internshala** | India jobs + internships |
| **Freshersworld** | India fresher + experienced roles |

### Free-Key APIs (activate by adding your key to `config.toml`)

| Source | Key | Coverage |
|--------|-----|----------|
| **Adzuna India** | Free at [developer.adzuna.com](https://developer.adzuna.com) | Best free structured API for Indian city-level search, 1000 calls/day |
| **Jooble** | Free at [jooble.org/api/about](https://jooble.org/api/about) | Broad India onsite + remote aggregator |

### Browser Deep Links (1-click open)
Naukri · Indeed India · Foundit (Monster) · Shine · TimesJobs · Apna · Hirist · Instahyre · Wellfound · Google Jobs · NCS (Govt)

---

## 6. Explainable Scoring Engine

Every job gets a 0–100 score broken down into 4 pillars. You see the exact breakdown on every job card:

```
Match 78%  |  Role 22/30 · Skills 33/40 · Exp 15/15 · Region 11/15 · History +2
Missing: Kubernetes, Terraform  ·  Matched: Python, FastAPI, PostgreSQL, Docker
```

**How it works:**

1. **Role Fit** — `token_set_ratio` fuzzy match between your target role and job title, with a domain-mismatch penalty (a "Data Engineer" profile vs "Civil Engineer" job gets capped at 34% similarity even if both contain "Engineer"; the cap is skipped when both the profile role and job title are software roles, so *Software Developer* → *Backend Developer* is not under-scored)
2. **Skill Coverage** — JD is split into must-have (title/requirements) vs. nice-to-have (last 25% of headerless JDs, or explicit "Nice to have" sections). Must-haves score 2–3× higher than nice-to-haves. Missing must-haves apply a penalty.
3. **Experience Fit** — parses `"5–8 years"` / `"minimum 3 years"` / `"fresher"` from JD text and compares against your resume years.
4. **Region Proximity** — full score for home state, 73% for neighboring states, 12/15 for remote, 0 for foreign-only roles.

---

## 7. Architecture Map

```
FindJobs4me/
├── main.py                    # Windows HiDPI launcher
├── config.toml                # All runtime settings
├── CONTRIBUTING.md            # Setup, code style, tests & PR guide
├── docs/                      # GitHub Pages landing page + screenshots
├── requirements.txt
├── build_exe.ps1              # Lean PyInstaller build script (+ SHA256SUMS & --check)
├── HOW_TO_USE.txt             # Plain-language step-by-step guide
├── HOW_TO_USE.html            # Rich browser user guide
│
├── job_pilot/
│   ├── config.py              # TOML config loader/writer, frozen/portable path resolver
│   ├── models.py              # CandidateProfile, JobOpportunity, Pydantic schemas
│   ├── needle_engine.py       # Needle 2 resume parsing, query planning, JD briefs
│   ├── resume_parser.py       # PDF/DOCX/TXT extractor (+ OCR fallback) & micro-chunker
│   ├── resume_audit.py        # Offline ATS resume health audit & grounded outreach templates
│   ├── job_search.py          # IT + Non-IT skill normalization, HTML cleaner, JD skill tiers
│   ├── scoring.py             # 4-pillar explainable scorer
│   ├── regions.py             # 36 Indian states/UTs, city map, neighbor graph
│   ├── relevance.py           # IT vs NON-IT classifier, relative-date parser
│   ├── scam_check.py          # Offline rule-based fake-job warning signs
│   ├── http_cache.py          # httpx pool + zlib SQLite TTL/404 cache + rate limiter
│   ├── portals/               # Modular 16-portal package + orchestrator + deduplication
│   │   ├── __init__.py        # Backward-compatible re-export facade
│   │   ├── base.py            # PortalAdapter ABC, helpers, bounded board concurrency
│   │   ├── dedup.py           # Cross-portal deduplication + Indian city alias normalization
│   │   ├── remote_apis.py     # Remotive, Jobicy, Arbeitnow, Himalayas, Remote OK, WWR, Adzuna, Jooble
│   │   ├── ats_boards.py      # Greenhouse, Lever, Ashby, Workable v3 POST, SmartRecruiters
│   │   ├── india_scrapers.py  # LinkedIn India, Internshala, Freshersworld
│   │   └── service.py         # WebJobSearchService orchestrator & parallel JD hydration
│   ├── resume_tailor.py       # Grounded tailor, gap report, diff, platypus PDF/DOCX export
│   ├── database.py            # SQLite tracker, bookmarks, manual jobs, saved searches, CSV
│   ├── applicator.py          # Safe portal launcher, OS opener + clipboard Apply Kit
│   ├── logging_setup.py       # Rotating file + console logger
│   └── ui/
│       ├── app_window.py      # Main application window, shortcuts, lifecycle
│       ├── sidebar.py         # Resume upload, Check a Job, Resume Audit, Add External Job
│       ├── stage.py           # 2-row filters (Mode, Fresher, Saved), feed, cancel & health
│       ├── job_card.py        # JobCard with score pills, safety badge & inline tracker
│       ├── jd_modal.py        # FullJDModal reader & PortalLinksModal deep links
│       ├── profile_modal.py   # Human-in-the-loop ReviewProfileModal
│       ├── tailor_modal.py    # Guarded TailorResumeModal with diff & PDF/DOCX export
│       ├── components.py      # Backward-compatible re-export facade for UI components
│       ├── career_tools.py    # ResumeAuditModal, AddApplicationModal, OutreachTemplatesModal
│       ├── paste_job.py       # Check a Job modal: scam signs, resume fit & save to queue
│       ├── settings_modal.py  # In-app Settings, Portal Health & Help/About (+ update check)
│       └── theme.py           # Dark/Light WCAG AA+ colour tokens & window icon helper
│
└── tests/                     # 80 pytest tests (offline MockTransport)
    ├── conftest.py
    ├── test_adapters_and_cache.py
    ├── test_ats_adapters.py
    ├── test_audit_fixes.py
    ├── test_career_suite.py
    ├── test_end_to_end.py
    ├── test_extraction_and_tailoring.py
    ├── test_paste_job.py
    ├── test_patch_v1_safety.py
    ├── test_scoring_and_properties.py
    ├── test_standalone_and_enhancements.py
    └── test_tracker_and_ui.py
```

---

## 8. Running Tests & Linting

```powershell
# Lint & static type check (offline)
ruff check main.py job_pilot tests
mypy main.py job_pilot

# Test suite — all 80 tests run offline, no real HTTP calls
pytest tests -v

# Or quick pass/fail
pytest tests -q
```

All tests run **fully offline** using `httpx.MockTransport` — no internet connection needed, no API keys needed.

---

## 9. Contributing

Contributions are welcome! Here are the highest-impact areas:

### 🔥 High Priority
- **More ATS company slugs** — Add Indian company slugs to `greenhouse_boards`, `ashby_companies`, `workable_companies`, or `smartrecruiters_companies` in `config.toml`. No code change needed.
- **Resume parser improvements** — Better section detection for non-standard resume layouts in [`resume_parser.py`](job_pilot/resume_parser.py)
- **Skill synonym map** — Add missing skills/aliases to `KNOWN_SKILLS` in [`job_search.py`](job_pilot/job_search.py)

### 💡 Medium Priority
- **New portal adapters** — Implement a new `PortalAdapter` subclass in [`job_pilot/portals/`](job_pilot/portals/). The interface is 1 method: `search(queries, locations, cities, scope, days, client, say, bypass_cache, worldwide_remote) → list[JobOpportunity]`
- **Linux/macOS support** — The UI uses `CustomTkinter` which is cross-platform; the main gap is the `libneedle.dll` dependency
- **Tests for new adapters** — Use `httpx.MockTransport` pattern from existing tests

### How to Contribute

New to the project? Read [`CONTRIBUTING.md`](CONTRIBUTING.md) for full setup, code style, testing, and pull request instructions.

```powershell
# 1. Fork and clone
git clone https://github.com/lamarulife-ai/FindJobs4me.git
cd FindJobs4me

# 2. Create a branch
git checkout -b feature/add-naukrigulf-adapter

# 3. Make changes and test
pytest tests -q

# 4. Submit a Pull Request
```

Please keep PRs focused — one adapter, one fix, or one improvement per PR. All new adapters must include at least one `MockTransport` test.

---

## 10. Roadmap

| Priority | Feature | Status |
|----------|---------|--------|
| 🔥 | Naukri integration (requires unofficial scrape or partner API) | Investigating |
| 🔥 | Adzuna India — unlock with free key for city-level India coverage | Config ready, needs key |
| 🔥 | Jooble — unlock with free key for onsite India aggregation | Config ready, needs key |
| 🟡 | Web UI / Electron wrapper for cross-platform support | Planned |
| 🟡 | Auto-refresh background search (notify on new matches) | Planned |
| 🟡 | JSearch / RapidAPI integration (Google for Jobs aggregation) | Planned |
| 🟢 | macOS / Linux support (remove `libneedle.dll` dependency) | Backlog |
| 🟢 | Resume version manager (keep multiple tailored variants) | Backlog |
| 🟢 | Bulk apply with pre-filled form detection | Backlog |

---

## 11. Changelog

### v1.3.1 — Modular Architecture, Live-Verified Indian ATS Boards & Static Type Checking

- **Live-Verified Indian ATS Boards (~2,000+ Live Openings, Zero Dead 404s)** — replaced stale 404 slugs across Greenhouse (14 live India-hiring boards: Okta, MongoDB, Zscaler, Databricks, Stripe, Rubrik, GitLab, HackerRank, Groww…), Ashby (15 live boards), SmartRecruiters (9 case-sensitive India employers: BoschGroup, Eurofins, Swiggy, Sutherland, NielsenIQ, Experian…), Workable (Apna), and `config.toml` Lever boards (Paytm, Meesho, CRED, Coupa, Outreach).
- **Fixed Workable v3 & SmartRecruiters India Filtering** — migrated `WorkableAdapter` from deprecated `GET` (which caused 404/429 throttling) to `POST /api/v3/accounts/{slug}/jobs` with nested `location` dict support; added `country=in&limit=100` to `SmartRecruitersAdapter` for India searches; added bounded concurrent fetching to `LeverAdapter`.
- **Modularized Monolith Files** — split `job_pilot/portals.py` (2,188 lines) into the focused `job_pilot/portals/` package (`base`, `dedup`, `remote_apis`, `ats_boards`, `india_scrapers`, `service`) and split `job_pilot/ui/components.py` (1,160 lines) into `job_card.py`, `jd_modal.py`, `profile_modal.py`, and `tailor_modal.py` with 100% backward-compatible facades.
- **Static Type Checking (`mypy`) in CI** — resolved all type issues across all 37 source files (`mypy main.py job_pilot` passes cleanly with 0 errors) and added `mypy` as a CI check alongside `ruff` and `pytest`.

### v1.3.0 — Career Super-Suite, Non-IT Support & Lean Standalone EXE

- **Offline ATS Resume Health Check** — scores your uploaded resume (0–100) across 7 deterministic recruiter/ATS checks (contact anchors, sections, quantified metrics, action verbs, keyword balance, readability) with actionable tips.
- **Grounded Outreach & Cover Notes** — 1-click copyable Cover Note, Application Email, LinkedIn DM, and Overdue Follow-Up Email built strictly from verified profile skills (zero hallucinations).
- **Manual "+ Add External Job / Referral"** — log applications from Naukri, Indeed, walk-ins, or referrals directly into your tracker alongside scraped jobs.
- **Smart Filters & Bookmarks** — filter by Work Mode (`Remote / Hybrid / On-site`), `Fresher` (0–2 yrs), and `★ Saved` bookmarks (bookmarks survive queue refreshes).
- **Recruiter-Grade PDF Export** — upgraded tailored resume PDFs from raw canvas text to `reportlab.platypus` with section rules, clear hierarchy, and hanging-indent bullets.
- **Non-IT Skill Vocabulary & Faster Searches** — added Indian business/non-IT skills (Tally, GST, Accounting, MIS, SEO, Digital Marketing, HR, Supply Chain, AutoCAD, SolidWorks) without misclassifying non-IT roles as IT; added 30-min negative caching for dead `404` ATS boards.
- **Lean Standalone `.exe` Build** — excluded unused scientific/dev packages from PyInstaller (`build_exe.ps1`), generated `SHA256SUMS.txt`, added manual-only "Check Updates" in Help/About, and published single-file `.exe` + `HOW_TO_USE.txt` in `.github/workflows/release.yml`.

### v1.2.0 — Standalone Workstation Upgrade & Reliability Hardening

- **Standalone EXE & Runtime Polish** — frozen PyInstaller path resolution (safe `%APPDATA%\FindJobs4me` default + `portable.flag` mode), bundled `assets/findjobs4me.ico` Windows icon & AppUserModelID, auto-wired offline `NEEDLE2_LIB_PATH`, global crash handler logging to `job_pilot.log`, remembered window geometry, graceful shutdown, and `--check` / `--version` CLI flags in `main.py` and `build_exe.ps1`.
- **In-App Settings, Portal Health & Help/About** — configure Adzuna/Jooble keys, ATS boards, scoring weights, and cache TTL live without restarting; inspect portal status & cache size; open `HOW_TO_USE.html`, data/logs folders, and tailored resumes in one click.
- **UI Layout & Usability Fixes** — replaced the cramped single-row filter bar with a non-clipping 2-row filter/search bar (with Sort, contextual Applied History Stage filter, Clear, result counter, and Delete Saved Search); moved JobCard titles onto a full-width wrapped row so long titles never clip behind pills; added Cancel Search; restyled Check a Job with theme tokens, safety verdict badge, clipboard paste, and Save to Queue; surfaced offline scam warning signs directly on JobCards and FullJDModal.
- **Storage, Cache & Adapter Reliability** — transparent zlib compression + incremental vacuum + 400-entry cap on `SQLiteHttpCache` (shrinking multi-MB caches by ~10× while reading legacy rows); SQLite WAL + `busy_timeout` + WAL checkpoint before privacy wipe; fixed Remotive/Himalayas/Adzuna health flags overwritten on failure; redacted Adzuna credentials from cache keys and logs; stopped LinkedIn 429 generic-HTML re-hammering; preserved cached jobs when offline or cancelled; filtered ATS language-selector boilerplate from JD briefs; allowed clearing application notes and follow-up dates.

### December 2026 — Audit fixes & safety hardening

A full code audit produced security, reliability and search-quality fixes across the app, covered by new offline regression tests in `tests/test_audit_fixes.py` and `tests/test_patch_v1_safety.py`:

- **Application link safety** — `applicator.py` blocks non-`http(s)` apply links (`javascript:`, `file:`, etc.) before opening a portal; all UI launchers go through `safe_open_url`.
- **Local data privacy** — `database.py` always closes SQLite connections; *Delete All My Data* vacuums the database and wipes the HTTP cache database; CSV exports escape spreadsheet formula prefixes (`=`, `+`, `-`, `@`).
- **Queued-job cleanup** — removing non-India queued jobs deletes only `queued` rows by ID, so applied/tracked jobs are never lost.
- **Config persistence** — `config.py` escapes TOML strings (quotes, backslashes, newlines) and falls back to defaults with a warning if `config.toml` is malformed.
- **HTTP client** — cache connections close deterministically, throttling reserves its slot before sleeping, `Retry-After` is honoured (capped), and API keys are redacted from cache keys/traces.
- **India scope & remote** — `regions.py` handles mixed locations, expanded IT-city corridors and foreign markers, and treats `Worldwide`/`APAC`/`IST` remote roles as eligible in India scope; search and UI filters use the same rule.
- **Matching quality** — modern IT titles (`platform engineer`, `mlops`, `security engineer`, `playwright`, `kotlin`, …) are recognised; JD experience parsing accepts `yrs` and `experience: N years`; software-to-software role pairs (e.g. *Software Developer* → *Backend Developer*) skip the 34% cross-domain title cap; future-dated listings no longer pass "recent jobs" filters.
- **Needle fallback hardening** — when `libneedle.dll` is unavailable the app falls back cleanly, records the import error, keeps trace writes thread-safe, and the heuristic parser ignores headings/action verbs when guessing name and role.
- **Resume parsing & tailoring** — tighter phone/portfolio regexes (email domains are no longer mistaken for portfolio links), `.doc` rejected with a clear message, chunking splits on word boundaries, seniority is not duplicated in generated headlines/summaries, bullet scoring is word-boundary aware, and PDF export transliterates unsupported glyphs.
- **Portal adapters** — fixed payload/field handling for SmartRecruiters, Ashby, Workable, Remote OK, We Work Remotely, Himalayas, Adzuna, Jooble, LinkedIn and Internshala; ATS keyword filtering uses normalised role tokens; city aliases (`Bangalore`/`Bengaluru`) deduplicate correctly; UI/UX search terms match both spellings.
- **Scam check** — negations are scoped to the same sentence/clause so an unrelated "do not" no longer hides a later fee warning, with clearer "warning signs, not a verdict" wording.

---

## 12. Privacy Policy & Code Signing

- **Privacy:** FindJobs4me is 100% local-first with zero accounts and zero telemetry — resumes never leave your PC. See [`PRIVACY.md`](PRIVACY.md) for full details.
- **Code Signing Policy:** Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org). Official Windows releases are built transparently on GitHub-hosted runners via [`.github/workflows/release.yml`](.github/workflows/release.yml) and verified with `SHA256SUMS.txt`.

## 13. License

MIT License — see [LICENSE](LICENSE). Free to use, modify, and distribute, including commercially, with attribution.

---

<div align="center">

**Built for Indian job seekers. Runs locally. Costs nothing.**

If this tool helped you land an interview, ⭐ star the repo — it helps others find it.

[Report a Bug](../../issues) · [Request a Feature](../../issues) · [Add a Portal](../../pulls)

</div>
