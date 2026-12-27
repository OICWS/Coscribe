# The app lists what an edit changed in an Office file (shipped)

Why: after an edit the model wrote its own scripts to check it, several per task, and a side effect
it did not look for stayed unseen. Row W3 of batch 48 in #1341.

## Shipped
- The result of an edit tool, RunPython or RunNode that wrote a Word, Excel or PowerPoint file has
  `what_changed`: each text or value that differs, with its place, then format, objects and settings
  in short lines. A new file is compared with the file it was made from. The list is bounded and
  counts what it leaves out; `not_compared` names what could not be compared.
- The first list of a request carries a note: hold it against the request, and put back or report
  what nobody asked for. Tool descriptions and the system prompt stay the same, except that
  CompareDocuments now marks a slide line that only moved (`moved`) and shows a long text from
  where it differs.
- It uses CompareDocuments and the engines' save checks. Those got two repairs: comparing a
  workbook looks up each style once (a large one took 17 s, now about 1 s), and a deck with
  SharePoint properties can be compared at all.

## Verified
- Every change to a package part that the engines' checks report (about 1,900 broken files) shows
  in the list; a sixth of them run in the tests.

## Not verified
- The effect on the number of model calls: measured with row W2.
- A script the user moves to the background gets no list when it ends.

## Follow-ups
- Row W4: the closing check runs only where the list and the request disagree.
