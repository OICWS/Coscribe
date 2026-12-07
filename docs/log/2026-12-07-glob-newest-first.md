# Glob lists newest first and can list folders (shipped)

Why: #1207 step 4, second half. Claude Code's Glob sorts by modification time, so the file just
made or changed is at the top; and a person's "what's in this folder" needs its folders too.

## Shipped
- `Glob` returns entries newest first and takes `folders` to list folders as well, each ending
  in `/` (`tools/files.py`).
- It walks the folder instead of `rglob`, so a `pattern` with `..` can't climb out of `path`,
  and resolves every entry through the workspace scope again, so a link pointing outside is
  left out.

## Not verified
- On Windows (modification times and folder links there).
