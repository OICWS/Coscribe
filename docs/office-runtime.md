# Recovering an Office job

[Decision 0077](decisions/0077-office-job-recovery.md) sets the target. Today only the
[single approved PDF insertion](decisions/0074-recovering-an-approved-pdf-insertion.md)
uses a durable answer. The single-file receipt (`SingleFileCommit`) is shared more widely: the
Excel, Word, PowerPoint and PDF tools and scoped scripts publish through it, and
their [verified edits](decisions/0084-verified-office-edits.md) return a receipt for the call
only. The scheduler stores the live question
and its checkpoint with the action. It records the answer in the same write that reopens
the run. Retry can repeat the continuation only at that checkpoint. A new question expires
the old answer. The client echoes `pdf_approval.pause_id` on the answer request. A refreshed
question requires that ID. An older pause without a binding needs a new run. The general job owner, new records and
delegated MCP operations described here are design work; the direct-mode MCP tools write only
outputs they create. See the [failure cases,
controls and rollout gates](office-runtime-validation.md) for what has been tested.

## Start with one visible result

A user approves adding a page between *cover* and *end* in a **copy** of a PDF.
The app closes after the copy appears, before the user sees the answer. On return
the user should see the exact file and page order that were verified, or a request
to inspect an uncertain result. Nothing should add a fourth page. The source stays
untouched. This example separates three questions.

