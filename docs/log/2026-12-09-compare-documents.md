# CompareDocuments: what changed between two versions of an office file (partly shipped)

Why: step 7 of #1207, the third new tool (#1302). To say what someone changed in a file, or to
check that its own revision changed only what was asked, the model had to read both versions
whole or diff their XML in a script.

## Shipped
- `CompareDocuments(before, after)` (`tools/_compare_documents.py`, built with ConvertFile): a
  read-only, deferred tool for two Word, two Excel or two PowerPoint files. Word: the body's
  paragraphs, not counting empty ones, and table rows. Excel: each sheet both versions have, cell
  by cell, with a formula as written; a sheet added or removed is one change. PowerPoint: each
  slide's text, and an edited slide shows only the lines that differ.
- Items are matched with a sequence diff. Inside a replaced run, each earlier item is matched to
  the next later one that reads alike. So an inserted paragraph or slide is one change, not
  every later one shifted, and an unlike replacement is one item removed and one added.
- It returns counts of `added`, `removed` and `changed`, and `changes`, each by place in the later
  version (a removed item by its place in the earlier one). Past 60 changes, the rest are counted.
  It compares text and values only, not formatting, pictures or layout, and says so.
- The coordinator's prompt names it for telling what changed between two versions.

Checked live with DeepSeek (`deepseek-flash`): asked what changed between two versions of a
contract, the model made one CompareDocuments call. Its reply listed the notice period changed
in paragraph 4, the added clause in paragraph 5 and the fee changed in table 1, row 3
(`screenshots/2026-12-09-compare-documents.png`).

## Not verified
- Large files (thousands of rows or slides): the sequence diff is quadratic in the worst case.

## Follow-ups
- Part 2 of #1302: the changes as a list in the chat, a slide or cell opening the later file's
  preview there.
