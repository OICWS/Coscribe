# The card for changed folder rules names what ends on confirming (shipped)

Why: a folder's accepted `deny` and `ask` rules hold until the person confirms a changed or removed
`settings.json` (decision 0108). The card asked for that with "Use them" and didn't say which rules
would stop.

## Shipped
- When the rules changed or were removed, the card in Task details has **Confirm** in place of **Use
  them** and lists the accepted blocking and ask-first rules that end on confirming. A folder seen for
  the first time still shows **Use them**.
- The card's title and the line of an accepted folder are whole sentences in each language. Chinese has
  no space inside them and separates names with `、`. English no longer says "its own its own notes".
- With the settings removed and nothing else in the folder, the title says so.
- The card words its rules in Chinese too. A tool keeps its own name, as on the Rules page.
- The text of empty Outputs is translated.
- The card moved from `TaskPanel.tsx` to `components/environment/FolderNotes.tsx`, with the words for
  its rules. The frontend frame is 130 lines shorter.

## Not verified
- none

## Follow-ups
- `ruleSentence` words a command rule only for a tool id with a lower-case `command`, so
  `RunCommandInBackground(git status*)` reads "RunCommandInBackground: git status*".
