# WebSearch keeps provider error details out of tool results (partly shipped)

Search services and transport errors can echo request headers. The conversation should receive
a useful diagnosis without those details.

## Shipped

- Provider search reports the HTTP status or a short connection or timeout diagnosis. It omits
  remote error text and excludes non-web results and
  links containing URL user-info or the literal configured search key. Titles and snippets
  redact a literal copy of that key.
- Existing search order, account choice, request limits, proxy selection, permissions and the
  separate WebFetch path are unchanged.

## Not verified

- Tests used synthetic responses. No live search or provider account was used.

## Follow-ups

- The selected-account route and its Settings control remain part of #1912.
