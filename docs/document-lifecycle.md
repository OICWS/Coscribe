# Editing and saving a local document

[Decision 0076](decisions/0076-document-commits.md) records the direction agreed in
[#1381](https://github.com/OICWS/Coscribe/issues/1381). This is a migration contract.
Today only the narrow [approved PDF insertion](decisions/0074-recovering-an-approved-pdf-insertion.md)
has the recovery evidence described there. No application-wide receipt service exists yet.

Start with the user's edit. Two conversations read a cell containing 100. One prepares 120,
the other 90. Even with serialized writers both can succeed if they checked the version
before waiting for the lock. The second writer must compare **its own original read** inside
the final decision. If it loses, its draft still says 90 and the file still says 120.

## Where the boundary goes

Local files remain usable in Office. Format code interprets the user's edit, preserves
unrelated content, builds a candidate and verifies that the result can be reopened. The
application coordinates everything the change needs to read, create, replace or remove.

| Participant | Owns | Evidence it hands over |
| --- | --- | --- |
| Card, editor, tool or MCP host | Selection, user intent and private unsaved inputs | Snapshot, selected objects, draft ID and input sequence |
| Host or [runtime](https://github.com/OICWS/Coscribe/issues/1384) | Actor, scope, approvals, current attempt and Stop request | Stable operation ID, authorized request and revocable authority |
| Document layer | Bindings, reservations, final checks, publication and recovery | Receipt or explicit reason no result can be confirmed |
| Format or file adapter | Resources, transformation, fidelity and validation | Candidate bytes, required outputs, proofs and rebuildable outputs |
| Readers and projections | Reopen, refresh, undo UI and preview caches | Revision displayed and derived work still outstanding |

Keep application policies above the format engines. The app can put the shared protocol
beside its file tools, with callbacks for live authorization and persistence supplied by
higher layers. No import from tools into the agent runtime is necessary. A standalone engine
accepts explicit inputs and output targets. An MCP host must supply equivalent authority and
commit handling before advertising writes. Keep model-facing schemas and cached prompts
stable. Carry operation context out of band.

## Five paths converge

The reference for an operation is the **approved PDF insertion**. Extract its ordering of
intent, replace, verify and reconcile. Its task shape, run store and PDF checks stay with
their owners. The common unit is a change to a set of resources, even for one file.

| Existing path | Protection to keep | Next change |
| --- | --- | --- |
| [Doc block save](../office-agent/src/coscribe/tools/office/doc/files.py) | Compare file version and expected block text under the file lock, preserve untouched lines | Keep block checks in the adapter. Include required history and images in the change. A later history error must not invite a second edit. |
| [Generated Slides](../office-agent/src/coscribe/tools/office/pptx/engine/panel_revision.py) | Private build, recheck page set and metadata, back up changes, publish PPTX last | Use its multi-file preparation and reversal rules. Record the manifest, dependencies, backups and progress durably before replacements. Keep template refusals. |
| [Imported PPTX](../office-agent/src/coscribe/tools/office/pptx/engine/native_edit.py) | Complete package SHA-256, slide and shape IDs, locked final comparison and native validation | Preserve untouched package members. Publish through the one-file path and advance bounded undo only on confirmed success. |
| [Office tool draft #1356](https://github.com/OICWS/Coscribe/pull/1356) | Recheck a known XLSX or PPTX digest under the writer's reentrant lock | Treat as a partial safeguard. Bind reads per edit and actor. A workspace scan cannot refresh that evidence. Keep independent and delegated reads separate. |
| [Approved insert](../office-agent/src/coscribe/tools/office/pdf/approved.py) | Freeze inputs and task, persist expected output before replacement, verify bytes and page count before returning | Generalize evidence and reconciliation. The adapter supplies the page check. Continue to read the old receipt for that exact workflow. |

An incoming format extends the closest of these paths and records the differences in its
PR. Keep each existing protection until parity tests pass. Do not fork another receipt or
cancellation mechanism.

## What travels with an edit

| Evidence | Rule |
| --- | --- |
| Document and binding | An opaque ID follows a managed rename. A binding has a generation, canonical location and, where available, volume and file identity. Reuse after removal gets a new ID. A copy records its origin and receives a new ID. |
| Snapshot | Read authorized bytes once. Hash the bytes actually parsed. Include the binding generation, ordered resource manifest, required dependencies, content digests and expected absence. Detect changes during collection or retry the read. Modification time, preview fingerprints and filenames are hints only. |
| Selection | Use stable object IDs in their owning document and revision. An index, range or fallback selector is valid only on that exact revision. Preserve expected text or part identity where supported. |
| Draft | Key by owner, conversation or task, document, draft ID and base snapshot. Record pending inputs and attachment references in order. A child or a later read cannot advance a parent's pending draft. |
| Request | Bind one logical operation ID to a canonical, versioned digest of actor and scope, intent, target bindings, base, selections, inputs, required outputs and consent constraints. Include a task definition digest for scheduled work. Keep the attempt number separate. |
| Receipt | Persist the request digest, expected before/after state per resource, validation report, publication phase, resulting revision and pending derived work. Store private references in protected local state. Logs and model results carry only scoped summaries. |

A retry with the same ID and a different digest is a conflict. An identical retry checks
current access before disclosing results and reconciles first. Reapplying an edit to a
different base or saving a copy is a fresh operation with its own authority.

## From read to reopen

1. **Read.** Resolve the authorized binding and all required dependencies. Return a snapshot
   and supported operations. Opening or selecting does not convert or save. A read-only
   open must not create history beside the file.
2. **Prepare.** Freeze the draft sequence and classify the read, create, replace and delete
   sets, including parent directories and expected absence. Stage private candidates and
   verify required outputs. Recompute the request and ask again if the intended effect grows.
3. **Reserve.** Serialize conflicting resource sets in a global, deterministic order. Include
   source and destination names, existing file identities, directory descendants for moves
   and all shared resources. Re-resolve after waiting. If the set changes, release and restart
   validation. Do not wait for a model, converter or user while holding reservations.
4. **Decide.** Under those reservations, recheck effective permissions and consent, current
   attempt, bindings, versions, absence and candidate digests. Serialize Stop and the
   publication claim on one durable operation record. A winning Stop fences the worker.
   A winning claim durably records intent and expected outputs before the first replacement.
   A failed acknowledgement of that claim requires a state read before any action.
5. **Publish.** Keep recoverable prior versions. Install validated files from the same
   volume as each destination, update required references and verify the full result.
   Record the verified revision before releasing readers or acknowledging success. A claim
   alone proves no file was saved. On interruption, gate further writes on reconciliation.
6. **Reopen.** Reauthorize, read the current revision and compare it with the receipt.
   A later edit does not erase the original result. Invalidate affected views and projections.
   Acknowledge only the committed input sequence. Retain all later inputs and conflicts.
