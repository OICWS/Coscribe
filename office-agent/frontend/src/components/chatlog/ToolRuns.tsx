import { useContext, useState } from "react";
import { blockedWriteOf, groupHasPendingApproval, isRunning, summarizeGroupParts, summarizeItemParts, type ToolRunGroup } from "../../lib/transcriptGrouping";
import { type LogItem } from "../../state/reducer";
import { type PptxShapeCapture } from "../PptxShapeOverlay";
import { BlockedFolderCard } from "../BlockedFolderCard";
import { type ToolOrApprovalItem } from "./types";
import { pptxOverlayTargetOf, inSentence } from "./helpers";
import { ConnectorTools } from "./contexts";
import { SummaryLabel, Disclosure } from "./SummaryLabel";
import { ToolPreview } from "./ToolPreview";
import { ApprovalPreview } from "./ApprovalPreview";
import { commandOf } from "./toolFieldLines";
import { RunInBackground } from "./RunInBackground";
import { ScriptIsolationNote } from "./ScriptIsolationNote";
import { ArgLines, CommandBox, CommandOutput, RawFold, ResultText } from "./ToolFields";
import { CheckFindings } from "./CheckFindings";
import { readCheckReport } from "./findingsReport";
import { CompareChanges } from "./CompareChanges";
import { readCompareReport } from "./compareReport";
import { GrepMatches } from "./GrepMatches";
import { readGrepReport } from "./grepReport";
import { askedBecauseText } from "../../lib/askedBecause";
import type { ApprovalScope } from "../../types/session";

/** A run of tool calls: one sentence-like summary with a chevron after
 * it; opened, a bordered list with a row per call, each opening to its
 * result. A run holding an unresolved approval is shown unwrapped
 * instead -- an action waiting on the user must never sit behind a
 * disclosure. `group.id` is stable across that change, so the open state
 * survives the approval resolving. */
