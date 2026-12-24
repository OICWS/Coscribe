# The first read of an Office file brings its usual edit tools

Why: every Office edit tool is found through `ToolSearch`, so a small edit spent several model calls
on searching before it changed anything (Batch 46 T11 in #1341).

## Shipped
- `runtime_lg/first_read.py`: the first successful `Read` of a Word, Excel or PowerPoint file in a
  chat goes to the model with the schemas of that format's usual edit tools, ready for `UseTool`.
- Only the request carries them. The tool list, the system prompt and the stored result do not
  change, and later requests repeat the earlier ones, so the provider's cache holds.
- A tool goes out once per chat, not again after a search returned its schema, and only when the
  agent has it and it is not already bound.

## Not chosen
- `RunPython` is not among them: scripts stay the choice for what no edit tool does.
