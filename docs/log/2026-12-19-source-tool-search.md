# Rank tools for the open file (shipped)

The printed footer request in #1539 led to five tool searches and no call to the
built-in PDF editor. The separate offline probes in #1533 returned no match for
three languages.

## Shipped

- ToolSearch reads the current turn's verified file type from message metadata.
  When a built-in tool matches the query and the file, it gets priority. An exact
  tool name still wins. If the built-ins share no words with the request, search
  offers a small set for the format, starting with an existing-file editor.
- An unbound turn uses the original ranking. Search changes neither the cached
  tool list nor the rules for approving and executing calls.
- On reconstructed Chinese, Japanese and Spanish footer requests, EditPdf ranked
  first with 0, 20 and 300 additional tools. Each result included its full schema.

## Not verified

No provider call or live routing measurement. Ranking a tool first cannot establish
whether a model will choose it or supply the right arguments.

## Follow-ups

Connector result identity is a separate item in #1341.
