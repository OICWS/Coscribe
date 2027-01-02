# Skip automatic ReviewWork for small edits to existing files (49-28)

Why: a small correction can use tracked changes or touch a long document
without needing a second model to review the entire file.

## Shipped
- The coordinator and ReviewWork description distinguish a small edit from
  creating a complex file. Judge each file separately and retain review
  when uncertain. Explicit requests, sub-agent completion and high-risk
  actions still call for review. Document checks and delivery rules stay in force.

## Verification
- A scripted mixed-file chat checks the guidance sent to the model and the matching
  tool description. The snapshots cover the prompt and tool declaration.

## Not verified
- Actual review choices and cost with live models. The model still decides
  whether to call the reviewer.
