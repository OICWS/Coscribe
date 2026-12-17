# Read a relative Office lock name in the workspace (shipped)

A bare name such as `~$Report.docx` went through home-directory expansion.
WorkspaceScope now treats that single component as a literal file name.
Existing locks remain protected against replacement, deletion and moves.
Auto mode never counts a missing lock name as a conversation-owned write.
Both `~/x` and `~user/x` still expand before permission checks.

## Checked

The portable regression reads the owner text through FileToolkit, attempts
a refused overwrite and compares the original bytes. The home-path controls
also check the read-only grant. The static approval test still sees no owned lock. Both run in the normal Windows and Linux suites.

## Not verified

Opening a document in desktop Word while reading its lock file.
