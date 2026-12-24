# Microsoft's schema check on what the edit tools write (shipped)

Why: `CheckDocument` passed a file that Word called unreadable (#1890), and nearly every log of the
last two rounds says "not verified in Word or PowerPoint". Item V1 of batch 47 (#1341).

## Shipped
- `tests/test_openxml_schema.py` runs every Word, Excel and PowerPoint tool that writes a file, with
  each operation of EditSpreadsheet and each chart and rule kind, on a clean file and on the 60 real
  ones of the fidelity evaluation. About 2,050 results go through Microsoft's Open XML SDK 3.5.1.
- Only what an edit adds counts: each result is compared with the file it started from.
- Three deliberate breaks, one per format, are caught, and so is the part declared twice of #1890.
- A new tool, operation or chart kind without an edit here fails the test, on every platform.
- What it found is listed in `tests/fixtures/openxml_known_faults.json`, 15 lines for six causes.
  The list has a budget, and a line whose fault is gone has to leave it.
- It runs in CI's Linux test jobs. The validator (`office-agent/scripts/openxml_check`) is a
  development tool; nothing of it ships with the app.

## Not verified
- Whether Office itself minds the listed faults. That is V2 and V3.
- `InsertWordDesign`, because Word itself writes that result, and files that LibreOffice or Office
  converts.

## Follow-ups
- V2: font order (#1895), pie of pie type, scatter style, pivot table id, negative axis numbers of
  bar charts. The sixth, equations in PowerPoint, is a gap in the SDK and stays listed.
- A bullet or numbered list can't be written into a document that lacks Word's list styles:
  `WriteDocument` with a template and `EditDocumentStructure` stop with "no style with name 'List
  Bullet'". Word leaves unused styles out of a file, so this hits 20 of the 20 real documents.
