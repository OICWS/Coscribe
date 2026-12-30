# 0106: A workspace's rule on reading holds in the file tools

Status: proposed (2026-12-30; Collins chose the file tools as the place, attachments included).
Extends 0048 and 0063; applies to a workflow's steps as 0103 does.

## Context
A workspace's `settings.json` can deny or ask about `Read(path)` (0063). Such a rule is about a file,
whichever tool opens it, so it belongs where the file is opened.

## Decision
- **A deny or ask rule on `Read` covers every file tool of coscribe that opens the file**: reading,
  searching, file details, previews, comparing, sending it to the chat, and copying, moving, converting
  or placing it in another file. `WorkspaceScope.resolve` asks `conversation/read_rules.py` for each
  path, as it was given and as it resolves, so a link or another spelling is the same file. Scopes made
  for a model's tools carry the check; those behind the person's own clicks don't.
- **Such a file isn't changed either**, since an edit carries its content. A tool may make a new file at
  a named path, and check what it just made; deleting follows its own rules.
- **A search leaves the file out** and says how many it left out. A listing leaves it out.
- **Deny refuses the call and names the rule. Ask shows the usual approval card**, or makes a saved
  workflow or an unattended run wait. A yes counts for the files that call names, until the turn or the
  run ends. A file a call doesn't name outright is refused, and the model is told to read it by name.
- **An attachment is a file like any other.** A picture goes to the model with the message or the note,
  so `conversation/sent_pictures.py` looks at the rules first: a denied one stays back and the person
  sees why, and one a rule asks about waits for their answer.
- **It holds the same from every way in**: a conversation, a sub-agent, the reviewer, a scheduled run,
  each kind of workflow step and a test. Bypass mode and "Never ask" don't lift it.
- A pattern of tool names that matches `Read`, `*` included, is a rule on reading. An `allow` rule on
  `Read` changes nothing, as reading needs no approval.
- **Scripts, commands, the code agent and connectors are not covered**: they open files themselves. A
  person who wants none of them denies those tools by name. The rules panel and the website say so.

## Consequences
- While a workspace has such a rule, its conversations' tool calls stop at the approval step to be
  looked at, as they do with hooks. A rule accepted in an open conversation refuses at once and can ask
  from the next turn.
- A new tool that opens files builds its `WorkspaceScope` with the others and names its file arguments
  in `read_rules.py`. One that draws a page checks the files
  its own renderer finds in it.
- What a conversation read before the rule was accepted stays in it.
