# A turn that works and then stops without a word is sent back once (shipped)

Why: in SpreadsheetBench dev tasks 41 to 70, three of the four failures were the model ending its
turn with an empty reply partway through: once right after a tool refused a write, once after
building formulas it never wrote. The user would see "[no reply ...]" and a half-done file.
Earlier OfficeVal runs had the same ending (098 once, 096 once).

## Shipped
- `runtime_lg/turn_checks.py`: when a conversation's turn has used a tool and the model's last
  message has no text and no tool call, the turn-end check sends it a note once: continue the work
  if it isn't finished, otherwise tell the user what was done. Workflow agents are left alone; they
  already ask their own agent once.

## Not verified
- SpreadsheetBench, 30 more dev tasks on `deepseek-flash`: 26 of 30 before ($0.41). The three that
  had stopped in silence (39931, 54144, 57693) passed on a rerun with the note ($0.04), one of them
  after the same refused write that had stopped it before.
