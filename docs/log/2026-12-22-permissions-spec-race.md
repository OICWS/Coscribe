# The permission browser test waits for the file it reads (shipped)

Why: the first full merge candidate after #1889 failed for a PR because `permissions.spec.ts` read
`out.txt` before the step had written it. Each such failure costs another run of the browser tests.

## Shipped
- `permissions.spec.ts` counts a missing file as "not yet". An error inside `expect.poll` ends the
  poll at once, so its 15 seconds never applied. The test still fails when the file never comes.
