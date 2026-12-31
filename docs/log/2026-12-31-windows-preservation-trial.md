# Windows file replacement trial for 49-12a (partly shipped)

Why: an earlier copy alone cannot identify the version displaced by a save.

## Shipped
- Tests only. A disposable child on a fixed NTFS volume tries ReplaceFileW
  with a backup. Another process saves at the boundaries of the operation.
  The tests check conflicts, a second save during repair, real failure outcomes
  and restart after fixed and randomly timed interruptions.
- Report missing names before restart and native failure codes still unseen.
  A passing run covers only the outcomes observed. The application still
  uses its existing save path.

## Follow-up experiment
- Measure the swap and repair separately. Count random stops before, between
  and after user-space markers. No post-call stops means inconclusive timing.
- If a second save is visible before repair, leave it in place. If displaced
  during repair, the trial result explicitly names its location.
- Test an alternative that holds the file while moving it aside. Its name is
  briefly absent. Restart copies the backup into a free name only. A new
  outside save in the gap keeps its name.
- Convert inherited permissions to explicit entries on disposable files only.
  The native swap starts with a differently marked staged file. The two-step
  test prepares matching entries first. Neither proves general ACL handling.

## Not verified
- The first run observed 1175, 32 and 2. Errors 1176 and 1177 and the
  follow-up experiment remain unverified on Windows. A timed stop
  cannot establish where inside the native call the process stopped.
- Power loss, Word, Excel, OneDrive and real-machine properties (#2024).
  Windows remains unproven pending the evidence required by #2078.
