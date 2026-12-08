# Edit, Write and MultiEdit change a file only after it was read; MultiEdit takes a list (shipped)

Why: #1207 step 5, second half. As in Claude Code: a model that has not seen a file can't
replace what is in it, and MultiEdit's edits are a list instead of a `---`-separated string.

## Shipped
- Edit, MultiEdit and a Write over an existing file refuse a file this conversation has not read
  ("Read <path> before changing it"). Read of any format counts, as does the conversation's own
  Write; a file moved or copied keeps what was known of it. The check that the file did not
  change since that read was already there.
- A saved workflow's tool step is exempt: its arguments were approved when the task was saved,
  and a scheduled run's fresh conversation would otherwise refuse every Write after the first
  run. `workflows` sets `current_agent` to `SAVED_STEP` (new in `coscribe.runtime`) around a
  tool step.
- MultiEdit's `edits` is a list of `{old_text, new_text, replace_all?}`, each edit with its own
  `replace_all`. The streamed Doc draft reads the list.

## Not verified
- On Windows.
- With a real model: one Read before an edit is a round trip more where the model made the file
  with a script.
- A saved workflow step or a recorded call that passes MultiEdit's old string form now fails
  validation.

## Follow-ups
- Edit in a .docx keeping its formatting (the rest of step 5).
- After an app restart, or in a forked conversation, a file has to be read again before it is changed.
