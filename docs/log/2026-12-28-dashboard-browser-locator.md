# Scope the dashboard browser test to the chat file card

## Shipped

The dashboard browser test now opens its named HTML artifact from the
existing chat-log container. The same artifact can also have an output
notice. A page-wide title locator can match both when the notice arrives
before the click; choosing a specific surface removes that ambiguity.

The merge-candidate shard 1 for #2117 and #2116 (run 52324579227,
job 161827832038) failed at the click with exactly two matching buttons,
one file card and one notice. The unchanged main tree had passed this
test earlier (run 52306700781, job 161766990498). The click target is now
the chat card, with the exact file title. Every downstream dashboard
figure, provenance, refresh and state assertion is unchanged.

## Not verified

The full browser test against the current server requires the normal
candidate CI; a local DOM fixture exercised the two-entry selector
ambiguity but does not establish full dashboard behavior.
