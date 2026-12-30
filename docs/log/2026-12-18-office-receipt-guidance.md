# Explain what an Office save verified (shipped)

Why: In the [timed sessions](https://github.com/OICWS/Coscribe/issues/1533#issuecomment-7847835278),
the Excel and PowerPoint runs continued for about a minute after an independent
check first found the requested result.

## Shipped
- The last line of a successful Office tool result tells the model what the
  comparison covered and when to check the layout visually. A whole-file
  replacement reports the byte check. Unverified fields are named separately.
- The note is added only to model requests. History, delivery checks and
  replay keep the original JSON. Script receipts require host confirmation
  for a clean result.

## Not verified
- Live timing and the separate Python and Node host implementations.
  Tests use simulated receipts for both script tools.

## Follow-ups
- The next timed sessions in #1533 can measure time after independent validity.