export function ToolRunGroupView({
  group,
  live,
  onApprove,
  onPptxShapePicked,
}: {
  group: ToolRunGroup;
  live: boolean;
  onApprove: (id: string, approved: boolean, scope?: ApprovalScope) => void;
  onPptxShapePicked: (capture: PptxShapeCapture) => void;
}) {
  const [open, setOpen] = useState(false);
  // Which calls are opened, held here rather than in each row: a row is unmounted
  // when a newer call arrives (one call has no list, several do) or an approval
  // takes the group over, and would otherwise come back closed.
  const [openCalls, setOpenCalls] = useState<ReadonlySet<string>>(new Set());
  const toggleCall = (id: string) =>
    setOpenCalls((prev) => {
      const next = new Set(prev);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  const connectorTools = useContext(ConnectorTools);

  if (groupHasPendingApproval(group)) {
    return (
      <div className="flex w-full flex-col gap-1.5">
        {group.items.map((item) => (
          <ToolCallRow key={item.id} item={item} onApprove={onApprove} onPptxShapePicked={onPptxShapePicked} />
        ))}
      </div>
    );
  }

  const header = summarizeGroupParts(group.items, live, connectorTools);
  const single = group.items.length === 1 ? group.items[0] : null;
  return (
    <div className="w-full text-sm">
      <button
        type="button"
        aria-expanded={open}
        className="inline-flex max-w-full items-center gap-1 text-left text-[var(--muted)] [overflow-wrap:anywhere] hover:text-[var(--fg)]"
        onClick={() => {
          // A lone call's detail is its group's body; it stays open when more calls join.
          if (single) toggleCall(single.id);
          setOpen((v) => !v);
        }}
      >
        <span className="min-w-0">
          {header.shown.map((parts, index) => (
            <span key={index}>
              {index > 0 && ", "}
              <SummaryLabel parts={inSentence(parts, index, group.items)} />
            </span>
          ))}
          {header.more > 0 &&
            `${header.shown.length > 0 ? ", and " : "And "}${header.more} more action${header.more === 1 ? "" : "s"}`}
          {header.active && (
            <>
              {header.shown.length > 0 && ", "}
              <SummaryLabel parts={inSentence(header.active, header.shown.length, group.items)} />
            </>
          )}
        </span>
        <Disclosure open={open} />
      </button>
      {single && <ToolPreview item={single} onPptxShapePicked={onPptxShapePicked} />}
      {single && <RunInBackground item={single} live={live} />}
      {group.items.map((item) => {
        const blocked = blockedWriteOf(item);
        return blocked ? <BlockedFolderCard key={item.id} blocked={blocked} /> : null;
      })}
      {open && (
        <div className="mt-2 overflow-hidden rounded-xl border border-[var(--border)]">
          {single ? (
            <ToolDetail item={single} onApprove={onApprove} onPptxShapePicked={onPptxShapePicked} />
          ) : (
            group.items.map((item, index) => (
              <ToolStepRow
                key={item.id}
                item={item}
                running={isRunning(item, live)}
                first={index === 0}
                open={openCalls.has(item.id)}
                onToggle={() => toggleCall(item.id)}
                onApprove={onApprove}
                onPptxShapePicked={onPptxShapePicked}
              />
            ))
          )}
        </div>
      )}
    </div>
  );
}

/** One call inside an opened run. */
function ToolStepRow({
  item,
  running,
  first,
  open,
  onToggle,
  onApprove,
  onPptxShapePicked,
}: {
  item: ToolOrApprovalItem;
  running: boolean;
  first: boolean;
  open: boolean;
  onToggle: () => void;
  onApprove: (id: string, approved: boolean, scope?: ApprovalScope) => void;
  onPptxShapePicked: (capture: PptxShapeCapture) => void;
}) {
  return (
    <div className={first ? "" : "border-t border-[var(--border)]"}>
      <button
        type="button"
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-[var(--card-bg)]"
        onClick={onToggle}
      >
        <span className="min-w-0 flex-1 truncate">
          <SummaryLabel parts={summarizeItemParts(item, running)} />
        </span>
        <span className="text-[var(--muted)]">
          <Disclosure open={open} />
        </span>
      </button>
      <div className="px-3">
        <ToolPreview item={item} onPptxShapePicked={onPptxShapePicked} />
        {running && <RunInBackground item={item} live />}
      </div>
      {open && (
        <div className="border-t border-[var(--border)]">
          <ToolDetail item={item} onApprove={onApprove} onPptxShapePicked={onPptxShapePicked} />
        </div>
      )}
    </div>
  );
}

/** What an opened call shows: its result, or for an approval, what was
 * asked and decided. */
function ToolDetail({
  item,
  onApprove,
  onPptxShapePicked,
}: {
  item: ToolOrApprovalItem;
  onApprove: (id: string, approved: boolean, scope?: ApprovalScope) => void;
  onPptxShapePicked: (capture: PptxShapeCapture) => void;
}) {
  if (item.kind === "approval") {
    return (
      <div className="px-3 py-2">
        <ApprovalDetail item={item} onApprove={onApprove} onPptxShapePicked={onPptxShapePicked} />
      </div>
    );
  }
  const command = commandOf(item.toolName, item.arguments);
  if (command !== null) return <CommandDetail item={item} command={command} />;
  const report = item.toolName === "CheckDocument" || item.toolName === "ReviewWork" ? readCheckReport(item.result) : null;
  if (report) {
    return (
      <div className="flex flex-col">
        <CheckFindings report={report} />
        <RawFold args={item.arguments} result={item.result} />
      </div>
    );
  }
  const comparison = item.toolName === "CompareDocuments" ? readCompareReport(item.result) : null;
  const search = item.toolName === "Grep" ? readGrepReport(item.result) : null;
  if (comparison || search) {
    return (
      <div className="flex flex-col">
        {comparison ? <CompareChanges report={comparison} /> : search && <GrepMatches report={search} />}
        <RawFold args={item.arguments} result={item.result} />
      </div>
    );
  }
  return (
    <div className="flex flex-col">
      <ArgLines args={item.arguments} />
      {item.result === undefined ? (
        <p className="px-3 py-2 text-[var(--muted)]">No result yet.</p>
      ) : (
        <ResultText result={item.result} />
      )}
      <RawFold args={item.arguments} result={item.result} />
    </div>
  );
}

/** A command opened: the command as a terminal line, then what it printed. */
function CommandDetail({ item, command }: { item: Extract<ToolOrApprovalItem, { kind: "tool" }>; command: string }) {
  return (
    <div className="flex flex-col gap-1.5 px-3 py-2">
      <CommandBox command={command} maxHeight="max-h-40" />
      {item.result === undefined ? (
        <p className="text-[var(--muted)]">No result yet.</p>
      ) : (
        <CommandOutput result={item.result} />
      )}
      <RawFold args={item.arguments} result={item.result} pad={false} />
    </div>
  );
}

/** A call waiting on the user's approval: a bordered card, open by
 * default, with the Approve/Deny controls. */
function ToolCallRow({
  item,
  onApprove,
  onPptxShapePicked,
}: {
  item: ToolOrApprovalItem;
  onApprove: (id: string, approved: boolean, scope?: ApprovalScope) => void;
  onPptxShapePicked: (capture: PptxShapeCapture) => void;
}) {
  const [open, setOpen] = useState(() => item.kind === "approval" && item.status === "pending");
  const isPendingApproval = item.kind === "approval" && item.status === "pending";

  return (
    <div
      data-waiting={isPendingApproval ? item.id : undefined}
      className={`w-full rounded-xl border px-3 py-2 text-sm ${
        isPendingApproval ? "border-[var(--accent)] bg-[var(--bg)]" : "border-[var(--border)] bg-[var(--card-bg)] hover:bg-[var(--panel-bg)]"
      }`}
    >
      <button
        type="button"
        aria-expanded={open}
        className="flex w-full items-center gap-1.5 text-left text-[var(--fg)]"
        onClick={() => setOpen((v) => !v)}
      >
        {/* The label carries a script's description, the only place a waiting card says what it is for. */}
        <span className={isPendingApproval ? "min-w-0 [overflow-wrap:anywhere]" : "truncate"}>
          <SummaryLabel parts={summarizeItemParts(item)} />
        </span>
        <span className="text-[var(--muted)]">
          <Disclosure open={open} />
        </span>
      </button>
      <ToolPreview item={item} onPptxShapePicked={onPptxShapePicked} />
      {open && (
        <div className="mt-1.5">
          {item.kind === "tool" ? (
            <div className="-mx-3">
              <ToolDetail item={item} onApprove={onApprove} onPptxShapePicked={onPptxShapePicked} />
            </div>
          ) : (
            <ApprovalDetail item={item} onApprove={onApprove} onPptxShapePicked={onPptxShapePicked} />
          )}
        </div>
      )}
    </div>
  );
}

/** run_python_script/run_node_script/run_background_script are the tools
 * with no sandbox around them -- the script text IS the entire safety
 * review, so they get their own larger, clearly-labeled code block
 * instead of being buried, JSON-escaped, inside a generic arguments dump
 * the way every other tool's args are. run_background_script's arguments
 * carry the same script/description shape as the other two (see
 * tools/bookkeeping/background_tasks.py), so it reuses this exact rendering. */
function ApprovalDetail({
  item,
  onApprove,
  onPptxShapePicked,
}: {
  item: Extract<LogItem, { kind: "approval" }>;
  onApprove: (id: string, approved: boolean, scope?: ApprovalScope) => void;
  onPptxShapePicked: (capture: PptxShapeCapture) => void;
}) {
  const isScript =
    item.toolName === "RunPython" ||
    item.toolName === "run_code_command" ||
    item.toolName === "RunNode" ||
    item.toolName === "RunScriptInBackground" ||
    item.toolName === "RunCommandInBackground";
  const scriptArgs = item.arguments;
  const isShellCommand = item.toolName === "RunCommandInBackground";
  const scriptText = isShellCommand ? scriptArgs.command : scriptArgs.script;
  const hasPreview = Boolean(item.beforePreview || item.afterPreview);
  const pptxTarget = pptxOverlayTargetOf(item.arguments);
  // The code module's actions can be allowed for the rest of their task.
  const codeAction = item.toolName === "run_code_command" || item.toolName === "apply_code_change";
  const askedLine = askedBecauseText(item.askedBecause, item.reviewerNote);
  return (
    <>
      {item.reviewerNote && item.status === "pending" && (
        <p className="mb-1.5 text-[13px] text-[var(--muted)]">{item.reviewerNote}</p>
      )}
      {askedLine && item.status === "pending" && <p className="mb-1.5 text-[13px] text-[var(--muted)]">{askedLine}</p>}
      {hasPreview && (
        <ApprovalPreview
          beforePreview={item.beforePreview}
          afterPreview={item.afterPreview}
          pptxTarget={pptxTarget}
          onPptxShapePicked={onPptxShapePicked}
        />
      )}
      {isScript ? (
        <div className="flex flex-col gap-1.5">
          <CommandBox command={typeof scriptText === "string" ? scriptText : JSON.stringify(scriptText)} />
          <div className="text-xs text-[var(--muted)]">
            {item.toolName === "run_code_command"
              ? "The code module runs this with this app's own access and no sandbox: it can read and change any file this app can and use the network. Review it before approving."
              : isShellCommand
                ? "This command runs through your shell with this app's own access and no sandbox: it can read and change any file this app can and use the network. Unlike a script, nothing limits where it writes. Review it before approving."
                : <ScriptIsolationNote />}
          </div>
        </div>
      ) : (
        <ArgLines args={item.arguments} pad={false} />
      )}
      {item.status === "pending" ? (
        <ApprovalButtons item={item} codeAction={codeAction} onApprove={onApprove} />
      ) : (
        <>
          <div className="mt-1 text-xs text-[var(--muted)]">{item.status === "approved" ? "Approved" : item.reply ? "Denied, with your reply:" : "Denied"}</div>
          {item.reply && <div className="mt-1 whitespace-pre-wrap text-sm">{item.reply}</div>}
          {item.result !== undefined && (
            <div className="mt-1">
              {isScript ? <CommandOutput result={item.result} /> : <ResultText result={item.result} pad={false} />}
            </div>
          )}
          <RawFold args={item.arguments} result={item.result} pad={false} />
        </>
      )}
    </>
  );
}

/** A pending card's answers: approve, allow for the rest of a code task or for calls like it in
 * this chat (decision 0062), or deny. */
function ApprovalButtons({
  item,
  codeAction,
  onApprove,
}: {
  item: Extract<LogItem, { kind: "approval" }>;
  codeAction: boolean;
  onApprove: (id: string, approved: boolean, scope?: ApprovalScope) => void;
}) {
  return (
    <div className="mt-2 flex gap-2">
      <button
        type="button"
        className="rounded-md bg-[var(--accent)] px-3 py-1 text-sm text-[var(--accent-fg)]"
        onClick={() => onApprove(item.id, true)}
      >
        Approve
      </button>
      {codeAction && (
        <button
          type="button"
          className="rounded-md border border-[var(--border)] px-3 py-1 text-sm"
          onClick={() => onApprove(item.id, true, "task")}
        >
          Allow for this task
        </button>
      )}
      {item.allowSimilar && (
        <button
          type="button"
          className="rounded-md border border-[var(--border)] px-3 py-1 text-sm"
          onClick={() => onApprove(item.id, true, "similar")}
        >
          {item.allowSimilar}
        </button>
      )}
      <button
        type="button"
        className="rounded-md border border-[var(--border)] px-3 py-1 text-sm"
        onClick={() => onApprove(item.id, false)}
      >
        Deny
      </button>
    </div>
  );
}
