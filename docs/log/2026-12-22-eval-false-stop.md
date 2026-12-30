# A picture no longer stops an evaluation (shipped)

Eval runner for #1510, batch 43 item D2. No product code.

- The pilot of the four-arm comparison stopped at its last task with "HTTP 429 warning". No
  provider had sent one: the model looked at a picture, and its base64 text contained `+429/`.
  A document about billing or a quota would have stopped a run the same way.
- The runner now ignores what the model or a tool wrote in OpenCode's event stream. An `error`
  event, stderr, incomplete lines and the error of a failed tool still stop every arm.

Checked: `tests/test_eval_stop.py` covers a picture, a sentence and a failed tool, each arriving in
pieces. Replaying the event streams of the pilot, 1,748 events, raises no warning.

Not verified: how OpenCode words a real 429. The subscription sent none during the pilot.
