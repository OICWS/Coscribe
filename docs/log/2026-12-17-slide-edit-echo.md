# Return the values written by slide text and shape edits (shipped)

A caller checking a small change had to infer it from a shape summary or
read the deck again.

## Shipped

`EditSlideText` and `EditShape` return a short `written` map in addition to the
existing result. It carries changed fields only. A title or body comes from
the updated placeholder, a phrase replacement reports its new text once
and removal reports the empty string. Each text value is capped at 160
characters including the ellipsis.

The shape echo uses slide coordinates in inches and includes rotation, fill,
gradient stops and angle or text color when written. No tool definition or
per-conversation data changed.

## Not verified

No live model call or measurement of token savings.
