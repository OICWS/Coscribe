# [runtime] Pin the RunPython contract received through the turn adapter (#1384)

## Shipped

A fake model captured the same chat on 2ae2d79 and 57cabdc. RunPython is deferred. Its ToolSearch result requires script and description, with an optional numeric timeout defaulting to 120. Neither commit advertises code. The comparison found no production change to revert. The regression test exercises the web turn and compares the full deferred description and schema against the earlier capture.

## Checked

Used the same dependencies and empty workspace on both revisions. Sent `Find RunPython to check a spreadsheet.` and scripted ToolSearch for RunPython followed by Ready. Captured each bind_tools list as OpenAI function definitions and each received message type and content. SHA-256 prefixes use compact UTF-8 JSON in insertion order.

| Input | 2ae2d79 | 57cabdc |
| --- | --- | --- |
| Ordered tools, descriptions and schemas on both calls | 21, 5ccd7c23fb2cbf72 | 21, 5ccd7c23fb2cbf72 |
| System prompt after path normalization | 306fda0e7f998ff3 | 306fda0e7f998ff3 |
| RunPython search entry including 2,648 description characters | 2db377853925c5a3 | 2db377853925c5a3 |

Raw differences were pytest temporary directory numbers and the local minute in the user context. Replacing only those with pytest-N and HH:MM yields an empty diff. Two focused tests passed on the current branch and Ruff passed.

## Not verified

No live requests, provider-side transformations or production timing measurements.