| Question | Authority | Where to start in the current implementation |
|---|---|---|
| Which action can proceed now? | The runtime records the decision and checks current policy and the live attempt. | [Scheduled routes](../office-agent/src/coscribe/web/routes/scheduled.py), [run records](../office-agent/src/coscribe/tools/bookkeeping/scheduled_tasks.py), [PDF approval](../office-agent/src/coscribe/runtime_lg/approved_pdf.py) |
| What changed on disk? | The document service orders publication, then reconciles its receipt with the actual files. | [Approved insert](../office-agent/src/coscribe/tools/office/pdf/approved.py), [document contract in #1398](https://github.com/OICWS/Coscribe/pull/1398) |
| Was the promise met? | The runtime verifies each required result through a fresh engine read, then makes the verified revision available within scope. | [Delivery checks](../office-agent/src/coscribe/runtime_lg/delivery_check.py), [standalone PDF engine](../office-agent/packages/coscribe-pdf) |

A saved file, a successful step and a fulfilled job are distinct facts. The owner
records them separately. A failed delivery check cannot turn an already saved file
into a new instruction to write.

## One owner, replaceable executors

Keep the first owner in the Python application. It accepts commands from the UI, CLI,
scheduler and later a job adapter. Only this owner advances execution. Another process
can query it or present a read-only snapshot with its age. It cannot fail a running job
because a worker is absent from its own process table.

| Component | Owns | Excludes |
|---|---|---|
| Runtime | Durable admissions, occurrences, attempts, decisions, policy checks, resource accounting, supervision and result references | Office parsing, formatting, direct replacement |
| Document service | Bindings, snapshots, reservations, staging, publication, receipts, drafts and recovery across every participating workspace | Interpreting a model reply as consent or starting jobs |
| Python executor | Model calls, tools, workflow evaluation and optional private graph checkpoints | Granting itself access or renewing its own lease |
| Office engine | Parsing supplied inputs, preparing a candidate and checking content | App databases, ambient workspace, scheduling and transport |
| Client | Request keys, status cursor, presentation and local pending input | Advancing state on reconnect or inferring success from a closed stream |

Implement these as internal boundaries. One local transactional store can hold both
the runtime's authority rows and the document service's operation rows. Keep a single
document publisher per installation, including folders shared by two workspaces.
An OS-backed exclusive lock protects ownership across processes. Workers receive only
the inputs and private staging access needed for the action. Until a writer can be
confined to that boundary, keep its existing restrictions and disable automatic takeover
and replay of its effects. A generation check cannot stop an independent file handle.

## Identities and durable evidence

1. **Admission.** Store caller, workspace, request key and versioned request digest together
   with the job ID in one transaction. An exact repeat returns the same job after a fresh
   access check. A changed payload conflicts. A deliberate rerun uses a fresh key. For
   schedules, uniquely claim trigger ID, schedule revision and occurrence while advancing
   the cursor and recording the run. Reject a superseded schedule in that transaction.
   Use the scheduled instant in UTC or a stable source event ID. A wake or poll is a
   request to check for work, never proof that it is still due.
2. **Execution.** A job groups its runs and declared deliveries. Keep a run ID, original
   owner and executor version, parent, step path including call, lane and loop iteration,
   and monotonically increasing attempt generation. A retry preserves the logical run and
   completed effects. A reassignment changes the generation. A conversation is an
   optional reference. Closing it cannot delete pending decisions or evidence.
3. **Plan.** Persist the exact root and transitively called definitions, resolved inputs,
   validation requirements, tool and engine versions and scope at admission. Pin any
   additional input bytes and effective bindings when proposing the action. A wait for a
   future file freezes the selection rule first. Bind the file it actually finds before
   seeking approval. Keep the snapshot independent of the editable task's version limit.
4. **Action.** Use the [shared request and receipt](https://github.com/OICWS/Coscribe/pull/1398)
   from #1381. Give each logical effect a stable `operation_id` before dispatch. Include
   actor and scope, intent, task digest, bindings and generations, ordered read set including
   dependencies and expected absence, selection, inputs, required outputs and consent
   constraints in the versioned request digest. Bind the draft owner, ID, base and last
   input sequence. A copy has its own identity and a link to the source. Store the attempt
   separately so a retry can prove it is the same action.
5. **Encoding.** Schema-validate, expand defaults and hash a deterministic versioned
   representation. Reject unknown versions, duplicate keys and ambiguous values. Preserve
   array order and exact text. Hash the bytes parsed for each input. A location, mtime or
   thumbnail is insufficient. Reusing an operation ID with another digest conflicts even
   after a crash. A changed base, different selection or added output needs a new intent.
6. **Decision.** Persist a fresh pause ID, action digest, actor allowed to answer, run and
   step path, scope, expiry and policy constraints before showing the question. Accept one
   authenticated answer by atomically consuming that live pause and recording its outcome
   and continuation. A duplicate returns the recorded outcome for that pause or a conflict.
   It can never answer the next pause. A new question invalidates old authorization. A retry
   can consult a recorded yes for this unchanged operation without consuming it again.
   Check denial, expiry, revocation and active authority again before each effect.
7. **Result.** The document receipt holds request digest, expected before and after state
   for each resource, phase, claiming generation, validation evidence, resulting revision
   and outstanding derived work. Persist a scoped reference with the step and job. Keep
   private paths, inputs, candidate bytes and provider details out of general events.
   Retain evidence through the retry window and unresolved recovery. Expired keys cannot
   be accepted as fresh work. Withhold results and names if access is lost.

## From a request to a verified copy

The table describes product states. Existing API status strings have narrower meanings.
Each command compares the expected state and generation in the same transaction as its
transition. Store the event sequence there too. A lost acknowledgement triggers a read.

| State or transition | Owner and persisted proof | What the caller can do |
|---|---|---|
| Submitted → queued | Runtime commits the request key, job, run, owner and plan. | Repeat submission safely. A full queue returns explicit backpressure before accepting more work. |
| Queued → running | Runtime claims the run with one live generation, worker, lease and deadline. | Observe progress. Another poll cannot dispatch it. |
| Running → waiting | Runtime persists a pause for the exact PDF, insert, page position and absent destination. Release worker capacity. | Answer that question, decline or cancel. A disconnect leaves it waiting. |
| Waiting → authorized | Runtime records the consumed answer with the unchanged action. Resume only on current grants. | Read the outcome after a lost response. An old answer or changed target cannot release a new action. |
| Authorized → prepared | Engine reads the pinned source and insertion. Document service records a private validated three-page candidate and its digest. | With positive proof of no claim, an explicit retry can prepare the same request under current authority. |
| Stop wins before claim | Runtime revokes the attempt and descendants and records cancellation before any claim for that action. | No publication for this action. Retain the draft and list any prior effects. |
| Claim wins → publishing | Document service has the live reservations and records intent and expected outputs with the authority check below. | Wait for verification. A later Stop prevents further work and reports this write as pending. |
| Owner interrupted | Successor gains exclusive ownership, fences previous attempts, records a new generation and examines existing receipts before dispatch. | Retry means reconcile first. A timeout alone gives no permission to replace a file. |
| Recovered match → saved | Document service verifies all intended identities, digests and required checks and records the missing completion once. | Retrieve the recorded result. Repeated retries cannot insert another page. |
| Conflicting preconditions | Service records the changed binding, resource, input, selection or consent before claim. | Keep current bytes and pending edits. Inspect, then reapply against a new base or authorize another copy. |
| Claimed, outcome unknown | Service retains the intent, backups, candidate and live evidence. Freeze overlapping writes. | Inspect or explicitly repair. Absent, unchanged, mixed or unexpected bytes after claim cannot justify a blind retry. |
| Saved → checked | Runtime asks the engine to reopen the bound copy independently. Check *cover, new, end*, the preserved content, the source and all promised outputs. | A missing check or failed requirement remains visible. Retry verification or delivery separately. |
| Checked → delivered | Runtime records the verified revision and scoped retrieval reference. Track optional rendering or indexing separately. | Reconnect or retrieve after reauthorization. A missing reply does not repeat the write. A subsequent edit is shown separately. |

In this example, a worker exits after replacement in generation 1. Generation 2 first
compares the recorded digest with the copy and reopens it. If both checks pass it can
finish recording that effect and validate delivery. If a third party recreated a similar
PDF, the page count alone proves nothing. An old worker's completion, a second click on
Retry and a redelivered request cannot create another copy or overwrite a changed one.

## The point where Stop and publication meet

Reserve the full affected set through the document service, in deterministic order.
Re-resolve names, existing identities, required absences, parent paths and shared
dependencies after waiting. If the set changes, release it and restart validation.
Never hold reservations for a model, converter or user.

1. With the reservations held, the service checks the candidate and live inputs. In a
   short transaction, compare the live owner and generation, non-cancelled parent chain,
   lease, deadline, current policy and grant versions, approval, operation and prepared
   request. Persist the publication claim and exact intent together. Stop and takeover
   compare and update those same records. The transaction that commits first decides.
   Grant revocations participate in that ordering. Recheck external access at use.
2. On lost acknowledgement, read the operation before proceeding. No worker gets a
   reusable permission to publish later. Only the publisher can install the candidate.
   Keep the reservations across installation and verification, with no open database
   transaction during file I/O. Use recoverable prior versions and same-volume staging.
3. Persist the binding generation and complete receipt together. A lost update to the
   job projection can be replayed by receipt ID. Release readers only after verification
   or gate access to a group under repair. Preserve ambiguous evidence on disk.
   A verified no-op has its own outcome. Matching bytes alone never establish authorship.
4. A Stop after a claim records a request to stop later work. Account for all claimed
   effects, including children, before reporting the outcome. Surface saved, pending and
   unknown effects even on a failed or cancelled run. A completed receipt remains true
   about its revision if somebody subsequently changes the file.

For a remote send or submission, record the operation before dispatch and use provider
deduplication and a verifiable lookup when available. Without either, an interruption
after dispatch needs inspection. A browser, script or old tool with direct write access
can also leave unknown effects. Killing its process does not establish a clean rollback.
Never include an unresolved effect in a new automatic repair plan.

## Work that spans calls, lanes and clients

**What changes in [0035](decisions/0035-a-task-runs-another-and-keeps-its-versions.md).**
Keep version history, nested calls, depth and cycle checks and each called task's own
permission policy. For work resumed under an approval, retain its approved snapshot and
check current permissions throughout. Saving a later definition affects new runs. Never
silently substitute it at an existing question. An intentional upgrade shows the changed
root, called definitions, scope, inputs and effects. Reconcile completed operations first,
invalidate superseded pauses and obtain fresh decisions for changed actions. If the
original plan cannot be reconstructed, block that effect and offer explicit recovery.

- Keep [step failure policy](decisions/0032-a-step-says-what-happens-when-it-fails.md),
  waits and failure branches. Retry, skip and generated recovery steps must first account
  for earlier effects. Limit retries by attempt and deadline. Stop when the same difficulty
  recurs without new evidence. A failed check is never permission to expand scope.
  Track repeated failures in Code and sub-agent work under #1196.
- Each call, lane and delegated worker carries its own inputs, file observations, parent
  generation, scope, deadline and usage. Apply applicable caller limits and the called
  task's own grants together. A child cannot widen them. A read or edit by the child
  leaves the parent's pending base intact. Hand back versioned results for explicit use.
  Keep [lane isolation and pause ordering](decisions/0036-a-step-runs-several-lanes-at-the-same-time.md).
  Join all lanes and account for in-flight effects before completing a parent.
- Retain [0051](decisions/0051-a-workflow-steps-sub-agents-keep-its-rules-and-never-wait.md).
  A workflow sub-agent refuses a call requiring a person and reports it to its step.
  Its parent can request approval. Keep chat delegation separate. Code remains outside
  workflows. Give detached processes a recorded owner, limits, deadlines, cancellation
  and a way to inspect their effects. A handoff is an active task.
- Share admission capacity and accounting across roots and children. Bound queued work,
  active processes, memory, output bytes and time. Reserve before dispatch and reconcile
  actual usage, including retries, once per attempt and call. Keep 0043's automatic token
  threshold and continuation question. Account for concurrent reservations before the
  next call. Report uncertain usage and in-flight excess. A hard ceiling requires a
  provider-enforceable bound. An estimate cannot promise one.
- Separate checking for work from running it. Persist a due wake before enqueueing.
  A blocked call must leave other work and the control path serviceable. Budget and
  schedule fairly per caller. Start the oldest eligible work with capacity. Retain
  unanswered waits across shutdown without occupying execution slots.

| Client action | Target behavior |
|---|---|
| Close a panel, lose the socket or hide to tray | Detach the viewer. Keep pending input and decisions. A durable job continues subject to its policy. |
| Stop the chat turn | Stop this generation of interactive work and its owned children. Show any independently submitted job still running. |
| Cancel a job | Check caller scope and order cancellation with every active claim. Account for earlier results and any unfinished delivery. |
| Quit the app | Refuse new dispatch, ask workers to drain, persist outstanding work and shut down. After forced exit inspect effects on restart. No always-on service is assumed. |
| Reconnect from UI or CLI | Return a scoped snapshot plus its last sequence, then events after it. Deduplicate repeats. On a gap or expired cursor fetch a fresh snapshot. Never resubmit just because the reply was lost. |

The [desktop](../office-agent-desktop/src/main/index.ts) currently kills its sidecar on
quit. [WebSocket reconnect](../office-agent/frontend/src/lib/ws.ts) relies on resync.
Make the CLI wake check and [web scheduler](../office-agent/src/coscribe/web/scheduler.py)
clients of the same admission path. A status read must work without launching an executor.

## Two ways to use the capabilities

**Direct.** Under [0069](decisions/0069-office-engines-are-packages-the-app-and-plugins-share.md),
install an engine and optionally a plugin or MCP transport. The caller supplies explicit
input and output authority and owns any publication and recovery. No app, account, job
database or LangGraph is needed. A standalone engine can return ordinary files or checks.
Keep the existing PDF distribution work and the 0.2.0 release (#1275) independent. Over local
stdio the 0.2.0 tools write only outputs they create: a deck, an edited copy or a page.

**Delegated.** Start with read-only jobs. Through a separate adapter a scoped caller can
submit, inspect, follow, answer an authorized pause, cancel and retrieve. Bind the caller
and workspace at the host. Authorize every action and result, including after reconnect.
Use expiring, scoped references for input and export. Never pass the client's path straight
to the filesystem or expose unrelated jobs, secrets, connector sessions or model history.
Separate clients may share a job only through a deliberate grant. No write operation is
eligible until the host can prove the same cancellation, approval and receipt behavior.
Return portable files and a scoped report of performed, skipped and outstanding checks.

## Reduce dependence on LangGraph in stages

1. **Keep the existing owner for old runs.** Version stored state and the executor that
   understands it. A checkpoint is a private continuation. Read prior receipts in their own
   format. If the evidence is inadequate, retain history read-only, inspect any possible
   effects and start a reviewed replacement only on explicit instruction. Never treat an
   old yes, empty checkpoint or missing task as proof of new authority.
2. **Move queries first (complete).** Introduce application queries for transcripts, pauses, attachment
   references, tool outcomes and run status. Implement the existing checkpoint reader behind
   them. Compare old and new results on the same snapshots without invoking a tool. Retain
   the old read path until equivalent, including deletion and access changes.
   The first [scheduled run query](log/2026-12-15-run-state-query.md), `RunState`, reads
   the executor's checkpoint after a successful turn. Run controls read the owner's
   recorded status and pending question because the checkpoint can lag an accepted answer
   (decision 0077). The [transcript query](log/2026-12-15-transcript-query.md) reads
   stored and live snapshots through `CheckpointConversations`. Completed tool outcomes
   appear in replay order. The text-only view across conversations still excludes them.
   [Attachment references](log/2026-12-15-attachment-query.md) resolve against current
   grants. Replay withholds turns with inaccessible inputs, including their tool results.
   Run review requires its current owner and folders. Execution still owns the original snapshot.
3. **Move decisions next (scheduled agent, Agent and Code complete).** Extend the [agent runner boundary](../office-agent/src/coscribe/workflows/agent_step.py).
   Pass a versioned plan, step input, limits and attempt reference. Return proposals, pause
   requests, usage and typed outputs. Only the host accepts an answer or an effect. Keep
   model integrations, planning, Office logic and graph execution in Python. Move direct
   graph, message and checkpoint dependencies behind adapters one consumer at a time.
   [Scheduled agent steps](log/2026-12-15-scheduled-agent-contract.md) now use a v1 request.
   The host checks the attempt, call and output fields. The adapter resumes existing graph
   checkpoints under the original key and converts host decisions to graph commands.
   [Agent and Code](log/2026-12-15-delegate-attempts.md) identify a live attempt by its
   task ID. A shared host checks proposals and final reports, owns the task record and
   attributes stops. Only the graph adapter reads child checkpoints or resumes interruptions.
4. **Prove one independent path (fixed manual PDF checks complete).** In a clean environment with LangGraph absent, admit a
   fixed read, check and report job through the same owner. Reopen an existing PDF, check
   the requested pages and return a report. Match complete and interrupted results with
   the graph path on separate copies. Run old paused jobs with a compatible executor.
   [The PDF proof](log/2026-12-15-independent-pdf.md) admits only new manual runs of the
   exact saved page checks. The scheduled store, step functions, outcome handling and
   report are shared. Scheduled dispatch and existing paused jobs keep their graph executor.
5. **Choose a host last, in Python.** The paired Windows trial put a Rust owner in front of
   the same Python workers as isolated Python and missed every requirement for faster
   delivery, so the owner stays in Python ([decision 0079](decisions/0079-the-office-runtime-host-stays-in-python.md)).
   Only a measured, compute-heavy component with a stable interface may move to Rust, on its
   own evidence. Choose between the in-process and a separate Python owner after the
   [Windows gates](office-runtime-validation.md). Route new jobs once by persisted owner. Stop new admissions to roll back. Drain or
   reconcile existing work with its recorded owner and retain compatible readers.

### Delivery audit on 2026-12-15

[Main at 804df844](https://github.com/OICWS/Coscribe/tree/804df844) has **25 application files importing LangGraph directly**. Counting each tracked Python file under `office-agent/src/coscribe` once by its import statements gives conversation 10, workflows 9, runtime_lg 4, CLI 1 and web 1. The initial audit counted 26. This measures direct imports, not the number of jobs that can run independently.

| Stage | Shipped scope and evidence |
| --- | --- |
| 2 · Complete for the three queries | #1423 [scheduled status and pauses](../office-agent/tests/web/test_scheduled_run_query.py), #1429 [transcripts and tool results](../office-agent/tests/test_transcript_query.py), #1439 [attachment references, deletion and permissions](../office-agent/tests/test_attachment_query.py). Checkpoint reads remain behind the adapters. |
| 3 · Complete for the assigned callers | #1460 [scheduled agent step](../office-agent/tests/test_workflow_agent_step.py) and #1467 [sub-agents and Code](../office-agent/tests/test_subagent_tasks.py) separate host decisions from graph execution. Existing checkpoints retain their executor. |
| 4 · Complete for one path | #1469 [selected pages, interrupted check and missing page](../office-agent/tests/test_pdf_job.py) passed in the [clean job without LangGraph](https://github.com/OICWS/Coscribe/actions/runs/49553409851/job/152585238053). Only new manual runs of the fixed PDF checks qualify. |

### Interactive turns on 2026-12-16

Stage 3 now includes [interactive chat](../office-agent/src/coscribe/runtime_lg/interactive.py).
The bound plan keeps the model-call limit and compaction threshold. Each input or answer
has a run ID. Pauses retain their own interrupt IDs across reconnects. The conversation
still decides approvals, keeps pending arguments and displays the final segment.
The same import count is **22** (conversation 6, workflows 9, runtime_lg 5, CLI 1, web 1).
Chat still uses the existing graph and checkpoint format.

After the workflow and checkpoint moves, **six** application files import LangGraph, all in
`runtime_lg`. The [adapter](../office-agent/src/coscribe/runtime_lg/checkpoints.py) supplies
graph operations when the host loads it and opens the existing SQLite path for both entry points.
The workflow package retains routing and checkpoint interpretation. Hosts running graph workflows
load the adapter first. The fixed PDF job requires neither a graph driver nor a checkpoint.
[The import test](../office-agent/tests/test_graph_boundary.py) guards the boundary.

**Stage 5: the host language is settled.** The [Rust trial](log/2026-12-16-runtime-owner-trial.md) ended on 2026-12-16 ([decision 0079](decisions/0079-the-office-runtime-host-stays-in-python.md)): the owner stays in Python and no host rewrite is planned. Packaged Windows validation and rollback evidence still precede moving the product from the in-process owner to a separate Python owner. The next runtime work is #1488.

### Approved tool effects

The host supplies its private state directory to chat, workflow and delegated agents.
After approval, [dispatch](../office-agent/src/coscribe/runtime_lg/effects.py) consults
[the SQLite record](../office-agent/src/coscribe/runtime/effects.py) in `effects.sqlite`
for non-READ tools. The primary key hashes the conversation or job thread, tool call ID,
tool name and canonical JSON arguments. The database stores no raw arguments.
A separate thread column lets chat deletion remove its pending intents and completed replies.
Commit the intent before dispatch and the redacted tool reply after dispatch. No lock
spans the call. A replay returns the reply, or reports an uncertain outcome when only an
intent exists. This prevents a second dispatch but cannot prove a remote action succeeded.
The approved PDF and Doc panel commit paths run outside ToolNode. They keep their existing
document operation IDs and receipts under 0076 and 0077 without a second reservation.

### Scheduled read steps

Set `COSCRIBE_WORKFLOW_AGENT_EXECUTOR=python` to opt in on new scheduled attempts.
The default is `langgraph`. [The selector](../office-agent/src/coscribe/runtime_lg/python_step.py)
requires a nonempty bounded allowlist and no delegation or automatic review.
A scheduled read can return typed fields or a summary. For a summary, the workflow
keeps plain prose as the report without a second model call. An explicit stopped
verdict still fails the step. The usual extraction policy handles an incomplete verdict.
Only available, directly bound Read, Glob, Grep and FileInfo tools are advertised.
Permissions narrow execution without changing schemas. No deferred lookup, edit guards,
steering or compaction run on this surface. Steps needing those capabilities stay on
the existing executor. An unexpected tool outside this surface fails closed.

A graph checkpoint pins a graph attempt. A private atomic journal under
`workflow_agents` pins a Python attempt by hashed key. It saves the plan fingerprint,
messages, pending decisions and terminal reply. The ordered results identify the next
call. The runner checks authority again before dispatch and shares the existing tool
error, redaction and receipt middleware. Read calls have no side effects to reserve.
The outer workflow owns report acceptance and retries. Switching back to
`langgraph` affects new attempts only. Keep the Python runner installed until existing
attempts finish. Live parity and any default change remain separate decisions.
