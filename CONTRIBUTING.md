# Contributing to FindJobs4me

Thanks for your interest in improving FindJobs4me! 🎉
FindJobs4me is a free, local-first job search and application tracker for India. It runs **entirely on the user's machine** — no accounts, no servers, no telemetry — and we want to keep it that way.

This guide explains how to set up the project, follow our code style, run the tests, and submit a pull request.

---

## Ways to Contribute

You don't have to write code to help:

- **Add ATS company slugs** — Add Indian companies to `greenhouse_boards`, `ashby_companies`, `workable_companies`, or `smartrecruiters_companies` in [`config.toml`](config.toml). No code change required.
- **Report bugs** — Open an issue with steps to reproduce, the expected vs. actual behaviour, and your Python/Windows version.
- **Suggest features** — Start a discussion or open a feature request describing the problem you want solved.
- **Improve docs** — Fix typos or unclear steps in [`README.md`](README.md) or [`HOW_TO_USE.html`](HOW_TO_USE.html).
- **Share sample resumes** — Anonymised resumes with unusual layouts help improve parsing.

Looking for something to work on? Check the [Roadmap](README.md#10-roadmap) and the **High Priority** areas in the [Contributing section of the README](README.md#9-contributing).

---

## Development Setup

### Prerequisites

| Requirement | Details |
|-------------|---------|
| **OS** | Windows 10 / 11 (64-bit) — the UI uses CustomTkinter and the app bundles `libneedle.dll` |
| **Python** | 3.12 or newer (verified on 3.12–3.14); must include `tkinter` |
| **VC++ Runtime** | [Microsoft Visual C++ Redistributable x64](https://aka.ms/vs/17/release/vc_redist.x64.exe) (only needed for native Needle 2 parsing; the heuristic fallback works without it) |
| **Git** | Any recent version |

### Step-by-step

```powershell
# 1. Fork the repository on GitHub, then clone your fork
git clone https://github.com/<your-username>/FindJobs4me.git
cd FindJobs4me

# 2. Create a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install runtime + development dependencies
pip install -r requirements.txt
pip install pytest pytest-cov hypothesis ruff

# 4. Run the app
python main.py
```

> **Note:** The repo also has a `pyproject.toml` with a `dev` optional-dependency group, so `pip install -e ".[dev]"` works too. The CI workflow installs from `requirements.txt` plus the dev tools listed above.

No API keys are required to run or test the app. Optional free keys for Adzuna and Jooble can be added to `config.toml`, but never commit real keys.

---

## Code Style

- **Linter:** [Ruff](https://docs.astral.sh/ruff/), configured in [`pyproject.toml`](pyproject.toml) (target Python 3.12, line length 120, rules `E`, `F`, `W`, `I`; `E501` is ignored).
- **Formatting:** Keep code readable and consistent with the surrounding file; follow existing patterns in `job_pilot/`.
- Run the linter before opening a PR:

```powershell
ruff check main.py job_pilot tests
```

To fix import ordering and safe lint issues automatically:

```powershell
ruff check --fix main.py job_pilot tests
```

### Conventions to keep in mind

- **Local-first and offline:** Do not add telemetry, analytics, or calls that upload user data. New features must work without an account.
- **Type hints:** Use modern Python 3.12+ type syntax (`list[str]`, `str | None`) on new or changed functions.
- **Small modules:** Keep each module focused (`portals.py` for adapters, `scoring.py` for scoring, `regions.py` for location logic, etc.).
- **No new heavy dependencies** unless clearly necessary; discuss in an issue first.
- **Never commit secrets** — no API keys, tokens, or personal resume data. Sample data must be fictional.

---

## Running Tests

The test suite is **fully offline** — HTTP calls are mocked with `httpx.MockTransport`, and tests need no internet connection or API keys.

```powershell
# Quick pass/fail
pytest tests -q

# Detailed output
pytest tests -v

# With coverage (same as CI)
$env:NEEDLE_TELEMETRY = "0"
pytest tests -v --cov=job_pilot --cov-report=term-missing

# Run a single file or test
pytest tests/test_audit_fixes.py -q
pytest tests/test_scoring_and_properties.py::test_name -q
```

If you are adding code, please include tests for it:

- **New portal adapter** — Add at least one `httpx.MockTransport` test in `tests/test_adapters_and_cache.py` or `tests/test_ats_adapters.py`.
- **Bug fix** — Add a regression test that fails without your fix.
- **Scoring / region / parser change** — Add assertions in the relevant existing test file or a focused new test file.

### CI

Every push to `main` and every pull request runs GitHub Actions on `windows-latest`:
1. `ruff check main.py job_pilot tests`
2. `pytest tests -v --cov=job_pilot --cov-report=term-missing` with `NEEDLE_TELEMETRY=0`

Your PR should be green before review.

---

## Adding a New Portal Adapter

1. Open [`job_pilot/portals.py`](job_pilot/portals.py) and study an existing adapter (e.g. `GreenhouseAdapter` or `AshbyAdapter`).
2. Subclass `PortalAdapter` and implement `search(...) → list[JobOpportunity]`.
3. Register the adapter in the portal registry used by the search orchestrator.
4. Use `CachedHttpClient` for all HTTP calls so caching and rate limiting apply.
5. Filter results with `matches_india_scope_or_global_remote(...)` from `regions.py` unless the adapter is inherently India-only.
6. Populate `source` with a stable portal name so cross-portal deduplication and the Portal Health Bar work.
7. Add tests with `httpx.MockTransport` covering both a successful response and a failure/empty response.

---

## Submitting a Pull Request

1. **Create a branch** from `main`:

   ```powershell
   git checkout main
   git pull origin main
   git checkout -b fix/short-description
   ```

   Use a descriptive prefix such as `fix/`, `feature/`, `docs/`, or `test/`.

2. **Keep it focused** — one adapter, one fix, or one improvement per PR. Small PRs are reviewed faster.

3. **Make your changes** and add/update tests and docs where relevant.

4. **Verify locally**:

   ```powershell
   ruff check main.py job_pilot tests
   pytest tests -q
   ```

5. **Commit** with a clear message explaining *what* and *why* (e.g. `Fix SmartRecruiters country mapping for India jobs`). Don't commit the `patch/` folder or local data/cache files.

6. **Push** your branch and open a pull request against `main`. In the description include:
   - What changed and why
   - Which issue it fixes (e.g. `Fixes #123`)
   - How you tested it (test command output or a short note)
   - Screenshots for UI changes, if applicable

7. **Respond to review feedback** — push follow-up commits to the same branch; CI will re-run automatically.

### What reviewers look for

- Tests pass and lint is clean
- No regressions to offline/privacy guarantees
- User-facing behaviour is documented in `README.md` when relevant
- Code matches existing structure and readability

---

## Reporting Security Issues

Please do not open a public issue for security vulnerabilities (for example, anything that could cause local data exposure or unsafe link handling). Use GitHub's **Security → Report a vulnerability** (private advisory) on the repository instead.

---

## Community Guidelines

Be respectful, constructive, and welcoming. Harassment or discrimination is not tolerated. Assume good intent, give actionable feedback, and help newcomers get started. By participating, you agree to uphold these expectations.

---

## License

By contributing, you agree that your contributions will be licensed under the [MIT License](LICENSE), the same license as the rest of the project.

---

**Built for Indian job seekers. Runs locally. Costs nothing.**
