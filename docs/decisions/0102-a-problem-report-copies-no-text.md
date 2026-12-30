# 0102: A problem report copies no text, only names the program itself defines

Status: proposed (2026-12-28). Issue #2082, part 1. Builds on 0045 and 0052.

## Context
When a window crashes or a connection fails, the person has only screenshots and a server log to
give to whoever helps them. The log can quote a key, a chat, a document or a file name. Removing
what looks secret from such text misses a password or a sentence that looks like any other.

## Decision
- **The person makes it, reads it and saves it.** The `/doctor` card and the crash screen open it. The
  window shows the file's bytes and saves those same bytes. The app sends it nowhere.
- **Its fields are listed in `web/problem_report.py`**: Coscribe's version; the system's name, release,
  version and processor type; each `/doctor` check's id, state, reason and HTTP status; the crash's
  error type, React error number and places in the shipped scripts; and for this server run and the
  one before it, each logged error's level, logger, exception types, places in Coscribe's modules
  and count.
- **When Coscribe doesn't open, the desktop app makes it** (`startUpReport.ts`), because the server
  can't. It has how the start ended (result, exit code, signal, system error code) in place of the
  checks, the crash and the words, and reads the same two logs. A list written at build time names
  the shipped modules and their classes; Python's own errors are a fixed list. The buttons are on the
  start-up failure screen and on the server's recovery page.
- **No text is copied.** An error's message, a log line, a path, a model or provider name and a check's
  `detail` stay out. A value is a number, or a name found in this program: an exception class or
  logger that is loaded, a module or script that ships. Anything else reads "other" or is dropped.
- **The person's own words** are the one free text: at most 2,000 characters, through `redact_secrets`.
- **Making it asks no model.** It repeats the last model check, or leaves it out.

## Consequences
- A helper sees where and how the code failed, not the message. The person can write that themselves.
- An error class of a library that this run has not loaded yet reads "other".
- A new `/doctor` check or finding needs a `reason` that is a fixed word.
- The log is read by two implementations, in Python and TypeScript. A change to one is due in both.
- Sending a report from the app still needs its own record.
