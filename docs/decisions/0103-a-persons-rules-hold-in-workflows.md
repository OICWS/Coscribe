# 0103: A person's own rules hold for a workflow's steps as they hold in a conversation

Status: proposed (2026-12-29; Collins decided that workflows must follow workspace rules, hooks and
the script policy). Narrows 0028; applies the rules of 0048 and the floor of 0062 to workflows.

## Context
Saving a workflow is the consent to its steps (0028), so a step runs without a card. A PreToolUse
hook, the script policy's `forbidden` rules and the workspace's `deny` and `ask` rules (0048) are
something else: the person wrote them to hold in every mode (0062). Consent to a workflow doesn't
take them back.

## Decision
- **One check, for every step.** `StepContext.rules` (`workflows/person_rules.py`) answers for each
  call a step is about to make: tool, script and agent steps, in called tasks, parallel lanes, added
  steps, heals, the steps after a failed run, and a test (`TestWorkflow`). `conversation/step_rules.py`
  supplies it, in the order `approvals.py` uses: hooks, script policy, workspace rules.
- **Deny stops the step** and its error names the rule. The step isn't tried again or healed, and the
  run adds no steps for it. What the person saved for a failure still applies, under the same check. An
  agent step is refused the call and goes on, as in a conversation.
- **Ask waits for the person**, as an approval step does: the run becomes `needs_approval` and goes on
  with the answer. The answer counts for that call only, and also when the rule that asked has changed
  since. The rules are read again before the call runs.
  The task's setting, "Never ask" included, doesn't answer for them.
- **Where no one can be asked, the step stops and says so**: the steps after a failed run, a step's
  sub-agent, and an approved PDF insertion, whose one answer belongs to that edit. A test stops before
  the step, as it does before an approval (0029).
- **An agent step limited to a list is held to all it declares** (0028): every tool that opens a site,
  and every file or folder a call names. A step that declares no site asks before it opens one.
- **A path rule covers each file a call names**: the source and the destination of a move or a copy, a
  folder moved with its files, and where a tool saves its result. It compares the path as given and the
  file it leads to. An allow rule must cover them all.
- **A `forbidden` script rule covers every tool that runs a script.** An `allow` rule still covers
  RunPython and RunNode only.
- As in a conversation, a tool that only reads meets the hooks and a rule on reading (0106).

## Consequences
- A saved task can stop or wait where it ran through before: at a rule of its workspace, or at a site
  its agent step doesn't declare. The person adds the site to the step or changes the rule.
- A new tool argument that names a file goes into the lists in `permissions.py` and
  `workspace_permissions.py`.
