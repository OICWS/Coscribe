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

## Not verified
- Windows execution, including errors 1175, 1176 and 1177. A timed stop
  cannot establish where inside the native call the process stopped.
- Power loss, Word, Excel, OneDrive and real-machine properties (#2024).
  Windows remains unproven pending the evidence required by #2078.
