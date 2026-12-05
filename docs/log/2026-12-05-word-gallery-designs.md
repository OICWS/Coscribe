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

## Checked in Word
- WordEval's 45 gallery cases on the maintainer's machine (a Chinese Word), the tool called
  directly: every design inserted where Word's gallery puts it, with no error, and 4 of 45 pass.
  The rest fail on what a Chinese Word writes and the English references do not: translated
  field names, the 9 pt centred default header and footer style, and translated words inside
  designs ("Page 1 of 2" as "1 / 2"). That run found fields in a grouped footer text box (Facet),
  School and Course unfilled, and design names Word starts with a space; all are fixed and
  Facet's and Integral's fields were rechecked filled.

## Not verified
- A score against the references in an English Word. CI has no Office.

## Follow-ups
- Grade the gallery cases again in an English Word.
