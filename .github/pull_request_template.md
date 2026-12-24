## What does this PR change?

<!-- A short description of the change and the problem it solves. -->

## Related issue

<!-- e.g. Fixes #123, Closes #456 -->

## Type of change

- [ ] Bug fix
- [ ] New feature / portal adapter
- [ ] Documentation update
- [ ] Test or refactor (no user-facing behaviour change)
- [ ] Other:

## How was this tested?

<!-- Paste the relevant test output or describe manual steps. -->

```powershell
ruff check main.py job_pilot tests
pytest tests -q
```

## Checklist

- [ ] Tests added or updated for this change (new adapters include a `MockTransport` test)
- [ ] `ruff check main.py job_pilot tests` passes
- [ ] `pytest tests -q` passes locally
- [ ] No secrets, API keys, or personal resume data are included
- [ ] No telemetry or data upload was added
- [ ] User-facing behaviour is documented in `README.md` (if applicable)
