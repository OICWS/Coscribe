# A PDF's page numbers follow the pages that went in, and a stale contents page is named (shipped)

Why: on OfficeVal dev task 017 (a contents page put after the cover of a 16-page PDF) Flash
inserted the page and stopped: `EditPdf`'s note named the `running_text` op that renumbers the
"第 N 页" footers, but the agent never sent it, and its contents page listed the numbers from
before the page went in (学习结构说明 2, where it is now page 3).

## Shipped
- `EditPdf`: when pages go in, out or move and the pages draw their own number label, the label
  is set to each page's new place and copied onto a page put in, with no extra op;
  `"renumber": false` on the insert, delete or move keeps the old numbers.
- A page that went in and lists three or more entries whose smallest number is its own page or
  earlier gets a note: its numbers are the ones from before it went in, how much later the pages
  now are, and to build it again.
- The report no longer lists a property the file leaves null as the text "NullObject".

## Checked
- 017's own run, its contents page inserted again by the new code: the checker's footer
  renumbering and contents-page footer items now hit, 16 to 24 of 65, and the report names the
  stale contents numbers.
- Live on `opencode:deepseek-v4.1-flash`, one run of 017: 0.28 (0.25 before). The agent sent
  `"renumber": false` itself, twice, to keep the numbers its sample picture shows, so the footer
  items still missed; the score turns on that reading, as on 2026-11-30.

## Not verified
- A PDF made by Word or WPS on Windows; the tests build theirs with reportlab.
