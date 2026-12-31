# A folder's skill is used only when all of its files are checked (shipped)

Why: a folder's skills wait for the person's yes, and the yes covers the files that were checked
(decision 0109).

## Shipped
- Coscribe checks the first 500 files under `.coscribe/skills/`. A skill in a folder there that has a file
  after those is not used.
- The card in Task details names those skills and says why, in English and Simplified Chinese. The
  conversation's context tells the model, so it can answer when the person asks for one.
- The accepted `deny` and `ask` rules hold as before.

## Not verified
- none

## Follow-ups
- none
