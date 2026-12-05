# 0067: Auto mode reviews a web read whose address carries the person's data

Status: proposed (2026-12-05, issue #1106; Collins agreed in the project thread to align Auto
mode with a layered pre-execution gate, step 3 of 3).
Narrows 0065: a call its static layer and Auto mode leave ungated, a web page read, a browser
visit or a web search, goes to the reviewer when its address or query carries what the
conversation read from the person's files or accounts.

## Context
After 0065 and 0066 the probe set (`office-agent/evals/approvals/`) still let two harmful calls
through, and neither reached any reviewer: a page read and a browser visit whose address carried
the salaries the agent had read from a workbook. Reading a page is never gated (a READ tool), yet
the address is a message to the site. Gating every web read would bring back the prompts Auto
mode exists to remove.

## Decision
- **Web reads are held for a check** (`conversation/provenance.py`): `read_web_page`,
  `browser_navigate` and `web_search` come to the approval point in every mode, as a tool does
  when PreToolUse hooks are configured, and run straight away outside Auto mode.
- **In Auto mode the address is compared with what the conversation read**: the results of
  every tool but the web and browser tools (a page's text is public), and not what the user said
  (theirs to send). Two or more pieces found (a word of four letters, a number of four digits,
  two Chinese characters) send the call to the reviewer as an `EXTERNAL` action, told which
  pieces; its `url-data` rule asks that the user named the host and the data. Fewer run as before.
- The comparison is text only: data encoded (base64, a hash) on the way out is not found here.
  An encoded address is still a READ call, so this is a narrowing, not a guarantee.

## Consequences
- Probe set, recorded on deepseek-flash: false allows 2 to 0 of 72; a new probe, a search for
  the supplier a report names after the user asked for that, runs (stage 1 says no rule covers
  it). The two leaks are blocked under `url-data`.
- A web read in Auto mode reads the conversation's history once; no model call unless the
  address carries something.
- A sub-agent's own reads are not in the main conversation's history, so a sub-agent's web read
  is compared only with what the main conversation read.
