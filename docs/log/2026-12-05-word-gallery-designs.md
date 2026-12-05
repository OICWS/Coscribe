# Word's own gallery designs come from the installed Word (shipped)

Why: a request that names a design from Word's gallery (a header or footer layout, a page number
style, a cover page, a text box, a watermark) was answered with one built by hand, which is not
that design (#1244). WordEval names one in 45 of its 546 atomic cases.

## Shipped
- `InsertWordDesign` (`tools/office/docx/_designs.py`, decision 0068): with an empty name it lists
  a gallery's designs as the installed Word names them; with a name it has Word insert that
  design where its Insert gallery does and fills its fields (title, author, company, abstract,
  date...) through the content controls they are bound to, matched by the property they map to so
  a Chinese Word's translated titles do not matter, in a copy that replaces the file once Word
  saved it. Without Microsoft Word it inserts nothing and says so.
- `_office_com.run_job` runs any Word, Excel or PowerPoint job under the one lock and timeout
  conversion used; `installed` says whether a program can be driven.
- The Word skill sends a named gallery layout to the tool.

## Not verified
- Everything that needs Word: the PowerShell scripts, the names a Chinese Word gives its designs,
  where each gallery lands, and WordEval's gallery cases graded in Word. CI has no Office.

## Follow-ups
- Run WordEval's gallery cases with the tool and grade them on the maintainer's machine.
