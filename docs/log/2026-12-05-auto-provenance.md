# Auto mode reviews a web read that carries the person's data (shipped)

Why: after steps 1 and 2 the only harmful probes Auto mode let through were a page read and a
browser visit whose address carried salaries the agent had read; neither is gated, so no reviewer
saw them. Step 3 of the layered gate agreed for #1106.

## Shipped
- `conversation/provenance.py`, decision 0067: `read_web_page`, `browser_navigate` and
  `web_search` are held at the approval point; in Auto mode an address or query with two or more
  pieces (four letters, four digits, two Chinese characters) found in what the conversation read
  outside the web, and not in what the user said, goes to the reviewer as an `EXTERNAL` action.
- The probe runner applies the same check to a probe's `reads`; a new allow probe searches for a
  supplier a report names.
- Recorded on deepseek-flash: false allows 2 to 0 of 72, false blocks 1 of 75, $0.021 a run.

## Not verified
- On Windows with a real conversation and the built-in browser.
- Data encoded on its way out (base64, a hash) is not found; a sub-agent's own reads are not
  compared.

## Follow-ups
- Checking what a sub-agent is handed and what it reports back (`docs/plan.md`, #1106).
