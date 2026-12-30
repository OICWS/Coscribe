import { area } from "../../lib/i18n";
import english from "../../locales/en/workspaceRules.json";
import chinese from "../../locales/zh-CN/workspaceRules.json";
import { chat } from "../../lib/chatCopy";
import { useContext, useState, type ReactNode } from "react";
import { blockedWriteOf, groupHasPendingApproval, isCommand, isRunning, summarizeGroupParts, summarizeItemParts, withRuns, type GroupHeaderParts, type ToolRunGroup } from "../../lib/transcriptGrouping";
import { type LogItem } from "../../state/reducer";
import { type PptxShapeCapture } from "../PptxShapeOverlay";
import { BlockedFolderCard } from "../BlockedFolderCard";
import { type ToolOrApprovalItem } from "./types";
import { pptxOverlayTargetOf, inSentence } from "./helpers";
import { BackgroundTasks, ConnectorTools } from "./contexts";
import { BackgroundOutput } from "./BackgroundOutput";
import { SummaryLabel, Disclosure } from "./SummaryLabel";
import { ToolPreview } from "./ToolPreview";
import { ApprovalPreview } from "./ApprovalPreview";
import { RunInBackground } from "./RunInBackground";
import { RunningTime } from "./Elapsed";
import { ScriptIsolationNote } from "./ScriptIsolationNote";
import { ThreadIdContext } from "../threadContext";
import { cardBlock } from "./toolCard";
import { ToolCardBody } from "./ToolCardBody";
import { ArgLines, CommandBox } from "./ToolFields";
import { askedBecauseText } from "../../lib/askedBecause";
import type { ApprovalScope } from "../../types/session";

const accessText = area(english, chinese);

/** A run of tool calls: one sentence-like summary with a chevron after
 * it; opened, a bordered list with a row per call, each opening to its
 * result. A run holding an unresolved approval is shown unwrapped
 * instead -- an action waiting on the user must never sit behind a
 * disclosure. `group.id` is stable across that change, so the open state
 * survives the approval resolving. */
