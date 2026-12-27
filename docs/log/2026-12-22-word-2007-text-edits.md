# Word 2007 files take tracked text edits (shipped)

Why: replacing, deleting or inserting text in a file from Word 2007 was refused with "failed
schema validation" (Bug 132 in #1609). The file was not changed. An edit gives each paragraph a
`w14:paraId`, but such a file does not declare the `w14` namespace, so the `mc:Ignorable="w14"`
written beside the IDs named nothing and the schema check rejected them.

## Shipped
- `_ensure_para_ids` in `tools/office/docx/_xml.py` declares `w14` on the document root when the
  file does not, and keeps every other namespace prefix the file declares.
- On 53 Word files from Apache POI's test data with a word to replace, 48 take the edit; 19 did
  before. None of the 29 new ones declares `w14`.

## Not verified
- An edited Word 2007 file opened in the real Word on Windows.
