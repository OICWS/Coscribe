# The file tools take their Claude Code style ids (shipped)

Why: #1207 step 2, the rest of the file family after Glob and Grep (#1212); decision 0063.

## Shipped
- `read_file` is now `Read`, `write_file` `Write`, `edit_file` `Edit`, `edit_file_batch`
  `MultiEdit`, `copy_file` `CopyFile`, `move_file` `MoveFile`, `delete_file` `DeleteFile` and
  `get_file_info` `FileInfo`. Every old id is in `RENAMED`, so saved workflows, folder rules,
  past conversations and the recorded eval tapes keep working.
- The prompts, tool descriptions and built-in skills name the new ids.
- What read a tool's kind from a `write_`, `read_` or `_edit_` in its id now knows the new ids
  too: the transcript's categories and phrases, the reviewer's evidence log, the plain words for
  a workflow step and the messages a rewind would leave changes after.
- `search_tools` matches a tool's id word by word (`DeleteFile` on "delete file") and also on
  the words of its old ids, which count as its name without making it a longer one, so "delete"
  still ranks `DeleteFile` first and "batch edit" finds `MultiEdit`. The split applies to every
  hidden tool, so a connector's camelCase name (`createIssue`) now matches "create issue" too.
- A live Doc draft follows a write under an old id; a `Read`, `FileInfo`, `Glob` or `Grep` of a
  file no longer shows it as made, nor bumps a draft deck page's version.
- The approvals eval's probes name the new ids; the reviewer's tapes did not change.

## Not verified
- On Windows (no platform-specific code). A real model run with the new names.

## Follow-ups
- The other families, in `docs/plan.md`.
