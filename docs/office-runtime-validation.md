# Office job recovery tests

Use this with the [job protocol](office-runtime.md) and [#1384](https://github.com/OICWS/Coscribe/issues/1384).
The tables distinguish observations on [df52a6d5](https://github.com/OICWS/Coscribe/commit/df52a6d5defe5f99a32c22f2fae0b4392b70b1da)
from acceptance criteria for a future owner. Use disposable state, synthetic documents,
scripted models and local connector doubles. Separate runs by workspace and state directory.
Use explicit barriers instead of delays to decide which action wins. Record the request,
attempt, pause, ordered events, receipt phase, response and independently observed bytes.
An HTTP success or a worker's exit status alone is insufficient.

## First slice for #1384

Done: #1384 closed on 2026-12-17 and the durable answer below shipped (`pdf_approval.pause_id`,
[job protocol](office-runtime.md)). Keep its tests as regression gates.

Keep the existing single approval followed by one literal PDF insertion. Extend the
[scheduled route tests](../office-agent/tests/web/test_scheduled_pdf.py) and [tool tests](../office-agent/tests/test_approved_pdf.py).
The first change was one **durable answer** for this shape in Python. Record
the live pause and accepted answer with the bound action before resuming the graph.
Use it to answer recovery queries even if a checkpoint lags. A future adapter may
replay the recorded continuation for that exact pause. It cannot consume the next one.
Keep 0074's writer, approval checks, old receipt decoder and inspection path.

Use the test client against a fresh state directory. Create *cover, end* and a one-page
*new* PDF. Request insertion at position 2. Run an unchanged control, then exit a
dedicated process at each barrier. Restart on the same state and explicitly retry once.
Compare the original and destination digests and reopen page text before and after retry.
Repeat with a new copy as destination. Its absence is part of the approval. Keep the two
input PDFs byte-identical in the copy case.

| Barrier or control | Observed on the 0074 path | Gate for the new path |
|---|---|---|
| Clean answer | One completed insertion with *cover, new, end*. | One decision, one verified effect, one downloadable revision. |
| At entry to the PDF tool before staging, hold the asynchronous checkpoint and pending writes for the answer | On restart the run showed failed with approval done and edit running. Retry asked again in 3 of 3 trials. A fresh yes completed the insertion. | If the owner's decision committed, return it and resume on unchanged authority. Without it, stay paused and publish nothing. |
| Same location, wait until the resume checkpoint was saved | Same recorded step statuses. Retry completed without another question in 3 of 3 trials. | Identical behavior for the same durable decision in both checkpoint orders. A graph replay cannot reinstate a withdrawn approval. |
| Intent recorded, just before replacement | The original two pages remained. Retry failed verification and left bytes unchanged. | Report recovery required. Old bytes or an absent copy cannot prove the effect never happened. |
| Immediately after replacement, after receipt, or just before run completion | Restart reported failure. Retry completed with exactly three pages and unchanged destination bytes in each case. | Reconcile the recorded operation. Do not invoke the writer a second time. Repeat with concurrent retries and a lost reply. |
| After replacement, change the PDF metadata while preserving page text | Retry could not verify it and left those bytes alone. | Preserve the external edit and evidence. Show the uncertain effect. |
| Change input, target, step or permissions during approval, create the destination or revive an old attempt | The narrow guard refused the tested stale changes. Two writers from one base produced one accepted edit. | No stale write. Distinguish conflict, expired decision and revoked access. Hide private data after revocation. |

The two checkpoint experiments controlled the order at the start of the PDF tool.
Both had **no publication intent**. Neither duplicated a page. An earlier unprotected
run at [83a3f331](https://github.com/OICWS/Coscribe/commit/83a3f33187c0ee02f64dd4f5e4e2c9271bcbbeee)
did insert the page twice after a crash following replacement. Keep those claims separate.

Also cut the next implementation just before and after the answer transaction, the claim,
verification, delivery acknowledgement and event publication. When Stop wins before claim,
the two pages stay intact and no copy appears. When claim wins, wait for the real outcome.
Revoke a grant and resume a suspended previous owner at both barriers. Neither an expired
lease nor a slow shutdown may authorize a second publisher. Keep direct edits disabled
where the running process cannot be excluded.

## Controls beyond the PDF proof

The following observations use the general paths on the audited revision. Each row is a
test design. Run the stated control beside the failing schedule. Compare terminal status,
the exact file or external effect count and any pending evidence.

| Reproduce and control | Observed | Required outcome |
|---|---|---|
| Pause before writing Q1. Edit the root definition to Q2. Repeat changing only the called task. Leave both unchanged in the control. | The original answer wrote Q2 in both edited cases. The control wrote Q1. | Use the approved snapshot or stop for review. Q2 requires an explicit upgrade and new approval. |
| Submit one answer twice. Compare one question with two consecutive questions. | One question gave 409 on replay. With two, the first answer also released the second. | The second pause remains outstanding and no dependent file appears. Race two answers and a refusal as well. |
| Hold a synchronous generic save just before writing. Stop and then release it. Compare a normal completion. | After the run showed stopped, *ORIGINAL* became *SAVED AFTER STOP*. | Before claim show cancelled and retain *ORIGINAL*. After claim report the verified save or recovery state. |
| Let two pollers read the same due one-off schedule before either advances it. Compare sequential polls. | Two completions and two Q1 log entries versus one. | One admitted occurrence and one entry. Replay the same submission key, then vary its payload and expect a conflict. |
| In another process list a live worker and start the application. Compare an in-process read. | The child became stopped and startup marked a live scheduled run failed. | No observer changes either state. Prove exclusive takeover after real owner exit and reject the stale worker. |
| Block the first of two due wakes with a barrier. Record the second wake and scheduled check before and after release. | Both waited for the first handler. | With spare capacity both progress before release. At saturation preserve due work, status and cancellation. |
| Use a synthetic 1,000-token threshold and 600-token model receipts. Compare serial steps to three simultaneous calls. | The next question arrived after 1,200 and 1,800 tokens respectively. | Check shared reservations and actual charges once. Report overshoot. Preserve 0043's threshold semantics and ask before further calls. |
| Parent and child read v1 via chat. Child saves first. Repeat with independent readers. | The parent overwrote the child in Markdown. The spreadsheet guard rejected the parent. | Keep *v1 + child* in both formats and retain the parent proposal for reapplication. Repeat across restart and after a child read alone. |
| Let a child with the declared tool report done without creating the report. Compare missing tool and actual report. | Missing capability was rejected. Missing output still allowed success. | Verify the declared result under current access. An absent report remains undelivered. |
| Compare an absent workbook, damaged bytes, a readable workbook missing Summary and a complete fixture. | The opening check flagged damage but missed absence and the missing sheet. | Require existence, successful reopen, the requested sheet and its expected cells. Report which check failed or was skipped. |
| Fail the comment step of a Word edit after changing the text. Compare a complete edit. | The call failed with new text already present. | Stage related parts together. Record partial or uncertain effects, preserve both revisions and block blind replay. |
| Simulate a remote send accepted just before disconnect. Compare a rejection before dispatch. | Design control for providers without a queryable receipt. | Look up the same key if supported. Otherwise show unknown and require reconciliation. A provable pre-dispatch failure may retry. |

## Framework and distribution checks

On df52a6d5, count Python files under `office-agent/src/coscribe` and inspect import
statements with the Python AST. Of 498 files, 26 import LangGraph directly. Ten are
in conversation, nine in workflows, five in runtime_lg and one each in web and CLI.
Search checkpoint queries too. The seven readers were chat file discovery,
[conversation source](../office-agent/src/coscribe/runtime_lg/conversation_source.py),
web startup, artifact adoption, artifact and thread routes and the scheduler. Moving
the import statements alone would leave those storage assumptions in place.

| Exercise | Control and pass condition |
|---|---|
| Query migration | Compare ordered messages, tool calls and results, attachments, decisions, identity and usage on frozen histories. Include compaction, stopped and deleted turns, a pending pause and loss of permission. Neither reader writes. Compare scoped results without logging personal content. |
| Independent execution | Deny LangGraph imports in a fresh interpreter. At df52a6d5 only workflow_spec loaded; since the workflow and checkpoint moves six application files, all in runtime_lg, import the framework ([job protocol](office-runtime.md)). A replacement must run the same fixed read, check and report plan without it. Compare output digests, status, replay after interruption and denied inputs. |
| Old pauses | Open an old version with its matching reader. Exercise a pending answer, missing called version, known receipt, changed grant and an uncertain effect. A missing proof blocks execution. A legacy graph alone cannot lend an answer to a new run. |
| Standalone tools | Build every engine wheel (six with `coscribe-mcp` at 0.2.0) from source distributions. Install in a clean environment without the application, LangChain or LangGraph. Discover and read the same PDF through the engine, SDK stdio and authenticated loopback HTTP. Check page numbers, truncation and continuation, text parity, rejected access and portable files. Test the next engine separately before publishing it. |
| Delegated work | With two independent real clients, submit a read-only job, disconnect one, repeat a key, reconnect after a cursor gap, answer, cancel and fetch results. Try a foreign job and revoked file reference. Require no disclosure or duplicate work. Before adding writes repeat every authority and recovery case through this adapter. |

**Small parity experiment.** Run the same three-step definition against two identical
fixtures. Read physical pages with the PDF engine. Check the count and ordered text.
Return a report with the input digest. One side uses WorkflowRun with a SQLite checkpointer.
The other uses only the existing workflow_spec and tool title modules, a test loop for
these three steps and the installed PDF engine, with no LangGraph or LangChain. A shared
test driver checks grants and input identity. Seven pairs agreed. The control and a retry
after process exit before reporting returned identical reports. A missing page and a
wrong order failed. Refused access, revocation after interruption and a changed file
released no report. The test loop can recompute read-only work. This does not demonstrate
production recovery, arbitrary workflow support or safe replay of a write.

At df52a6d5, importing the presentation engine loaded 275 application modules in a clean
interpreter, and 26 of its 37 files imported other application code. It has since become the
standalone `coscribe-pptx` package (#1280), kept independent by `lint-imports`. A passing PDF adapter proves neither
presentation portability nor delegated job support.

## Windows host decision

**Question.** Does changing language add enough benefit once the worker is already
isolated? Compare the current in-process Python arrangement with a separate Python host
and with a Rust host. Give the last two the same Python worker, workload, receipt store,
permissions, admission limits and crash points. Use a recorded input corpus and alternate
all six orders on the same machine. Retain every trial, including timeouts and failures.

**Answered on 2026-12-16: no.** The [paired trial](#one-paired-trial) missed every
requirement for faster delivery, so Collins ended the Rust trial and the owner stays in Python
([decision 0079](decisions/0079-the-office-runtime-host-stays-in-python.md)). Only a measured,
compute-heavy component with a stable interface may move to Rust, on its own evidence.

The [initial Linux comparison](https://github.com/OICWS/Coscribe/issues/1384) used a
minimal relay. Both separate processes survived all 24 worker exits. The Rust relay
used about 6 MiB less warm proportional memory than the Python relay, with lower p95
queue time in 11 of 24 paired trials. This leaves scheduling, packaged memory and
Windows recovery open. No production host follows from that comparison.

A second Linux experiment compared two Python threads with two Python worker
processes supervised in Python or Rust. The PDF engine serializes calls within
each process. A common driver owned the SQLite checks. Eighteen blocks rotated all
six orders. Each trial timed six bursts of eight reads per size after warm-up.
All 5,184 reports matched. In all 54 trials the queue rejected a ninth submission
when full, cancellation and revocation prevented delivery, and retry after worker
exit verified the result. Only the two process supervisors stayed alive.

For 32 pages the Python process pair cut dispatch-to-start p95 against threads
in 18 of 18 blocks, with a median paired reduction of 36% at about 20 MiB more
sampled group memory. Switching just the supervisor to Rust saved 6.4 MiB but
improved that p95 in only 9 of 18 blocks. The median paired saving was 0.67 ms
(95% bootstrap interval from −6.31 to 8.23 ms). The pilot required at least 10%
and 5 ms less queue delay or 10% and 16 MiB less sampled memory, with 14 wins
and an interval excluding zero. Rust met neither threshold. Test isolation first.
These synthetic reads did not exercise publication or the packaged Windows owner.

### Python comparison on Windows CI

Run [Windows runtime comparison](../.github/workflows/runtime-comparison.yml) or use its
three pinned packages with Python 3.11 and `PYTHONPATH=packages/coscribe-pdf/src` from
`office-agent`. Run `python scripts/measure_runtime_owners.py`. The JSON lines artifact
retains both orders for 2 and 32 page synthetic PDFs. Within a size, the first pair
runs in-process then separate, the second reverses the order. Each owner warms up and
runs three bursts of eight jobs. The in-process application uses two threads. The
separate Python supervisor uses two spawned Python workers. Both use Coscribe's PDF
reader and the same driver. No model, user documents or production grants are used.

Queue p95 runs from dispatch to worker entry, including IPC. Delivery includes the
batch reply and text verification. Peak private memory is the largest simultaneous sum
sampled across the driver and descendants at request boundaries and approximately every
5 ms while waiting. A short peak can be missed. Linux smoke runs use USS instead.
Recovery runs from dispatch of a job that exits after reading through one verified retry.
The driver restarts the in-process application. The supervisor replaces the lost worker.
Both must reject the ninth job, withhold cancelled and revoked results and permit only
one delivery in the SQLite test store. These checks exercise the comparison harness,
not production authorization or packaged recovery. Do not use these two pairs to pick a host.

### Decision criteria confirmed by Collins on 2026-12-16

The user-visible target is less waiting for a verified result under load.
For eight simultaneous 32-page reads, require at least **10% and 5 ms** less p95
dispatch-to-verified-delivery time against isolated Python, a win in at least 14 of 18
paired blocks and a 95% paired interval excluding zero. Require the same report and
recovery outcomes in every case. Allow at most 5% slower short-document p95 and
queue p95, 10% slower verified recovery and 16 MiB more sampled group private memory.
Reject any incorrect, duplicated or unauthorized result, leaked worker or failed rollback.
Keep raw failed trials. The packaged checks below remain necessary regardless of speed.

### One paired trial

Pass `--rust-trial ./runtime_owner.exe` to the same driver after compiling
`scripts/runtime_owner.rs` with Rust 2021 and `-O`. Both separate supervisors spawn
the identical Python worker with the same framed pipes, two FIFO lanes, capacity
eight and a lease per batch, lane and job. The shared driver retains SQLite delivery
checks, sampling, timing and verification. The default command after the trial
checks rollback to both original Python modes. No application binary changes.

For each size, alternate which owner goes first across 18 blocks. Pool the 432 timed
deliveries per size per owner for nearest-rank p95. Pool both sizes for queue and
recovery p95, and take the highest sampled group memory. Count wins on the 32-page
within-block p95s. Bootstrap the median of the 18 paired differences (Python minus
Rust), resampling whole blocks 10,000 times with seed 1384 for a percentile 95%
interval. The Windows artifact holds the raw JSON lines, including a partial trial
on failure. A timing miss is a decision result. Incorrect work fails the job.

The [2026-12-16 trial](log/2026-12-16-runtime-owner-trial.md) missed the delivery,
win-count and interval requirements. Collins accepted the recommendation to keep Python
and ended the trial; no further paired run is planned. The manual `rust_trial` input stays
only to reproduce this result. Ordinary checks compile the trial binary and run the original
Python modes.

### Packaged Windows tests

1. **Correctness first.** On clean packaged Windows installations repeat both PDF targets,
   file held open in Office, stale attempts, worker termination, process suspension, loss
   of authority, full disk, sleep and resume, tray close, actual quit, CLI and application
   polling together. Include paths in a shared allowed folder. Force failure on both
   sides of every decision. Reject any lost, duplicated, unauthorized or falsely confirmed
   effect, or a stale owner that can still publish.
2. **Measure the whole group.** Pin OS, hardware, Electron, Python environment, build flags,
   data and worker count. Separate cold start, warmed steady state and restart. Include
   small text PDFs, image-heavy files, real Office edits, idle time and concurrent clients.
   Record admission through worker start, delivery p50 and p95, cancellation delay,
   throughput, CPU, peak private bytes across all processes, queue depth, retries,
   time to verified recovery and remaining worker processes. Compare paired runs and
   report spread. Verify that deadlines and memory, process and output limits hold.
3. **Maintainability.** Test clean install, offline startup, upgrade with a paused run,
   interrupted update, crash diagnostics with redaction, old receipt reading, rollback
   and uninstall with user documents intact. Record payload size, additional build steps
   and time to diagnose and restore a failed job from supported logs.
4. **Before switching owners.** Agree a user-visible improvement and acceptable regressions
   before moving the product from the in-process owner to a separate Python owner. Require a
   repeatable advantage on that measure as well as correctness, operability and a
   demonstrated rollback. Continue reducing framework coupling independently.
5. **Roll back by owner.** Halt new assignment to the candidate on any violated invariant.
   Preserve current owners, operation IDs, grants to recheck and evidence. Drain live jobs
   or reconcile them exclusively before transferring ownership. Incompatible state stays
   read-only. Verify no job was submitted twice and no recovered operation ran again.
