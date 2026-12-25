# Privacy Policy — FindJobs4me

**Effective date:** December 25, 2026

FindJobs4me is a **100% local-first, open-source Windows desktop application** built to help job seekers search and track jobs safely.

## 1. Zero Data Collection & Zero Telemetry

- **No accounts or sign-ups:** FindJobs4me does not ask you to register, log in, or share personal information with us.
- **No analytics or telemetry:** FindJobs4me sets `NEEDLE_TELEMETRY=0` by default and sends **no** usage analytics, crash telemetry, or tracking pings to any server operated by the FindJobs4me maintainers.
- **Resumes stay on your device:** Resume parsing, ATS health auditing, job match scoring, scam warning checks, cover-note drafting, and tailored resume PDF/DOCX generation all execute **locally on your computer**. Your resume file is never uploaded to any third-party server by FindJobs4me.

## 2. Where Your Data Is Stored

All user data is stored exclusively on your local PC:
- **Standalone `.exe`:** `%APPDATA%\FindJobs4me\` (or `data\` next to the executable if you opt into portable mode with `portable.flag`).
- **Source checkout:** `<repo>\data\`.

Stored local files include:
- `job_pilot.db` — your profile, job queue, saved searches, bookmarks, and application tracker.
- `http_cache.db` — temporary cached public job-board responses (4-hour TTL).
- `tailored_resumes/` — tailored PDF/DOCX resumes you export.
- `logs/job_pilot.log` — local diagnostic logs (API keys are redacted).

You can permanently erase all local data at any time using the **Delete All My Data** button in the app sidebar.

## 3. Outbound Network Requests

FindJobs4me only makes outbound HTTPS requests when you explicitly click **Search Live Jobs**, **View Full JD**, **Apply (Open Portal)**, or **Check Updates**:
- **Public job boards & ATS APIs** (e.g., Greenhouse, Ashby, Lever, Workable, SmartRecruiters, Remotive, Jobicy, Arbeitnow, Himalayas, Remote OK, We Work Remotely, LinkedIn guest listings, Internshala, Freshersworld) — only your search keywords and location scope are sent, never your resume or contact details.
- **Optional user-configured APIs** (Adzuna, Jooble) — only called if you manually add your own free API keys in Settings / `config.toml`.
- **Manual update check** — only calls the public GitHub Releases API (`api.github.com/repos/lamarulife-ai/FindJobs4me/releases/latest`) when you click **Check Updates** in Help / About.

## 4. Code Signing & Build Integrity

Official Windows binaries are built transparently from this public repository on GitHub-hosted runners via [`.github/workflows/release.yml`](.github/workflows/release.yml), published with SHA-256 checksums (`SHA256SUMS.txt`), and code-signed through the **SignPath Foundation** open-source program.

## 5. Contact

If you have privacy or security questions, open an issue at:
https://github.com/lamarulife-ai/FindJobs4me/issues
