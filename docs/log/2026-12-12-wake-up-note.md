# A wake-up shows as a one-line note, not as a message from the user (shipped)

Why: when a timer or a background task woke a conversation, the chat drew
`[Scheduled wake-up reached (timer) -- <reason>]` as if the user had written it (#1318). The
maintainer chose the look on 2026-12-12.

## Shipped
- `components/chatlog/WakeUpNote.tsx` draws it as a left-aligned grey line with a clock icon, like
  the connected-connector note: why it carried on ("Resumed at the time you set", "A background
  task finished, carrying on", "A helper task finished, carrying on", "The event it waited for
  happened, carrying on"), then the model's own reason, cut to one line, whole on hover.
- `wakeUpNote.ts` reads the message `runtime_lg/selfwake.py` sends; `TurnView.tsx` routes it and
  leaves it out of the plain user turns.

## Not verified
- In the desktop app on Windows; no browser could run in the session that made it.

## Follow-ups
- None.
