# Hold nested component cards to the code and refresh the frontend and evals guides (shipped)

Why: a doc audit of `main` at 67995a17 (2026-12-20) found that `tests/test_module_cards.py` read
only top-level and `tools/office/*` cards, so the `tools.exec`, `tools.bookkeeping`,
`tools.web` and `runtime.models` cards had drifted, and that the frontend and evals guides
lagged the screenshot rules and the fidelity suite.

## Shipped
- `tests/test_module_cards.py` reads every `AGENTS.md` under `src/coscribe/`.
- `tools.exec` card: all 13 missing names of `__all__`, `coscribe.thread_paths`, the
  capabilities and output-witness files, and back under 60 lines. `tools.bookkeeping`:
  `coscribe.thread_paths` and `coscribe.tools._revisions`. `workflows`: a saved report grant
  permits one write by its format's writer. `runtime.models` gets its `CLAUDE.md` stub.
- `frontend/AGENTS.md`: a Screenshots section, `components/slides/*` as the hot folder, the e2e
  `SPECS`/`EXCLUDED` rule and the Windows Slides run, and two path fixes.
- `evals/README.md`: no `--effort none`; the fidelity manifest's 60 tasks and the held-out rule.
  `evals/AGENTS.md`: the fidelity baseline model, the container rule and a short "Fidelity and
  baselines" section; a `CLAUDE.md` stub beside it.

## Not verified
- The card test was not run here (no `grimp` in this session); an AST reading of the imports
  matched the test's result on every card it already covered. CI runs the test.
