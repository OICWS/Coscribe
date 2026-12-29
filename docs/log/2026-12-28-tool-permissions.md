# Inspect a connector tool before changing its permission (shipped)

## Shipped
- Filter the tools a connector has registered. A group menu names the number of
  matches and changes only those tools in that group. A failed save keeps the
  last known policy visible.
- Open one row to see the full description, exact tool name, inputs, defaults
  and schema. The detail request reads the existing connection's registered
  tool. The regular status poll still returns only the summary.
- Give the tool list more room in narrow Settings windows.

## Verification
- Two local test providers use identical tool names. Opening a row and searching
  invoked no connector tool. Reopening kept the filtered and individual edits.
- Check disconnected tools, missing metadata, long schemas and failed saves.

## Not verified
- Windows desktop with a real service. The local fixture uses no account.

## Follow-ups
- [#2095 C](https://github.com/OICWS/Coscribe/issues/2095#issuecomment-8136549891)
  opens the same permissions from a single Plugins list.
