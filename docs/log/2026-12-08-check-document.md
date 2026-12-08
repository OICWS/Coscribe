# CheckDocument checks a finished office file and reports findings by location (partly shipped)

Why: #1207 step 7, the first new tool (#1291). A deck had CheckPresentation, a Word or Excel write
had its page check, and nothing checked a finished file on request. Each reported in its own shape.

## Shipped
- `CheckDocument(path)`, read-only, for .docx, .xlsx, .pptx and .pdf (`tools/_check_document.py`,
  registered with ConvertFile since both lay files out with the office program). It returns
  `checked`, `not_checked` (each check that could not run and why, never counted as passed) and
  `findings`, each with `severity`, `where` (`page`, `slide` or `part`), `problem`, and
  `evidence` and `fix` where the check knows them; past 40 the rest are counted.
- The checks: the package (a damaged or doubled part, which stops the rest); a Word or Excel
  file's pages as the office program lays them out (`_page_check.page_findings`, the same rules
  as a write's `page_check`); a deck slide by slide with the compiled-deck checker run on any deck,
  hidden slides, fonts another computer may lack and heavy media (`office/pptx/check.py`); a PDF's
  pages.
- CheckPresentation is gone: `CheckPresentation` and `check_pptx_delivery` are in `RENAMED` and
  reach CheckDocument. Its motion summary (which slides have a transition, animation or audio)
  was a listing, not a finding, and was dropped.
- The coordinator's instructions ask for CheckDocument before a finished file is handed over.

## Not verified
- With a real model; the layout check with a real office program (tests lay out a stand-in PDF;
  the write tools' page check already runs it on Windows).

## Follow-ups
- #1291 part 2: Excel's cell findings and formula errors, Word's tracked changes and open comments.
- #1291 part 3: a finding opens the preview at its page, slide or cell. Part 4: ReviewWork's report
  in the same shape.
