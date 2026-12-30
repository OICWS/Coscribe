# A delete stopped halfway is put back on the next start (shipped)

Why: a delete from the Artifacts menu recycles a Doc, deck, canvas or dashboard and its folder
one item at a time. Its rollback ran only on a caught error, so a process that stopped between two
recycle calls left the group split between the recycle bin and the folder (#1381, part 2).

## Shipped
- `conversation/artifact_files.py`: the rollback copy names its members; `recover_trash` puts
  back each member that is gone, keeps a newer file of the same name, and keeps a copy that lost
  a member or names a place outside its folder.
- `ArtifactRegistry` runs it once per process for its artifacts' folders.
- `tests/test_trash_recovery.py`: a Doc whose first recycle went through and second stopped;
  the group comes back exactly, a newer file is kept, a damaged copy is left for a person.

## Not verified
- A real Recycle Bin on Windows: the tests move the file to a folder standing in for the bin.
- A folder of a file that is not in the registry is not checked on start.
