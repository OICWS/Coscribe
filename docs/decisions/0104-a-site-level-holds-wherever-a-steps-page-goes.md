# 0104: A site's level holds wherever a step's page goes, and a chosen level is kept

Status: proposed (2026-12-29; Collins decided that site levels are checked on redirects, links and
between batched actions, before the request where possible). Extends 0050.

## Context
A workspace gives each site a browser level (0050). The rule is about the sites the AI uses, so it
has to hold for each site a step's page goes to, and a level the person chose has to stay chosen.

## Decision
- **Every address of a step's page is decided before it is asked for**: the address it opens, a
  redirect, a clicked link, a script's move, and a tab the page opens (`browserSiteGate.ts`, on the
  browser session's own request events). The order is 0050's: the workspace's domains, then Not in
  the browser, Use without asking, a yes for this chat, and otherwise a question.
- **Refused or answered no, the request isn't sent**, the page stays where it was, and the step ends
  with the reason. Nothing more of a step with several actions runs.
- **Asked, the request waits for the answer.** The step's time limits, in the app and on
  the server, wait with it.
- **A saved workflow isn't asked on the page** (0028, 0050). At a site its steps don't name the run
  waits for the person and then runs the step again. When the step had already sent something or done
  an earlier action, running it again would repeat that: the step fails, names the site, and is not
  tried again or healed. That holds for a refused site too.
- **Where a page ended up is checked too**, between the actions of a step and at its end, because a
  page brought back from memory sends no request.
- **A level someone chose is written down, Ask each time included**, in the workspace editor and
  through the browser's prompt. A site added in the editor and shown as Ask each time is saved as
  that. One that gets Use without asking or Not in the browser from a parent has no entry and follows it.
- This is about the page's own address during a step of the AI's. The person's own moves are theirs.

## Consequences
- A sign-in or a download that passes through other sites asks about each one that has no level. An
  unattended task needs them named in its steps or set to Use without asking.
- Each step still checks where its page is before it does anything there (0050).
- A new way for a step to open a page needs nothing more, as long as it uses the browser's session.
