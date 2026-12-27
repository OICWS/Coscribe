# Optional You.com web search (shipped)

Why: The free engines `WebSearch` uses are blocked or rate limited on some networks. You.com's
search can be reached without a key, and with a key through its Search API.

## Shipped
- `tools/web/_youcom_search.py`: with `COSCRIBE_WEB_SEARCH_BACKEND=youcom`, `WebSearch` asks
  You.com before the free engines. The selected account's paid search, when it is on, still
  goes first. With `YDC_API_KEY` it calls `https://ydc-index.io/v1/search` with `X-API-Key`;
  without one it sends one stateless `tools/call` for `you-search` to
  `https://api.you.com/mcp/free`. Results come back in the usual `{"title", "url", "snippet"}`
  shape.
- If You.com fails or finds nothing, the free engines run unchanged, and a final error says
  You.com failed too, after any paid-search failure. Without the setting, You.com is not
  contacted.
- `tests/test_youcom_search.py` covers both paths, SSE answers, the opt-in, fallback and errors.

## Not verified
- A live keyless search from Windows, or through a proxy.
- The desktop app's loading of the new setting from `.env` (it uses the same loader as the CLI).

## Follow-ups
- None.
