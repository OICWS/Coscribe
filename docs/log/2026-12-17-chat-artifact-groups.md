# Recycle a chat's complete deck and Doc groups (shipped)

Deleting a conversation with its files could leave a deck's build history
behind or take an image out of a Doc still used by another conversation.

## Shipped

The delete dialog offers one entry per group. Each file in its pages or Doc
folder must have a creation record, still match it, be deletable in the
workspace and pass the same other-conversation checks as the primary file.
The build records its own manifest and undo outputs alongside the pages the
conversation wrote. A folder with missing evidence stays in place, including
for older conversations.

The confirmation covers member paths and bytes. Cleanup reserves them and
uses the Artifacts menu's grouped recycle and recovery path. The OS receives
the primary file and folder separately. Restore both to their original folder.

## Not verified

The regression moves the items to a test bin and restores them. It does not
drive Windows Explorer.
