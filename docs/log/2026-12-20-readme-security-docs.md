# Bring the app README and the security documents up to date (shipped)

Why: a doc audit of `main` at 67995a17 (2026-12-20) found the app README describing Auto mode
before decisions 0065, 0066, 0067 and 0073, listing half the built-in skills and one skill
source, and explaining an aisuite patch that no longer exists; the security documents missed
two listeners, `edit_deck` and Bypass mode.

## Shipped
- `office-agent/README.md`: the Auto mode bullet follows `SECURITY.md`; all ten built-in skills;
  both Discover sources; the aisuite paragraph removed; the CI badge points to this repository;
  the packaging path; the Test section names `scripts/check.sh` and how CI picks tests.
- `SECURITY.md`: `edit_deck` writes a copy into the shared folder; the event limit of 30 runs an
  hour is a default, at most 120.
- `docs/security/review-pack.md`: the event listener and the `coscribe-mcp` HTTP listener join
  section 4; the closed open question is gone from section 6.
- `docs/security/prompt-injection.md`: Bypass and `/bypass`, decision 0073, the current path of
  `http_request.py`, the tool's current id and a missing parenthesis.
- `coscribe-pptx` README: the in-memory edit example imports what it uses.

## Not verified
- No local pytest run (no project environment in this session); CI runs the doc tests.
