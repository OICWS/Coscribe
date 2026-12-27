# Settings has a Storage page (shipped)

Why: nobody could see what Coscribe keeps on the computer or free any of it (S2 of "Storage" in
#1341).

## Shipped
- `web/storage.py` has the one list of the places Coscribe writes, in five groups: can be
  cleared, removable and installed again, managed elsewhere, in the person's folders, shown only.
  `tests/test_storage_places.py` reads the code and fails on a name in the state folder that no
  place claims; what is there anyway is counted under "Other files".
- `/api/storage` lists them, one request per place adds up its size, and clearing refuses while a
  conversation, a scheduled run or a background command is at work. Links are neither followed
  nor removed. What was cleared goes in the activity record.
- Clearing page previews runs the daily clean-up of S1 now, with the same checks.
- Uploads are listed with the conversations and scheduled tasks that name them, and the chosen
  ones go to the Recycle Bin if they are still as listed.

## Not verified
- Windows, and a real state folder.

## Follow-ups
- What each conversation takes, once #1922 stores conversations one file each. Its database needs
  a place in `PLACES`.
- PowerPoint templates have no page of their own to manage them; Storage opens their folder.
