# Picture views read as one line in the chat (shipped)

Why: when the agent looked at several pictures, each ViewImage call showed as a bare "ViewImage"
row with no file name, and a run of them read "ViewImage, ViewImage, ViewImage, and 1 more
action". The maintainer chose a chat-only fix over letting ViewImage take several pictures per
call (mainstream agents also look at one picture per call and fold the rows in the UI).

## Shipped
- `frontend/src/lib/transcriptGrouping.ts`: one ViewImage or ViewPage call reads "Viewed scan.png"
  ("Viewing" while it runs). A run of them is one clause that keeps the names, "Viewed 5 images:
  a.png, b.png, c.png, +2 more" ("pages" for ViewPage, "files" when the two mix); a picture viewed
  twice counts once. The tool definitions, the prompt and the evals are unchanged.

## Not verified
- Not looked at in the running app; screenshots are left to the planner (#1389).

## Follow-ups
- None.
