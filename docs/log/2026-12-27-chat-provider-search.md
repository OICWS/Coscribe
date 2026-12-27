# WebSearch uses the selected chat account (partly shipped)

A search should use the account for the selected model when the person allows it, without
trying another paid connection. [The decision in #1912](https://github.com/OICWS/Coscribe/issues/1912)
keeps direct provider search on by default and requires visible prices and an off switch.

## Shipped

- Settings → Providers shows the price of eligible DeepSeek and international Z.AI searches.
  The switch applies to open conversations and asks the server to confirm the saved value.
- WebSearch can bill only the selected model's supported direct connection. A failed or
  incomplete switch, unsupported account, empty answer or failed search uses the free engines.
- Network rules and tool schemas stay in effect. WebFetch keeps its separate fallback.

## Not verified

- Provider responses were synthetic. No live charge or vendor account was tested.

## Follow-ups

- Keep #1912 open for the remaining layers.
