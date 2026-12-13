# Codex becomes the main executor (shipped)

Why: the maintainer decided on 2026-12-13 to hand main development to Codex, frontend
included; until then Codex took only clear backend tasks.

## Shipped
- `docs/workflow.md` ("Roles"): the "Today" line names Codex the main executor for backend
  and frontend work and the architecture work under #1381 and #1384, and Duet the executor that
  finishes its open PRs and takes the tasks the planner hands it. The rules themselves are
  unchanged: a frontend PR still shows screenshots and is merged by the maintainer. Work that
  needs a real model API key or a browser goes to the planner's threads, not to Duet.
- The label for a maintainer's decision is `needs-maintainer` (was `needs-collins`), renamed on
  GitHub so existing issues keep it.

## Not verified
- Nothing to run: documentation only.

## Follow-ups
- Unstarted `duet` issues move to `codex` in the Plan issue (#1341); issues with an open Duet PR
  stay with Duet until that PR lands.
