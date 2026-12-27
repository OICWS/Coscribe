# A conversation follows its renamed file (Bug 63)

Why: a conversation knows its files by path. After a rename on the Artifacts page the old path is
free, and an unrelated file put there was listed and downloaded as what the conversation delivered.

## Shipped
- Each rename of a registered artifact is kept with its time (`artifact-moves.json` in the state
  folder), and each tool result with when its call began. Outputs, Artifacts and the notes about
  the user's edits follow a file through the renames made after the call.
- Opening or downloading the old path through the conversation answers 404, unless the
  conversation has used that path again since. The Files and Slides panels and the file menu ask
  for what is at the path now, so they still open the unrelated file as itself.

## Not verified
- Windows, and a browser session on the changed panels.

## Follow-ups
- Renames made before this version were not recorded, so those old paths stay ambiguous.
- A renamed Word or Excel file, and a deleted artifact whose path is reused, are not followed: the
  registry holds neither.
- The Slides and Doc panels' own read routes still go by path alone.
