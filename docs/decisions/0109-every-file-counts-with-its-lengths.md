# 0109: Every file counts in a folder's fingerprint with its lengths

Status: proposed (2026-12-31; Collins decided that every file name and content counts with its
length). Extends 0044 and 0108. That nobody is asked again changes 0107.

## Context
What the person accepts in a folder's `.coscribe/` is kept as a fingerprint of its files (0044). Their
yes is for what the card showed (0108), so the fingerprint names each file and its content.

## Decision
- **Each file goes in as its kind, the length of its name, the length of its content, the name and the
  content.** The kind says what the content is: the file's bytes, its size and time, or that it can't
  be read. A file that is missing isn't counted, and an empty one is.
- **The whole SHA-256 is kept.**
- Discovery and the fingerprint use the same verified inventory of workspace skills.
- **A skill is used only when all of its files count.** A folder's first 500 skill files do. A skill in a
  folder under `skills/` that has a file after them is not used, also in an accepted folder. The card in
  Task details names it and says why, and the conversation's context tells the model.
- **An earlier record accepts nothing by itself.** The folder asks once more, and its notes, skills,
  connectors, `allow` rules and `env` wait for that answer.
- **Its `deny` and `ask` rules hold meanwhile.** They are in the record since 0108. A record without
  them vouches for those in `settings.json` while it still matches. They are then noted, so they
  outlive the file as any others do (0108).

## Consequences
- After the update each folder accepted before shows its card once. Edit workspace › Rules is
  read-only there until the person answers. A workflow that needs the folder's `allow` rules,
  connectors or `env` works without them until then.
- A new way to count a file changes the fingerprint, and so asks everyone again.
- `_earlier_snapshot` keeps the earlier form. A test holds one value of it.
