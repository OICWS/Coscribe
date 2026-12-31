# A workspace's rule on reading holds in the file tools (shipped)

Why: a `deny` or `ask` rule on `Read` is about a file, so it holds in every file tool that opens the file
(decision 0106).

## Shipped
- The file tools check the workspace's rules on `Read` for each file they open, copy, move, convert or
  change, an attached one too. `deny` refuses the call and names the rule; `ask` shows the approval card,
  or makes a workflow or an unattended run wait.
- A picture attached to a message or a mid-reply note is looked at before it is sent: a denied one stays
  back and the chat says why, and one a rule asks about waits for the answer.
- Searching and listing leave such a file out.
- Edit workspace › Rules and the website say what the rule covers, and that scripts, commands and
  connectors are not included.

## Not verified
- Windows: links, junctions and short file names of a file a rule names (#2024).

## Follow-ups
- none
