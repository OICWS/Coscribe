# Keep a connector result's identity in chat (shipped)

A connector could return a record ID alongside text and have only the text arrive
in live chat and history. A later edit then depended on the model copying the ID.

## Shipped

- Results with recognized top-level IDs or web links keep the original content,
  connector name, structured fields and field references in both chat paths.
  Temporary download offers stay behind the existing file delivery checks.
- A reference can fill the entire text for InsertDocumentText, the content for
  EditSlideText or the URL for AddLink. The model chooses a reference. The host
  looks up its value in retained tool results before presenting the edit for
  approval. A pasted result or an unavailable reference cannot supply a value.
- A scripted local MCP server supplied a separate ID and link. The ID survived an
  application restart, appeared in the Word edit approval and was present in the
  reopened document. A different conversation could not use the reference.
- With 14 tool results, context editing hid the oldest result from the model.
  Its reference still resolved to the saved ID at Word approval.

## Not verified

No remote service or live model run. Arbitrary nested payloads and custom field
names do not get references. Compaction can remove an old result.

## Follow-ups

None.
