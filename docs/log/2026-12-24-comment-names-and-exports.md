# Comment names, whole exports and a dashboard's oldest data (shipped)

Why: Four reported defects showed something other than what is stored. Bugs 180 and 183 of #1609,
and 368 and 381 of #1898.

## Shipped
- A new comment or reply on a slide or a Doc shows the name set in Settings, or "You" ("你") when
  none is set, instead of the computer's account name. Coscribe's answers show "Coscribe". A reply
  stores who it is by, so a person who is called Coscribe does not end the wait for its answer.
  Comments stored before keep their names.
- Exporting a conversation holds every turn, also those that `/compact` folded away. Turns of a
  folder whose permission was taken back stay out, and the side chat still reads the current part.
- "Data from" on a dashboard names the oldest source also when the sources use other time zones.
- A Doc printed from the browser while a chart's data is edited no longer prints that data under
  the chart.

## Not verified
- The Windows desktop app, and the system's print dialog.
