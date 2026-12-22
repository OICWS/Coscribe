# Which writes need to join the document protocol?

Use this map with the [commit and recovery rules](document-lifecycle.md). It distinguishes
the code at [df52a6d5](https://github.com/OICWS/Coscribe/commit/df52a6d5defe5f99a32c22f2fae0b4392b70b1da)
from the changes required of each adapter. A shared lock or a successful preview alone
does not satisfy the contract.

## How to read the map

The edit owner in column two keeps the private draft and its original snapshot. Column
three identifies today's last write or a gap. The last column specifies what the common
publication decision must cover. For **every controlled write** reauthorize reads, writes
and removals individually, including temporary and companion locations. Compare the
complete read set and exact selection. Reserve absence for a new name. Recheck after
waiting. A stale selection or changed grant stops the edit and retains the draft.

Stop can prevent any publication until the recorded claim. A claimed operation returns
pending, verified or recovery required. A one-file save verifies the binding and reopened
contents. A group save must verify all required members before acknowledging any. A read
or a derived cache has no authority to save a source. An external writer has no such
Stop or receipt guarantee. Apply the [failure table](document-lifecycle.md#concurrency-and-recovery)
even when the current route has no Stop button.

## Editors and file routes

| Entry | Source and owner | Current boundary or gap | Required check and recovery |
| --- | --- | --- | --- |
| [Doc open, block save and restore](../office-agent/src/coscribe/web/routes/doc.py) | Markdown, [editor](../office-agent/frontend/src/components/doc/useDocSave.ts) | GET can record a version. Block save checks the picture set and installs required history before replacing the body. An interrupted save retains the prior index until verification. Reopen checks the original body and attempted index before restoring history. Closing tries to flush. | A read-only folder gets no sidecar write. Check version, original blocks and selected restore entry. Preserve later keystrokes on a lost reply. |
| [Doc images](../office-agent/src/coscribe/tools/office/doc/assets.py), [comments](../office-agent/src/coscribe/tools/office/doc/comments.py) and export | Editor or reviewer, image bytes, anchors and text | Upload and references are separate. Export reads the document into another format. | Resolve references in the final layout. Authorize the side folder, keep pending images with the draft and reject stale comment anchors. A downloaded export is a separate result. |
| [Generated slide](../office-agent/src/coscribe/tools/office/pptx/engine/view_edit.py) and [edit UI](../office-agent/frontend/src/lib/slideEditing.ts) | Editor, SVG or Section, ordered pages, assets and manifest | Source saves check a page hash and stage a build. Upload writes an asset before the source references it. | Capture deck revision, page identity and draft before upload. Convert only on a safe first save. Preserve unsupported objects or refuse. Verify source, assets and required PPTX together. |
| [Arrange](../office-agent/src/coscribe/tools/office/pptx/engine/view_arrange.py), [history](../office-agent/src/coscribe/tools/office/pptx/engine/view_history.py) and [comments](../office-agent/src/coscribe/tools/office/pptx/engine/view_comments.py) | Editor or reviewer, ordered IDs, page files, notes and snapshots | Arrange checks the observed order. Template edits preserve inherited artwork and require the verified binding. | Bind insert, duplicate, delete, reorder, undo, redo, discard and comment changes to their observed order and version. Retain all referenced assets and prior history until group verification. |
| [Imported slide](../office-agent/src/coscribe/tools/office/pptx/engine/native_edit.py) | Native editor, package bytes and selection | SHA-256 and slide/object IDs under the deck lock. Undo is bounded and in memory. | Check capability, current access and complete package before replacement. Verify edited parts, relationships and untouched members. No conversion by merely entering edit mode. Keep unknown content read-only. |
| [Deck reads and exports](../office-agent/src/coscribe/web/routes/slides.py) | Viewer, published source or native package | Renders and download responses have different lifetimes from edits. | A renderer receives an authorized snapshot. Tag every response with that revision, disregard late responses, retry an optional preview only. A promised export must reopen. |
| [Artifact menu](../office-agent/src/coscribe/web/routes/artifacts.py) and [registry](../office-agent/src/coscribe/conversation/artifacts.py) | Requester, document binding and owning folders | Discovery, open and show can register or expose a file. IDs are derived from location on adoption. On reopen a private intent reconciles registered Doc renames within one directory. The registered name selects the complete group. Changed bytes or identities leave the evidence for review. | Reauthorize the exact current binding before discovery or opening. Reconcile registration without adopting an unrelated path reuse. Block ambiguous ID removal. |
| [Rename, duplicate and trash](../office-agent/src/coscribe/conversation/artifact_files.py) | Requester, source and destination, deck pages, Doc folder, canvas or dashboard data | Rename, duplicate and trash reserve the source and owned companions. Duplicate claims the destination. A failed recycle restores missing items from a private copy. | Reserve both trees and registry. Distinguish an independent work from a byte copy. Verify owned references and keep shared inputs intact. A Doc duplicate retains pictures with fresh review history. Report each unresolved removal. |
| [Canvas placement](../office-agent/src/coscribe/conversation/design_canvas.py), [element edit, undo, redo and export](../office-agent/src/coscribe/web/routes/design.py) | Designer, canvas JSON, board HTML, shared parts and variables | Migrated. Layout compares the JSON digest. Element edits check the served page with shared parts. Undo and redo check the history revision and target. All reserve and atomically replace the file. Export returns bytes only. | Obtain write access for every changed page or shared part. Check selected element and base, stage layout and content as a group. Keep undo consistent and rebuild covers separately. |
| [Design systems](../office-agent/src/coscribe/tools/design_systems.py) and [settings](../office-agent/src/coscribe/web/routes/settings/design_systems.py) | Library owner, definitions and asset files | Store replacement, asset creation and unlink are separate. Decks can refer to the same system. | Require library authority separately from workspace access. Version the definition and asset set, reserve duplicate names, retain referenced assets and invalidate only affected builds. |
| [Dashboard](../office-agent/packages/coscribe-dashboard/README.md) | Author, HTML and owned datasets | Migrated. Dashboard GET only renders. Write, Edit and MultiEdit use their session revisions and reserve HTML and files under .dashboard for atomic replacement, checking the revision again just before the replacement ([test](../office-agent/tests/test_dashboard_stale_write.py)). | Include referenced versions when building. Copy or remove only owned data. Recheck permission for each shared dataset without rewriting it. |
| [Upload and attachment views](../office-agent/src/coscribe/web/routes/files.py) | Uploader or viewer, original and conversation upload | An upload is staged and published only under a free name. DOCX, sheet and PDF views can generate temporary data. | Claim new names exclusively, check the selected workspace at publication and link an upload to its consumer. Preview, download and open leave input bytes intact. Expire only proven temporary data. |
| [Conversation cleanup](../office-agent/src/coscribe/conversation/chat_files.py) | Person confirming removal, tracked locations and origins | Migrated. The dialog binds the candidate paths and content. Cleanup reserves the list and checks delete grants and the digest again before recycling. OS failures can still leave individual files. | Require proven ownership, current identity, unchanged revision, removal rights and no surviving reference. Reconcile partial results. A scan alone never authorizes disposal. |

## Tools and background callers

| Entry | Source and owner | Current boundary or gap | Required check and recovery |
| --- | --- | --- | --- |
| [Read and dispatch](../office-agent/src/coscribe/tools/_read_every_format.py), [text and Word edits](../office-agent/src/coscribe/tools/_edit_every_format.py) | Calling edit, text or native file and selected ranges | File tools remember some reads. [Middleware](../office-agent/src/coscribe/runtime_lg/edit_guard.py) checks before invoking a tool and can refresh after scripts. | Record the snapshot actually parsed, keep each branch's original base and recheck in the writer. A search hit or preview cannot authorize a write. |
| [Write, copy, move and delete](../office-agent/src/coscribe/tools/files.py) | Caller, byte stream or selected work and both bindings | Text and copies are staged and published whole, after a last check that the file still holds the bytes the conversation read. A copy also checks that its source did not change ([tests](../office-agent/tests/test_failed_writes.py)). Cross-volume Doc moves publish the target before retiring the source. Delete uses the Recycle Bin. | Choose byte copy versus complete work explicitly. Reserve both namespaces and require removal rights on affected existing files. Stage and verify the replacement before retiring the original. Record removal independently if trash is non-atomic. |
| [ConvertFile](../office-agent/src/coscribe/tools/convert.py) | Caller, input snapshot and requested export | Migrated. The private conversion rechecks its source under a source and output reservation. Windows rename and Linux hard link still refuse collisions. | Preserve the no-clobber rule. Verify source binding, destination absence, output format and readability. Recover an existing result by receipt only. |
| [Word](../office-agent/src/coscribe/tools/office/docx/toolkit.py) | Calling edit, DOCX and selected paragraphs, resources and comments | Every edit stages the package, compares it with the request and publishes through SingleFileCommit ([0084](decisions/0084-verified-office-edits.md)). | Complete text, review, embedded files, Word gallery operations and schema checks on the candidate. A requested comment is required. A thumbnail may wait. Verify unrelated parts and reopen. |
| [Excel](../office-agent/src/coscribe/tools/office/xlsx/build.py) and [recalculate](../office-agent/src/coscribe/tools/office/xlsx/toolkit.py) | Calling edit, workbook, selected ranges and input blocks | Existing XLSX edits stage calculations and layout, compare fields, then publish through SingleFileCommit (0084). An existing XLSM is staged but gets no comparison, revision check or receipt. Feature loss may divert to an exclusively created copy. | Keep the original's revision unchanged on diversion. A durable host must bind receipts to retries. |
| [BuildPresentation](../office-agent/src/coscribe/tools/office/pptx/engine/tool.py) and [build](../office-agent/src/coscribe/tools/office/pptx/engine/build.py) | Author, managed page tree, template, assets and requested export | Output lock and build manifest. Slide hashes can miss a package size change. | Include the entire prior export and every required source in the comparison. Preserve a separately changed PPTX. Validate masters, size, order, relationships and export before group publication. |
| [PowerPoint tools](../office-agent/src/coscribe/tools/office/pptx/tool_wrappers.py) | Calling edit, native package, objects, media and template inputs | Every edit of an existing package stages it, compares it with the request and publishes through SingleFileCommit (0084). [Template extraction](../office-agent/src/coscribe/tools/office/pptx/template_tools.py) saves its PPTX and YAML together or keeps the earlier template. | Distinguish inputs from actual targets. Respect managed ownership, compare template and target, authorize extracted resources separately. Reopen and verify affected objects, untouched members, notes and media before success. |
| [PDF write and edit](../office-agent/src/coscribe/tools/office/pdf/toolkit.py) | Caller, report input or package, source pages, inserted files and destination | Edits and whole-file writes bind the source, inserted files and destination, compare the staged file and publish through SingleFileCommit. | Version every selected source including insertion inputs. A page index requires its exact version. Stage report builds too. Validate page count, intended order and content. |
| [Approved insertion](../office-agent/src/coscribe/runtime_lg/approved_pdf.py) | Scheduled run and step, approval, definition, files and insert | [0074](decisions/0074-recovering-an-approved-pdf-insertion.md) checks one literal insertion with durable evidence. Ordinary edits lack it. | Preserve task and attempt checks, claim before replacement and verify before reporting. A missing or mismatched intended result requires inspection. Never submit the edit to automatic healing. |
| [Delegated tasks](../office-agent/src/coscribe/runtime_lg/subagents.py) and [workflow steps](../office-agent/src/coscribe/workflows/step_work.py) | Separate caller, child, lane or run, own draft and inherited limits | Sharing a tool instance can share observed versions. A worker can outlive a cancelled waiter. | Child authority may only narrow. Bind the read to the originating edit. Use distinct operation IDs per logical effect. Stop must fence the actual publisher. Resume each effect from its receipt, including nested work. |
| [Python](../office-agent/src/coscribe/tools/exec/scripts.py), [Node](../office-agent/src/coscribe/tools/exec/node_scripts.py) and [commands](../office-agent/src/coscribe/tools/exec/commands.py) | Script or external process, authorized inputs and arbitrary files | [Workspace diffs](../office-agent/src/coscribe/tools/_files_written.py) miss changes and include unrelated writers. Arbitrary code may publish independently. | Observe invalidation only. Promote an exact output only with trusted attribution to that effect and those bytes, including authorized external folders. Otherwise require a fresh read. Prefer private output plus controlled import. Never infer ownership from script text, stdout, name or time. |
| [Image download](../office-agent/src/coscribe/tools/web/images.py) and [pages saved from the browser](../office-agent/src/coscribe/tools/web/_browser_data.py) | Caller, bytes from a site and the chosen name | An image replaces the file only if it did not change during the download. A saved table, page or browser download takes a free name and never replaces a file. | Keep the staged publication and report the saved name. |
| Outside Office, sync, connectors, plugins and downloads | Independent writer, native or remote object | No participation in the local claim. A remote reply or download notification may be lost. | Reauthorize local import and claim a fresh name. For remote writes require provider evidence or explicit reconciliation. Preserve competing versions. Do not retry destructive operations on a timeout. |
| [MCP PDF adapter](../office-agent/packages/coscribe-mcp/src/coscribe_mcp/pdf.py) and standalone packages | Host-specific principal and scope | The adapter exposes reads. An engine cannot supply application consent or durable history. | Keep reads read-only. Future write hosts must provide the same binding, authorization, idempotency, cancellation and recovery contract or offer candidate output only. |

## Coverage check

On the baseline above, instantiate the default coordinator with temporary state, no
selected skills and a fake model identifier. Count callable names by module and
`get_tool_metadata` without invoking them. Of 114 names, 69 have risk `WRITE_LOCAL`.
The 58 document or library names comprise 33 PowerPoint, 12 Word, three Excel, two PDF,
four file operations, two folded editors, one conversion and one design-system save.
The remaining 11 cover events, scheduled-task management and conversation messaging.
Their eventual document effects enter through the caller rows above.

In the [route snapshot](../office-agent/tests/web_routes.txt), group POST, PUT, PATCH
and DELETE by exact path segment. There are nine Doc routes, nine Slides routes including
native edits, five artifact routes, five canvas routes and seven design-system routes.
These are discovery counts. Some routes only open a file, some calls modify multiple files,
and an apparent read can create history. Also inspect upload, attachment, download, thread
removal and background paths. Recount when an entry point changes.

## Reproduction checks for migration

The [design issue](https://github.com/OICWS/Coscribe/issues/1381) contains the original
fixtures. Replaying the following synthetic cases on the baseline above gave these
results. These are failure controls for the migration, separate from ordinary passing tests.

| Injected ordering or fault | Observed | Required after migration |
| --- | --- | --- |
| Excel A saves 120 before B's check, then between B's check and write | 120 remained in the control. B saved 90 in the interleaving. | Only one replacement on the shared base. B retains 90 as a draft. |
| Rename a registered Doc, reuse its old name, unregister one | Two files, two rows, one ID. Both registrations disappeared. | Two IDs and one remaining row. Preserve old links only when unambiguous. |
| Duplicate then rename a Doc with a PNG | Bytes existed in both new asset folders. Neither new Doc could read its own image by the saved reference. | Reopen both with the original absent and verify the image bytes and links. |
| Fail a generic move after authorizing replacement | Source survived, prior destination disappeared. | Preserve both originals or explicit recoverable evidence of a partial change. |
| Prepend a PDF page or reorder slides before deleting by old position | The cover was deleted in the PDF and the cards slide in the deck. | Stale requests change nothing. Re-select by current identity and revision. |
| Change only the deck width outside the app | Slide hashes matched. Rebuild changed width from 7,315,200 back to 12,192,000 EMU. | Preserve the outside version and require explicit reconciliation. |
| Fail Doc history, Word comments or Excel recalculation | The Doc returned 422 after saving and 409 on retry. Word text and Excel value 150 survived reported errors. | Verify the promised group or report recovery required. Do not replay an edit to regenerate a preview. |
| Share tools between parent and child, then save an old parent draft | With separate tools the stale save failed. With shared tools it replaced the child edit. | Keep independent bases even inside one conversation. |
| Pause a generic scheduled write just before replacement, then Stop | The file changed after the run reported stopped. | A confirmed pre-publication stop prevents the write. A prior claim returns pending or the verified result. |

The width control above records the original failure. The [tracked-file checks](log/2026-12-15-outside-edits.md)
now exercise it against the complete package before rebuilding, alongside external Doc
and workbook edits.

## Remaining writers after the four route families in #1381

On [main at dc8faa7d](https://github.com/OICWS/Coscribe/tree/dc8faa7d) all four
follow-ups from [#1503](https://github.com/OICWS/Coscribe/pull/1503) have tests. These are the boundaries to keep when adding writers.

| Writer | Checked on reopen or at publication | Remaining boundary |
| --- | --- | --- |
| [Design panel](../office-agent/src/coscribe/web/routes/design.py) | [#1508](https://github.com/OICWS/Coscribe/pull/1508) records a pending undo step before publishing the page. [Interruption tests](../office-agent/tests/web/test_design_undo_interrupted.py) require the old pair or an undoable new page and preserve later external changes. | Only matching page bytes activate the step. The conversation note follows the page and can be lost separately. [#1471](https://github.com/OICWS/Coscribe/pull/1471) protects individual state records. |
| [Artifact trash](../office-agent/src/coscribe/conversation/artifact_files.py) | [#1509](https://github.com/OICWS/Coscribe/pull/1509) restores missing members of a partly recycled group from its private copy when the registry opens. [Restart tests](../office-agent/tests/test_trash_recovery.py) preserve a newer file at the same name. | Recovery checks registered artifact folders. Incomplete or unrecognized backups stay available for inspection. |
| [Dashboard file tools](../office-agent/src/coscribe/tools/files.py) | [#1511](https://github.com/OICWS/Coscribe/pull/1511) passes the observed digest to [publication](../office-agent/src/coscribe/tools/document_files.py). [Write and Edit tests](../office-agent/tests/test_dashboard_stale_write.py) replace the page, dataset or index before saving and again in a separate case after preflight. The stale save fails and the newer bytes remain. A new dataset claims its name at publication, so a competing creation also survives. | The final comparison detects changes visible at that check. External programs can still write independently. Referenced data outside the owned folder stays with its source writer. |
| [Cross-volume Doc move](../office-agent/tests/test_windows_real.py) | [#1481](https://github.com/OICWS/Coscribe/pull/1481) checks a locked overwrite. [#1512](https://github.com/OICWS/Coscribe/pull/1512) stops the moving process after publication and before source retirement, then compares both complete groups on reopen. | Retrying reports the existing destination. The caller must reconcile the duplicate before retiring either copy. |

See the [stage evidence](document-lifecycle.md#delivery-evidence-on-2026-12-17)
for grouped history, path aliases, revocation and pending edits. The remaining
desktop Office check belongs to the maintainer.