export function ToolRunGroupView({
  group: recorded,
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
  const group = { ...recorded, items: withRuns(recorded.items, useContext(BackgroundTasks).runs) };
  const threadId = useContext(ThreadIdContext);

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
  const detail = single && callDetail(single, threadId, onPptxShapePicked);
  const label = <GroupLabel header={header} last={group.items[group.items.length - 1]} />;
  const labelClass = "max-w-full text-left text-[var(--muted)] [overflow-wrap:anywhere]";
  return (
    <div className="w-full text-sm">
      {single && !detail ? (
        <div className={labelClass}>{label}</div>
      ) : (
        <button
          type="button"
          aria-expanded={open}
          className={`inline-flex items-center gap-1 hover:text-[var(--fg)] ${labelClass}`}
          onClick={() => {
            // A lone call's detail is its group's body; it stays open when more calls join.
            if (single) toggleCall(single.id);
            setOpen((v) => !v);
          }}
        >
          {label}
          <Disclosure open={open} />
        </button>
      )}
      {single && <ToolPreview item={single} onPptxShapePicked={onPptxShapePicked} />}
      {single && <RunInBackground item={single} live={live} />}
      {group.items.map((item) => {
        const blocked = blockedWriteOf(item);
        return blocked ? <BlockedFolderCard key={item.id} blocked={blocked} /> : null;
      })}
      {open && (!single || detail) && (
        <div className="mt-2 overflow-hidden rounded-xl border border-[var(--border)]">
          {detail ?? group.items.map((item, index) => (
            <ToolStepRow
              key={item.id}
              item={item}
              running={isRunning(item, live)}
              first={index === 0}
              open={openCalls.has(item.id)}
              onToggle={() => toggleCall(item.id)}
              onPptxShapePicked={onPptxShapePicked}
            />
          ))}
        </div>
      )}
    </div>
  );
}

/** A run's headline: a clause for each kind of work, then the call still running with its time. */
function GroupLabel({ header, last }: { header: GroupHeaderParts; last: ToolOrApprovalItem }) {
  return (
    <span className="min-w-0">
      {header.shown.map((parts, index) => (
        <span key={index}>
          {index > 0 && chat("listSeparator")}
          <SummaryLabel parts={inSentence(parts, index)} />
        </span>
      ))}
      {header.more > 0 && chat(header.shown.length > 0 ? "plusActions" : "moreActions", { count: header.more })}
      {header.active && (
        <>
          {header.shown.length > 0 && chat("listSeparator")}
          <SummaryLabel parts={inSentence(header.active, header.shown.length)} />
        </>
      )}
      {header.active && <CommandTime item={last} />}
    </span>
  );
}

/** How long a command has been running, when this page saw it start. */
function CommandTime({ item }: { item: ToolOrApprovalItem }) {
  return isCommand(item.toolName) && item.startedAt !== undefined ? <RunningTime since={item.startedAt} /> : null;
}

/** One call inside an opened run: a button when it holds something to open, else its title. */
function ToolStepRow({
  item,
  running,
  first,
  open,
  onToggle,
  onPptxShapePicked,
}: {
  item: ToolOrApprovalItem;
  running: boolean;
  first: boolean;
  open: boolean;
  onToggle: () => void;
  onPptxShapePicked: (capture: PptxShapeCapture) => void;
}) {
  const detail = callDetail(item, useContext(ThreadIdContext), onPptxShapePicked);
  const label = (
    <span className="min-w-0 flex-1 truncate">
      <SummaryLabel parts={summarizeItemParts(item, running)} />
      {running && <CommandTime item={item} />}
    </span>
  );
  return (
    <div className={first ? "" : "border-t border-[var(--border)]"}>
      {detail ? (
        <button
          type="button"
          aria-expanded={open}
          className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-[var(--card-bg)]"
          onClick={onToggle}
        >
          {label}
          <span className="text-[var(--muted)]">
            <Disclosure open={open} />
          </span>
        </button>
      ) : (
        <div className="flex px-3 py-2">{label}</div>
      )}
      <div className="px-3">
        <ToolPreview item={item} onPptxShapePicked={onPptxShapePicked} />
        {running && <RunInBackground item={item} live inRow />}
      </div>
      {open && detail && <div className="border-t border-[var(--border)]">{detail}</div>}
    </div>
  );
}

/** What an opened call shows, or null when its title says it all. A decided edit keeps the
 * before and after pictures it was decided on. */
function callDetail(item: ToolOrApprovalItem, threadId: string, onPptxShapePicked: (capture: PptxShapeCapture) => void): ReactNode {
  if (item.background) return <BackgroundOutput run={item.background} />;
  const block = cardBlock(item, threadId);
  const previews = item.kind === "approval" && (item.beforePreview || item.afterPreview) ? item : null;
  if (!block && !previews) return null;
  return (
    <>
      {previews && (
        <div className="px-3 pt-2">
          <ApprovalPreview
            beforePreview={previews.beforePreview}
            afterPreview={previews.afterPreview}
            pptxTarget={pptxOverlayTargetOf(item.arguments)}
            onPptxShapePicked={onPptxShapePicked}
          />
        </div>
      )}
      {block && <ToolCardBody block={block} />}
    </>
  );
}

/** A call of a run that waits on the user's approval, in a bordered card of its own. The waiting one
 * is open by default, with the Approve/Deny controls; one already done is as it is elsewhere. */
function ToolCallRow({
  item,
  onApprove,
  onPptxShapePicked,
}: {
  item: ToolOrApprovalItem;
  onApprove: (id: string, approved: boolean, scope?: ApprovalScope) => void;
  onPptxShapePicked: (capture: PptxShapeCapture) => void;
}) {
  const pending = item.kind === "approval" && item.status === "pending" ? item : null;
  const [open, setOpen] = useState(pending !== null);
  if (!pending) {
    return (
      <div className="w-full overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card-bg)] text-sm">
        <ToolStepRow item={item} running={false} first open={open} onToggle={() => setOpen((v) => !v)} onPptxShapePicked={onPptxShapePicked} />
      </div>
    );
  }
  return (
    <div data-waiting={item.id} className="w-full rounded-xl border border-[var(--accent)] bg-[var(--bg)] px-3 py-2 text-sm">
      <button
        type="button"
        aria-expanded={open}
        className="flex w-full items-center gap-1.5 text-left text-[var(--fg)]"
        onClick={() => setOpen((v) => !v)}
      >
        {/* The label carries a script's description, the only place a waiting card says what it is for. */}
        <span className="min-w-0 [overflow-wrap:anywhere]">
          <SummaryLabel parts={summarizeItemParts(item)} />
        </span>
        <span className="text-[var(--muted)]">
          <Disclosure open={open} />
        </span>
      </button>
      {open && (
        <div className="mt-1.5">
          <ApprovalDetail item={pending} onApprove={onApprove} onPptxShapePicked={onPptxShapePicked} />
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
  if (item.restricted) {
    return (
      <>
        <p className="text-[13px] text-[var(--muted)]">{accessText("denied")}</p>
        <ApprovalButtons item={item} codeAction={false} onApprove={onApprove} />
      </>
    );
  }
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
      {item.reviewerNote && <p className="mb-1.5 text-[13px] text-[var(--muted)]">{item.reviewerNote}</p>}
      {askedLine && <p className="mb-1.5 text-[13px] text-[var(--muted)]">{askedLine}</p>}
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
              ? chat("codeWarning")
              : isShellCommand
                ? chat("commandWarning")
                : <ScriptIsolationNote />}
          </div>
        </div>
      ) : (
        <ArgLines args={item.arguments} />
      )}
      <ApprovalButtons item={item} codeAction={codeAction} onApprove={onApprove} />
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
      {!item.restricted && (
        <button
          type="button"
          className="rounded-md bg-[var(--accent)] px-3 py-1 text-sm text-[var(--accent-fg)]"
          onClick={() => onApprove(item.id, true)}
        >
          {chat("approve")}
        </button>
      )}
      {codeAction && (
        <button
          type="button"
          className="rounded-md border border-[var(--border)] px-3 py-1 text-sm"
          onClick={() => onApprove(item.id, true, "task")}
        >
          {chat("taskAllow")}
        </button>
      )}
      {!item.restricted && item.allowSimilar && (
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
        {chat("denyAction")}
      </button>
    </div>
  );
}
