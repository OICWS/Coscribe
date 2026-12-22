# Message date tests follow the machine's local calendar (shipped)

Why: Two message tooltip tests expected the UTC calendar date even though the app displays local time.

## Shipped
- Both tests now compare the local calendar date of the same timestamp. The app is unchanged.
- The focused suite passed 8/8 in UTC, America/Denver and Pacific/Kiritimati. A deliberately UTC-only formatter in Denver still failed both date assertions.

## Not verified
- The full frontend suite and native desktop UI were not run for this test-only change.

## Follow-ups
- None.
