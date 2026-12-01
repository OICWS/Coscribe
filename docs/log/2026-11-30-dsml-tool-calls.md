# A use_tool call left inside DeepSeek's DSML markup is read back before it runs (shipped)

Why: DeepSeek writes a tool call in its DSML markup, and a provider that turns it into an OpenAI
tool call sometimes stops at the first argument. `use_tool` then arrives as
`{"name": "run_python_script\">\n<｜DSML｜parameter name=\"arguments\" string=\"false\">{...}"}`, fails
for lack of `arguments`, and the model's step is lost. 13 of the recorded OfficeVal dev runs on
OpenCode's DeepSeek V4.1 Flash had at least one (011, 017, 022, 034, 045, 069, 086).

## Shipped
- `runtime_lg/dsml_calls.py`: `repair_model_response`, run innermost next to the model, reads the
  tool name and every parameter back out of the leaked markup (DSML tags or plain
  `<parameter>` tags, `string="true"` as text, otherwise JSON), and folds arguments sent beside
  `name` into `arguments`. Approvals, the deferral middleware and the audit log see the repaired
  call. A name that does not start with a tool name followed by `">` is left as it is.
- Tests replay the bad calls recorded in those runs (`tests/test_runtime_lg_dsml_calls.py`).
- Flash reruns of 017 and 069 (the tasks that hit it most): no DSML failure; scores 0.29 and 0
  (069 lost every point to a protected box the agent moved), inside the earlier runs' spread.

## Not verified
- How often the provider still splits a call: the reruns did not log whether a repair fired.

## Follow-ups
- A call the provider cut off mid-markup, or one with `arguments` and no `name`, still fails.
