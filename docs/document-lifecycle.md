# Editing and saving a local document

[Decision 0076](decisions/0076-document-commits.md) records the direction agreed in
[#1381](https://github.com/OICWS/Coscribe/issues/1381). This is a migration contract.
Today only the narrow [approved PDF insertion](decisions/0074-recovering-an-approved-pdf-insertion.md)
has the recovery evidence described there. No application-wide receipt service exists yet.
Interactive edits by the Excel, Word, PowerPoint and PDF tools, scoped scripts and the Slides
panel now verify their candidate and return a receipt for the call
([decision 0084](decisions/0084-verified-office-edits.md)); such a receipt does not authorize a
retry after a restart.

See the [entry point map](document-entry-points.md) for individual writers and their gaps.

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
higher layers. Tools never import the agent runtime. A standalone engine
accepts explicit inputs and output targets. An MCP host must supply equivalent authority and
commit handling before it replaces a person's file. `coscribe-mcp` 0.2.0 offers writes only over
local stdio, where the client that started it controls the folder, and only to outputs it
creates or rebuilt itself: `build_deck` refuses unrelated or edited output, `edit_deck` writes
a new copy and `build_dashboard` exports a new page. Keep model-facing schemas and cached prompts
stable. Carry operation context out of band.

## Five paths converge

The **approved PDF insertion** is the first caller of [SingleFileCommit](../office-agent/src/coscribe/tools/_document_commit.py).
The runtime supplies the operation ID, scheduled actor and authority to record a change.
The run still holds one private receipt. Its versioned request digest binds the approved
action, arguments and original files across attempts. The destination stays locked from
preparation through verification. After intent is recorded, a retry can only verify the
destination. A missing or different result requires inspection. The runtime recognizes
0074 records by their original operation and action before adding the new fields on a
successful write.

**Doc block save** uses the same publication path. The adapter compares the editor version with
the captured digest under lock before preparing a candidate. It checks the original
block text, plans the history snapshots and index, and binds existing pictures as
read dependencies. The document layer installs and checks history while holding the body
and history locks. It reverses those writes on an ordinary failure before body replacement.
Picture uploads take the document lock through publication. The versions folder holds
the latest intent and its digests in a file named `.block-save.json`. The editor still uses
its version and conflict draft. On reopen the [recovery checks](../office-agent/tests/web/test_doc_commit.py)
cover an interrupted body and picture edit, a full disk and failed history rollback.

| Existing path | Protection to keep | Next change |
| --- | --- | --- |
| [Doc block save](../office-agent/src/coscribe/tools/office/doc/files.py) | Compare file version and expected block text under the file lock, preserve untouched lines | Preserve grouped recovery when adding new writers. Keep the version checks and draft on conflict. |
| [Generated Slides](../office-agent/src/coscribe/tools/office/pptx/engine/panel_revision.py) | Check the recorded package under lock before compiling, build privately, recheck page set and metadata, back up changes, publish PPTX last | Use its multi-file preparation and reversal rules. Record the manifest, dependencies, backups and progress durably before replacements. Keep [template artwork](log/2026-12-16-template-card.md) read-only and refuse changed bindings. |
| [Imported PPTX](../office-agent/src/coscribe/tools/office/pptx/engine/native_edit.py) | Complete package SHA-256, slide and shape IDs, locked final comparison and native validation; object edits verified with a receipt (0084, #1688) | Preserve untouched package members. Publish through the one-file path (it still uses an atomic replacement with a revision recheck) and advance bounded undo only on confirmed success. |
| [Office tool checks #1356](https://github.com/OICWS/Coscribe/pull/1356) | Recheck a known XLSX or PPTX digest under the writer's reentrant lock | Treat as a partial safeguard. Bind reads per edit and actor. A workspace scan cannot refresh that evidence. Keep independent and delegated reads separate. |
| [Verified Office edits](decisions/0084-verified-office-edits.md) | Excel, Word, PowerPoint and PDF tools and scoped RunPython and RunNode stage a private candidate, compare fields with the original and publish through `SingleFileCommit` | Keep the comparison in the format engines. A receipt lasts for the call; a durable host must bind receipts to retries before one may repeat an edit. |
| [Approved insert](../office-agent/src/coscribe/tools/office/pdf/approved.py) | Freeze inputs and task, persist expected output before replacement, verify bytes and page count before returning | Keep page checks in the adapter and preserve 0074 records for that exact workflow. |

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

## Concurrency and recovery

The publication claim answers whether Stop can still prevent a change. The verified
receipt answers whether the full edit reached disk. Keep those decisions separate.

```mermaid
stateDiagram-v2
    [*] --> Prepared
    Prepared --> Stopped: Stop wins
    Prepared --> Conflict: Stale input or changed permission
    Prepared --> Claimed: Current attempt records intent
    Claimed --> Verified: Required results match
    Claimed --> Inspect: Interrupted or uncertain
    Inspect --> Verified: Reconciliation confirms all effects
    Inspect --> Recovery: Evidence missing or conflicting
    Verified --> Saved
    Verified --> SavedWithPendingPreview
```

The [thread lock](../office-agent/src/coscribe/tools/_file_locks.py) is process-local.
[Commit reservations](../office-agent/src/coscribe/tools/_document_commit.py) also claim the
resolved, case-normalized name with a Windows named mutex. Doc block saves take it before
history recovery. This covers case variants, existing short names and junctions. It does
not unify hard links or coordinate applications that skip the reservation.
The first implementation may have a single
publisher per participating local installation. Require an exclusive OS-backed ownership
check before accepting writes. A second instance must route through that owner or stay
read-only. A timeout alone cannot fence a paused owner. Recovery acquires the same exclusion
and completes before another writer can claim an overlapping resource.

In that domain, one document service orders operations from **all** workspaces, including
an allowed folder shared by two workspaces. Reserve both resolved namespace slots and
existing file identities. Account for case rules, links, missing destinations and parent
directory moves. Reject ambiguous aliasing or a changed binding. Check each actor's access
separately. A reservation confers no permission. Never keep a database transaction open
while waiting for filesystem locks. Acquire the ordered resources first, then use a short
conditional state change. Stop competes on the operation record without taking file locks.

A single replacement can expose complete bytes at one name. Several replacements, the
registry and the operation record cannot be made atomic by a rename. Persist prior digests,
owned backup and stage locations, intended names, installation order and expected digests.
Exclude participating readers while files are mixed. After a crash, fence the set until
verified or repaired. Publish the binding generation and complete receipt together in
the local state transaction. Runtime checkpoints refer to that receipt by ID. Refresh notifications can be replayed from that revision.
A temporary file's presence alone proves nothing.

The authorized caller can query an operation by ID without starting a worker. Return
its phase, the confirmed revision if any, the outstanding work and whether it is safe to
continue. A verified no-op gets its own recorded outcome before a claim. Matching bytes
alone cannot establish authorship, authorize cleanup or certify a deletion. When the
before and after states are indistinguishable and the effect matters, require inspection.

| Durable evidence and observation | Return and permitted next action |
| --- | --- |
| Missing access, refusal, validation failure or Stop won before the claim | No publication. Keep the draft subject to access policy. A revoked caller learns no file details. |
| Binding, selection, resource or consent changed before the claim | Conflict. Show the authorized current version and preserve the original draft. Reapply explicitly. |
| Prepared, provably no claim, same request | Check the live attempt and all inputs again. Resume that operation only if its authority still holds. |
| Claim or replacement in progress | Pending. A late Stop can cancel later work. It cannot certify that this save was cancelled. |
| Recovered intent, every required result present and verified | Record the missing completion once. Return the recorded result without executing the edit again. Require the exact intended identities, digests and format checks. |
| Claim with absent, unchanged, mixed or unexpected results | Recovery required. Compare each resource with both recorded states. Never infer that the worker did nothing from an old digest alone. Retain the candidate and all unmatched bytes. |
| Verified completion, optional rendering or indexing failed | Saved with derived work pending. Retry only the projection on that revision. Discard its result if superseded. |
| Verified completion, current bytes differ on reopen | Report the historical save and the newer or unknown state separately. Never replay the old operation or restore its backup automatically. |

Restoration and finishing a partial update require exclusive ownership, positive evidence
of which writes belong to this operation, matching live versions and current permission
for every action. An ambiguous member stops automatic repair of the group. Offer inspection,
an authorized copy or a new operation after review. Deletion without a provable tombstone
needs inspection too. Retain the operation ID and final status for the entire retry window. An expired or
unrecognized retry cannot silently become a new save.

Office, sync, scripts, older clients and other installations may ignore these reservations.
Recheck at the last possible moment. When there is uncertainty about an outside edit,
retain a private candidate and request a distinct destination that will not overwrite a file.
A last check cannot close the race with a nonparticipant.
Do not promise uninterrupted visibility to outside readers or durability through power
loss, disk corruption or an untested network filesystem.

## Four examples

1. **Competing saves.** A and B read version 7. A saves 120 while B waits. B locks the
   same binding, sees version 8 and returns a conflict with 90 still in B's draft. A
   refresh in the process, a child read and an overwrite flag cannot change B's base.
2. **Rename with images.** Reserve both names, parent slots, the Doc folder, image references,
   comments, history and registry row. Verify destinations or their absence. Stage rewritten
   references and reopen them under their final layout. On a cross-volume move verify the
   destination copy before retiring the source. Never unlink the previous destination as
   preparation. A failed cleanup stays visible until reconciled. The same ID follows the
   move only when the complete binding commits. Recreating the old name allocates a new ID.
3. **Paste then switch pages.** Capture document, revision, slide ID or versioned position,
   draft sequence and editor instance before the upload. A delayed response belongs only
   to that draft. Keep its asset private until a verified slide update references it. A
   switch never retargets the paste. A concurrent reorder, deletion or undo invalidates the
   selection. Recover the paste for reapplication. Refresh only views of the saved revision.
4. **Stop during a scheduled save.** The runtime binds approval to the task, run, step,
   inputs and scope. Stop before the durable claim wins even if conversion finishes later.
   After the claim the caller sees pending until reconciliation. Kill the worker immediately
   after the PDF replacement and lose the reply. The next attempt compares the recorded
   digest, page count and binding before confirming completion. It never inserts again on
   uncertainty. Decision 0074 remains limited to its one approved workflow shape.

## Drafts, access and storage

For an inline `WriteCells` revision conflict the local API retains a private draft with the
original SHA-256. After restart, POST `/api/threads/{thread_id}/cell-drafts/review` with
query parameter `path` to see the current workbook, its `version` and the proposed blocks.
To accept a specific draft, POST `/api/threads/{thread_id}/cell-drafts/{id}/apply` with
`path` and that `version`. Both operations require current write access. A 409 requires
a fresh review. Reading alone never writes the workbook. A CSV reference requires separate
review of its source and cannot be replayed here.


The [Doc editor](log/2026-12-15-doc-recovery-drafts.md) retains pending block edits in
private application state, keyed by thread, scoped path and editor. The original
version gates explicit application. A newer file leaves the changes available for copying.

A critical draft contains acknowledged local input or attachments that cannot be rebuilt
from a verified save. When acknowledging local protection, persist the base, input sequence,
pending operations and referenced assets first. Distinguish that acknowledgement from
**saved to the document**. Keep the queue outside the panel. On close, detach the view,
retain the pending write and flush only within the original authority. A reconnect
revalidates every visible binding, even without a new chat event. Responses must match
the open instance, draft, sequence and revision before replacing anything on screen.

Use private application state with the same access restrictions as the source. Never
publish a recovery draft into a shared workspace just to make it durable. Separate
conversations, delegated tasks and scheduled runs. On revocation stop publishing and
withhold previews, filenames and draft contents until access is restored. A receipt is
evidence, never an access grant. Keep required recovery data separate from caches.
Under quota pressure reclaim regenerable previews first, then unreferenced staging
data from terminal operations. If a durable write cannot be made, keep the visible draft,
warn before closing and offer an authorized export. Do not silently evict pending work.
Expire completed drafts only after the retention window and all references are gone.
Explicit discard removes the owner's private data once recovery no longer needs it.
Test quota, expiry, discard, revocation and restart before enabling durable acknowledgement.

## Compatibility and rollback

1. **Inventory without rewriting.** Read current paths, registry rows, aliases, side folders,
   upload origins, page manifests, version histories and pending drafts. Back up the old
   index. Decode old receipts with their own version. No bulk rewrite on open.
2. **Allocate bindings lazily.** Preserve a unique existing ID as a legacy alias. An
   ambiguous ID, missing owner or path claimed by several rows enters read-only review.
   Keep the rows and original files separate. Never merge by hash, reuse an old folder's
   grant or let a stale link choose a new document. Explicitly relink after inspection.
3. **Carry history forward.** Associate existing snapshots, notes and assets with verified
   bindings. Preserve relative references or rewrite and test them on a staged copy.
   Preserve legacy restore points. Import a draft only with a verified owner and base.
   Otherwise offer private recovery and a comparison. Unsaved data that a previous client
   never stored cannot be recovered retrospectively.
4. **Compare before switching.** Compute the new decision alongside the old reader without
   publishing twice. Investigate disagreements and activate one writer for a resource set
   at a time. If an older client cannot present a required base, offer read-only access
   or a fresh copy. Do not silently substitute the current revision.
5. **Roll back safely.** Stop new claims, drain or reconcile outstanding intents and retain
   backups, drafts, tombstones and receipts. Revert routing only for a format whose current
   state the older writer can read without bypassing a live reservation or losing history.
   Otherwise keep that set read-only. Rebuild indexes from verified bindings. Never restore
   an old index over newer documents or replay a write to repair bookkeeping.

## Why this design

| Option | Cost at save and recovery | Portability and scope |
| --- | --- | --- |
| Keep independent guards | Smallest local change. Every adapter must solve conflicts, crashes and cross-format moves separately. A job cannot interpret mixed outcomes. | Preserves native files but misses operations spanning tools, panels and jobs. |
| Make a central store authoritative | Simplifies transactions inside the store. Adds import, export, synchronization and recovery when the outside copy changes. | Direct Office edits need reconciliation with another authoritative copy. A poor fit for local folders and independent engines. |
| Share the commit protocol over local files | Hashing, staging and durable evidence add I/O. Ordered reservations and repair rules limit partial updates. | Keeps direct file access and independent format engines. Cannot impose a transaction on other programs. |

## Staged delivery

Use the [entry point map and reproduction checks](document-entry-points.md) to choose tests.
The component owners below describe responsibilities in the code; who does the work is set by
the roles in `docs/workflow.md`. Review and merge follow
[the repository workflow](coordination.md#merging). Design acceptance delivers no writer migration.

| Order and owner | Deliverable | Evidence before expansion |
| --- | --- | --- |
| 1. File and Office tools, conversation registry | Keep [#1264](https://github.com/OICWS/Coscribe/issues/1264) for private drafts and shared sessions. Repair [#1356](https://github.com/OICWS/Coscribe/pull/1356) as the first guarded XLSX and PPTX writers. Independently address fresh IDs, failed moves and stale selections. | Compare both interleavings. Race Python and Node scans with a second writer before, during and after. Test real outputs inside and outside the workspace within grants. Exercise ID reuse, same-volume, cross-volume and locked moves, reordered PDF and PPTX. |
| 2. Document and runtime adapters | Extract the single-file receipt boundary from [#1385](https://github.com/OICWS/Coscribe/issues/1385) with [#1384](https://github.com/OICWS/Coscribe/issues/1384). Keep approval and task decisions with the runtime. | Reopen old receipts. Stop before and after the claim. Kill the worker at each persistence and replacement boundary. Deny a changed grant, reused ID with different input and late attempt. |
| 3. File, Doc and Slides adapters | [File moves and editor renames](log/2026-12-15-document-moves.md) reserve the group. Reopen interrupted Doc renames and history writes using the recorded intent. Bring callers from tools, editors and workflows under the same reservation. Keep [#1359](https://github.com/OICWS/Coscribe/issues/1359) responsible for slide fidelity. | Test aliasing, two processes, overlapping workspaces, disk full, rollback failure, external changes during repair, undo, template rebuild, native edits and asset-bearing moves. Verify unrelated bytes. |
| 4. Editors, remaining writers and package hosts | Retain private drafts and migrate design, dashboard, cleanup, conversion and other routes. Use [#1261](https://github.com/OICWS/Coscribe/issues/1261) for MCP and [#1275](https://github.com/OICWS/Coscribe/issues/1275) for the 0.2.0 packages ([#1280](https://github.com/OICWS/Coscribe/issues/1280) split the presentation engine). | Race paste with switching, close, loss of acknowledgement, out-of-order replies and restart. Revoke access to companions. Check standalone installations and reject replacing a person's file without a participating host. |

For every stage compare the previous and candidate versions on identical synthetic files.
Record cold open, edit to visible, peak memory, storage growth and recovery time separately
from model, render and converter time. On Windows include sharing violations, independent
Office reopen without repair and representative large documents. Keep the previous path
until parity and rollback have been demonstrated. Record untested limits in the delivery PR.

### Delivery evidence on 2026-12-17

On [main at dc8faa7d](https://github.com/OICWS/Coscribe/tree/dc8faa7d) the four original
reproductions and the four checks requested after [#1503](https://github.com/OICWS/Coscribe/pull/1503) have regression coverage.
The maintainer's Windows Office check passed on 2026-12-22. #1381 lists what is left.

| Stage | Merged evidence | Limit of that evidence |
| --- | --- | --- |
| 1 · Initial writers | [Revision races](../office-agent/tests/test_office_revision_checks.py) cover competing Office edits (#1356), confirmed script outputs ([#1459](https://github.com/OICWS/Coscribe/pull/1459)), external changes ([#1445](https://github.com/OICWS/Coscribe/pull/1445)) and Word review ([#1465](https://github.com/OICWS/Coscribe/pull/1465)). [#1413](https://github.com/OICWS/Coscribe/pull/1413), [#1404](https://github.com/OICWS/Coscribe/pull/1404) and [#1426](https://github.com/OICWS/Coscribe/pull/1426) cover identity reuse, failed moves and stale selections. | The [Windows tests](../office-agent/tests/test_windows_real.py) cover a locked cross-volume target ([#1481](https://github.com/OICWS/Coscribe/pull/1481)) and process exit after publication ([#1512](https://github.com/OICWS/Coscribe/pull/1512)). The second case retains two complete Docs. The next Glob of the destination reports the interrupted move. Only an empty matching stage can be removed, under the parent reservation and with deletion rights. |
| 2 · Approved PDF insertion | [#1411](https://github.com/OICWS/Coscribe/pull/1411) and [#1412](https://github.com/OICWS/Coscribe/pull/1412) cover [old receipts and changed authority](../office-agent/tests/test_approved_pdf.py), [stop and retry](../office-agent/tests/web/test_scheduled_pdf.py) and [worker death around replacement](../office-agent/tests/web/test_pdf_commit_recovery.py). | Complete for one approved insertion. Other scheduled writers need their own recovery evidence. |
| 3 · Grouped publication | [#1418](https://github.com/OICWS/Coscribe/pull/1418), [#1464](https://github.com/OICWS/Coscribe/pull/1464) and [#1480](https://github.com/OICWS/Coscribe/pull/1480) cover [Doc body, images and history](../office-agent/tests/web/test_doc_commit.py), including failed rollback. [#1426](https://github.com/OICWS/Coscribe/pull/1426) and [#1479](https://github.com/OICWS/Coscribe/pull/1479) cover [registry rollback and rename recovery](../office-agent/tests/test_move_registry.py). [#1427](https://github.com/OICWS/Coscribe/pull/1427) covers [Slides recovery](../office-agent/tests/test_slide_recovery.py). [#1455](https://github.com/OICWS/Coscribe/pull/1455) reserves copy and trash. [#1509](https://github.com/OICWS/Coscribe/pull/1509) restores [partly recycled groups](../office-agent/tests/test_trash_recovery.py). | [#1487](https://github.com/OICWS/Coscribe/pull/1487) covers cooperating processes using [symlinks](../office-agent/tests/test_doc_files.py) and [Windows aliases](../office-agent/tests/test_windows_real.py). Trash recovery scans registered folders and preserves newer names. |
| 4 · Drafts and hosts | [#1431](https://github.com/OICWS/Coscribe/pull/1431) and [#1462](https://github.com/OICWS/Coscribe/pull/1462) cover [Doc drafts](../office-agent/tests/web/test_doc.py), [#1442](https://github.com/OICWS/Coscribe/pull/1442) and [#1493](https://github.com/OICWS/Coscribe/pull/1493) cover Slides [restart](../office-agent/tests/web/test_slide_drafts.py) and reorder, [#1435](https://github.com/OICWS/Coscribe/pull/1435) binds pictures to a page and [#1463](https://github.com/OICWS/Coscribe/pull/1463) covers [reapplying refused cells](../office-agent/tests/web/test_cell_drafts.py). [#1434](https://github.com/OICWS/Coscribe/pull/1434) migrates four routes, [#1471](https://github.com/OICWS/Coscribe/pull/1471) protects [state records](../office-agent/tests/test_atomic_app_state.py) and [#1491](https://github.com/OICWS/Coscribe/pull/1491) verifies [revocation in two chats](../office-agent/tests/web/test_thread_folders.py). | [#1508](https://github.com/OICWS/Coscribe/pull/1508) pairs a board edit with undo. [#1511](https://github.com/OICWS/Coscribe/pull/1511) checks dashboard bytes again before replacement. See [writer limits](document-entry-points.md#remaining-writers-after-the-four-route-families-in-1381). [#1456](https://github.com/OICWS/Coscribe/pull/1456) covers installation and [#1466](https://github.com/OICWS/Coscribe/pull/1466) covers [local MCP deck exclusion](../office-agent/tests/test_local_deck_publish.py) for that writer only. |

The maintainer opened a large file edited and saved in Coscribe, and a file recovered after
an interrupted save, in desktop Office on Windows. Neither asked for a repair and the content
was right. Cold open, time to visible edit, peak memory, storage growth and recovery time were
not recorded. The Windows filesystem tests above exercise locks and process exit without
launching Office.
