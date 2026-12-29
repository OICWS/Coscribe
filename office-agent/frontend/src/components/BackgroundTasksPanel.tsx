import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useDockPanel } from "./dock";
import { formatElapsed, formatTokenCount } from "../lib/format";
import {
  type BackgroundEntry,
  entryId,
  entryLabel,
  isEntryActive,
  loadBackgroundEntries,
  scriptOutcome,
} from "../lib/backgroundTasks";
import {
  clearFinishedBackgroundScripts,
  clearFinishedSubAgents,
  getBackgroundScriptLog,
  getSubAgentTranscript,
  stopBackgroundScript,
  stopSubAgentTask,
} from "../lib/rest";
import { runDuration } from "../lib/runLabels";
import { followUpOf, orderFollowUps } from "../lib/subagentOrder";
import { summarizeItemParts } from "../lib/transcriptGrouping";
import { historyToItems, type LogItem } from "../state/reducer";
import type { ApprovalScope, BackgroundScriptLog, BackgroundScriptTask, SubAgentTask } from "../types/session";
import { TranscriptItems } from "./ChatLog";
import {
  AlertCircleIcon,
  ArrowLeftIcon,
  CheckCircleIcon,
  ChevronRightIcon,
  ClockIcon,
  StopIcon,
  TrashIcon,
  XCircleIcon,
} from "./icons";

// A fallback: a running session nudges the panel with "subagents_changed" or
// "background_tasks_changed".
const POLL_INTERVAL_MS = 5000;
// A running script's output is what its viewer is waiting for.
const LOG_POLL_INTERVAL_MS = 2000;

const isActive = (task: SubAgentTask) => task.status === "running" || task.status === "needs_approval";

function modelLabel(model: string): string {
  return model.includes(":") ? model.split(":", 2)[1] : model;
}

/** What it's doing now, in a word or two: "Writing", "Searching the web". */
function activity(task: SubAgentTask): string | null {
  if (task.status === "needs_approval") return null;
  if (!task.last_tool) return "Thinking";
  const parts = summarizeItemParts(
    { id: task.task_id, kind: "tool", toolName: task.last_tool.tool_name, arguments: task.last_tool.arguments },
    true,
  );
  return parts.verb;
}

function Facts({ task, children }: { task: SubAgentTask; children?: ReactNode }) {
  const facts = [
    modelLabel(task.model),
    `${formatTokenCount(task.tokens)} tokens`,
    `${task.tool_uses} tool ${task.tool_uses === 1 ? "use" : "uses"}`,
  ].filter(Boolean);
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 text-[13px] text-[var(--muted)]">
      {facts.map((fact) => (
        <span key={fact} className="tabular-nums">
          {fact}
        </span>
      ))}
      {children}
    </div>
  );
}

function StopButton({ onStop, busy }: { onStop: () => void; busy: boolean }) {
  return (
    <button
      type="button"
      title="Stop"
      aria-label="Stop"
      disabled={busy}
      className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-[var(--border)] bg-[var(--bg)] text-[var(--fg)] hover:bg-[var(--panel-bg)] disabled:opacity-40"
      onClick={(event) => {
        event.stopPropagation();
        onStop();
      }}
    >
      <StopIcon className="h-3 w-3" />
    </button>
  );
}

/** Which task a follow-up carries on from. */
function FollowUpNote({ of }: { of: string }) {
  return <span className="min-w-0 truncate text-xs text-[var(--muted)]">Follow-up to “{of}”</span>;
}

function RunningCard({
  entry,
  followsUp,
  now,
  busy,
  onStop,
  onOpen,
}: {
  entry: BackgroundEntry;
  followsUp: string | null;
  now: number;
  busy: boolean;
  onStop: () => void;
  onOpen: () => void;
}) {
  const task = entry.task;
  const doing = entry.kind === "agent" ? activity(entry.task) : null;
  const viewLabel =
    entry.kind === "script" ? "View output" : entry.task.status === "needs_approval" ? "Review" : "View transcript";
  const view = (
    <button type="button" className="text-[var(--accent)] hover:underline" onClick={onOpen}>
      {viewLabel}
    </button>
  );
  return (
    <div className="flex flex-col gap-1.5 rounded-xl bg-[var(--card-bg)] px-3.5 py-3 [overflow-wrap:anywhere]">
      <div className="flex items-start justify-between gap-3">
        <span className="min-w-0 text-[15px] leading-snug">{task.description}</span>
        <StopButton onStop={onStop} busy={busy} />
      </div>
      {followsUp && <FollowUpNote of={followsUp} />}
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-[var(--muted)]">
        <span>{entryLabel(entry)}</span>
        <span className="tabular-nums">{formatElapsed(now - new Date(task.started_at).getTime())}</span>
        {entry.kind === "agent" && entry.task.status === "needs_approval" && (
          <span className="flex items-center gap-1 font-medium text-[var(--warning)]">
            <AlertCircleIcon className="h-3.5 w-3.5" />
            Needs your approval
          </span>
        )}
      </div>
      {entry.kind === "agent" ? (
        <Facts task={entry.task}>
          {doing && <span className="shimmer-text">{doing}</span>}
          {view}
        </Facts>
      ) : (
        <div className="flex items-center gap-2 text-[13px]">{view}</div>
      )}
    </div>
  );
}

function FinishedRow({
  entry,
  followsUp,
  onOpen,
}: {
  entry: BackgroundEntry;
  followsUp: string | null;
  onOpen: () => void;
}) {
  const task = entry.task;
  const duration = runDuration(task);
  const icon =
    task.status === "succeeded" ? (
      <CheckCircleIcon className="h-3.5 w-3.5 text-[var(--muted)]" />
    ) : task.status === "failed" || task.status === "timed_out" ? (
      <XCircleIcon className="h-3.5 w-3.5 text-[var(--danger)]" />
    ) : (
      <StopIcon className="h-3.5 w-3.5 text-[var(--muted)]" />
    );
  return (
    <button
      type="button"
      className="flex w-full min-w-0 flex-col gap-1 rounded-xl px-3.5 py-2.5 text-left hover:bg-[var(--card-bg)]"
      onClick={onOpen}
    >
      <span className="flex w-full min-w-0 items-center gap-2">
        {icon}
        <span className="min-w-0 flex-1 truncate text-sm">{task.description}</span>
        {duration !== null && task.finished_at && (
          <span
            className="shrink-0 text-xs tabular-nums text-[var(--muted)]"
            title={`Finished at ${new Date(task.finished_at).toLocaleString()}`}
          >
            {duration}
          </span>
        )}
      </span>
      {followsUp && (
        <span className="flex pl-[22px]">
          <FollowUpNote of={followsUp} />
        </span>
      )}
      <span className="pl-[22px]">
        {entry.kind === "agent" ? (
          <Facts task={entry.task} />
        ) : (
          <span className="text-[13px] text-[var(--muted)]">
            {entryLabel(entry)} · {scriptOutcome(entry.task)}
          </span>
        )}
      </span>
    </button>
  );
}

/** The delegated prompt, folded to a few lines until asked for. */
function PromptBox({ prompt }: { prompt: string }) {
  const [expanded, setExpanded] = useState(false);
  const [overflows, setOverflows] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (el) setOverflows(el.scrollHeight > el.clientHeight + 2);
  }, [prompt]);
  return (
    <div className="rounded-xl bg-[var(--card-bg)] px-4 py-3 text-sm leading-relaxed">
      <div
        ref={ref}
        className={`relative whitespace-pre-wrap [overflow-wrap:anywhere] ${expanded ? "" : "max-h-40 overflow-hidden"}`}
      >
        {prompt}
        {!expanded && overflows && (
          <div className="pointer-events-none absolute inset-x-0 bottom-0 h-12 bg-gradient-to-t from-[var(--card-bg)] to-transparent" />
        )}
      </div>
      {(overflows || expanded) && (
        <button
          type="button"
          className="mt-2 text-[13px] text-[var(--muted)] hover:text-[var(--fg)]"
          onClick={() => setExpanded((v) => !v)}
        >
          {expanded ? "Show less" : "Show more"}
        </button>
      )}
    </div>
  );
}

function approvalItem(task: SubAgentTask): LogItem | null {
  const pending = task.pending_approval;
  if (!pending) return null;
  return {
    id: pending.id,
    kind: "approval",
    toolName: pending.tool_name,
    arguments: pending.arguments,
    status: "pending",
    beforePreview: pending.before_preview,
    afterPreview: pending.after_preview,
  };
}

/** The transcript can arrive after the panel opens. A poll or a tab switch
 * must not pull the reader back down to an approval they already saw. */
function useApprovalReveal(hidden: boolean, approval: string | undefined, request: number | undefined) {
  const root = useRef<HTMLDivElement>(null);
  const revealed = useRef<{ approval: string; request?: number } | null>(null);
  useLayoutEffect(() => {
    if (hidden || !approval || !root.current) return;
    if (revealed.current?.approval === approval && (request === undefined || revealed.current.request === request)) return;
    const card = Array.from(root.current.querySelectorAll<HTMLElement>("[data-waiting]"))
      .find((node) => node.dataset.waiting === approval);
    if (!card) return;
    card.scrollIntoView({ block: "start", inline: "nearest" });
    revealed.current = { approval, request };
  }, [hidden, approval, request]);
  return root;
}

function SubAgentDetail({
  taskId,
  refreshKey,
  focusRequest,
  busy,
  onStop,
  onApprove,
}: {
  taskId: string;
  refreshKey: number;
  focusRequest?: number;
  busy: boolean;
  onStop: (task: SubAgentTask) => void;
  onApprove: (id: string, approved: boolean, scope?: ApprovalScope) => void;
}) {
  const [task, setTask] = useState<SubAgentTask | null>(null);
  const [items, setItems] = useState<LogItem[]>([]);
  const [answered, setAnswered] = useState<string | null>(null);

  const { hidden } = useDockPanel();
  const detail = useApprovalReveal(hidden, task?.pending_approval?.id, focusRequest);
  useEffect(() => {
    if (hidden) return;
    let cancelled = false;
    const refresh = () =>
      getSubAgentTranscript(taskId).then((res) => {
        if (cancelled || !res.task) return;
        setTask(res.task);
        setItems(historyToItems(res.entries).filter((item) => item.kind !== "user"));
      });
    refresh();
    const timer = setInterval(refresh, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [hidden, taskId, refreshKey]);

  if (!task) return null;
  const pending = approvalItem(task);
  const shown = pending && pending.id !== answered ? [...items, pending] : items;
  return (
    <div ref={detail} className="flex flex-col gap-4 px-4 pb-6 pt-3">
      <div className="flex items-center justify-between gap-3 text-[13px] text-[var(--muted)]">
        <span>
          Model <span className="text-[var(--fg)]">{task.model}</span>
          {task.background ? " · in the background" : ""}
        </span>
        {isActive(task) && <StopButton onStop={() => onStop(task)} busy={busy} />}
      </div>
      <PromptBox prompt={task.prompt} />
      {shown.length === 0 && isActive(task) && <p className="shimmer-text text-sm">Starting</p>}
      <TranscriptItems
        items={shown}
        live={isActive(task)}
        onApprove={(id, approved, scope) => {
          setAnswered(id);
          onApprove(id, approved, scope);
        }}
      />
      {task.status === "failed" && task.error && (
        <p
          role="alert"
          className="rounded-lg bg-[color-mix(in_srgb,var(--danger)_10%,transparent)] px-3 py-2 text-sm text-[var(--danger)]"
        >
          {task.error}
        </p>
      )}
      {task.status === "stopped" && <p className="text-sm text-[var(--muted)]">Stopped before it finished.</p>}
    </div>
  );
}

function ScriptDetail({
  taskId,
  refreshKey,
  busy,
  onStop,
}: {
  taskId: string;
  refreshKey: number;
  busy: boolean;
  onStop: (task: BackgroundScriptTask) => void;
}) {
  const [log, setLog] = useState<BackgroundScriptLog | null>(null);
  const running = log?.task.status === "running";
  const outputRef = useRef<HTMLPreElement>(null);
  const atEnd = useRef(true);

  // A growing log is read at its end, unless the reader scrolled up to look.
  useLayoutEffect(() => {
    const el = outputRef.current;
    if (el && atEnd.current) el.scrollTop = el.scrollHeight;
  }, [log?.output]);

  const { hidden } = useDockPanel();
  useEffect(() => {
    if (hidden) return;
    let cancelled = false;
    const refresh = () =>
      getBackgroundScriptLog(taskId)
        .then((res) => {
          if (!cancelled && res.task) setLog(res);
        })
        .catch(() => {});
    refresh();
    const timer = setInterval(refresh, running ? LOG_POLL_INTERVAL_MS : POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [hidden, taskId, refreshKey, running]);

  if (!log) return null;
  const { task, output } = log;
  return (
    <div className="flex flex-col gap-4 px-4 pb-6 pt-3">
      <div className="flex items-center justify-between gap-3 text-[13px] text-[var(--muted)]">
        <span>
          {task.language === "shell" ? "Command" : `${task.language === "node" ? "Node" : "Python"} script`} ·{" "}
          <span className="text-[var(--fg)]">{scriptOutcome(task)}</span>
        </span>
        {running && <StopButton onStop={() => onStop(task)} busy={busy} />}
      </div>
      {task.note && <p className="text-sm text-[var(--muted)]">{task.note}</p>}
      <pre
        ref={outputRef}
        aria-label="Output"
        onScroll={(e) => {
          const el = e.currentTarget;
          atEnd.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48;
        }}
        className="max-h-[70vh] overflow-auto whitespace-pre-wrap rounded-xl border border-[var(--border)] bg-[var(--bg)] px-4 py-3 font-mono text-[13px] leading-relaxed [overflow-wrap:anywhere]"
      >
        {output || (running ? "No output yet." : "No output.")}
      </pre>
    </div>
  );
}

/** `entries` (newest first) with each follow-up next to the task it carries on from. */
function orderEntries(entries: BackgroundEntry[]): BackgroundEntry[] {
  const byId = new Map(entries.map((entry) => [entryId(entry), entry]));
  return orderFollowUps(entries.map((entry) => entry.task)).map((task) => byId.get(task.task_id)!);
}

function useEntries(threadId: string, refreshKey: number, hidden: boolean) {
  const [entries, setEntries] = useState<BackgroundEntry[]>([]);
  const entriesRef = useRef<BackgroundEntry[]>([]);
  useLayoutEffect(() => {
    entriesRef.current = entries;
  }, [entries]);
  useEffect(() => {
    if (hidden) return;
    let cancelled = false;
    const refresh = () =>
      loadBackgroundEntries(threadId, entriesRef.current).then((list) => {
        if (!cancelled) setEntries(list);
      });
    refresh();
    const timer = setInterval(refresh, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [threadId, refreshKey, hidden]);

  const refresh = () => loadBackgroundEntries(threadId, entriesRef.current).then(setEntries);
  return [entries, refresh] as const;
}

interface BackgroundTasksPanelProps {
  threadId: string;
  /** Bumped when the session reports a change, to refresh now. */
  refreshKey: number;
  /** A run to open, e.g. one that just asked for approval. */
  focusTaskId: string | null;
  /** Repeated jumps to the same approval have the same task id. */
  focusRequest?: number;
  onBack?: () => void;
  onApprove: (id: string, approved: boolean, scope?: ApprovalScope) => void;
}

/** What this conversation runs in the background: the running ones as cards
 * (a sub-agent's model, tokens and tool uses; a script's time, a Stop button),
 * the finished ones folded away. Open a sub-agent for its prompt and transcript,
 * drawn like the chat, where its approvals are answered; open a script for its
 * output. */
export function BackgroundTasksPanel({
  threadId,
  refreshKey,
  focusTaskId,
  focusRequest,
  onBack,
  onApprove,
}: BackgroundTasksPanelProps) {
  const dock = useDockPanel();
  const [entries, refresh] = useEntries(threadId, refreshKey, dock.hidden);
  const [selection, setSelection] = useState({ openId: focusTaskId, focusTaskId, focusRequest });
  const [showFinished, setShowFinished] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const { openId } = selection;
  const setOpenId = (id: string | null) => setSelection({ openId: id, focusTaskId, focusRequest });
  if (focusTaskId !== selection.focusTaskId || focusRequest !== selection.focusRequest) {
    setOpenId(focusTaskId ?? openId);
  }

  const stop = async (entry: BackgroundEntry) => {
    setBusyId(entryId(entry));
    try {
      await (entry.kind === "agent" ? stopSubAgentTask : stopBackgroundScript)(entryId(entry));
      await refresh();
    } finally {
      setBusyId(null);
    }
  };

  const clearFinished = async () => {
    await Promise.all([clearFinishedSubAgents(threadId), clearFinishedBackgroundScripts(threadId).catch(() => null)]);
    await refresh();
  };

  const opened = openId ? entries.find((entry) => entryId(entry) === openId) : undefined;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div hidden={dock.tabbed && !openId} className="flex h-12 shrink-0 items-center gap-2 px-3" {...dock.headerProps}>
        {openId && (
          <button
            type="button"
            title="All background tasks"
            aria-label="All background tasks"
            className="flex h-7 w-7 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
            onClick={() => { setOpenId(null); onBack?.(); }}
          >
            <ArrowLeftIcon className="h-4 w-4" />
          </button>
        )}
        <span className="min-w-0 flex-1 truncate px-1 text-[15px]">
          {openId ? (opened?.task.description ?? "Background task") : "Background tasks"}
        </span>
        {dock.controls}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {openId ? (
          opened?.kind === "script" ? (
            <ScriptDetail
              key={openId}
              taskId={openId}
              refreshKey={refreshKey}
              busy={busyId === openId}
              onStop={() => stop(opened)}
            />
          ) : (
            <SubAgentDetail
              key={openId}
              taskId={openId}
              refreshKey={refreshKey}
              busy={busyId === openId}
              focusRequest={openId === focusTaskId ? focusRequest : undefined}
              onStop={(task) => stop({ kind: "agent", task })}
              onApprove={onApprove}
            />
          )
        ) : (
          <TaskList
            entries={entries}
            busyId={busyId}
            onStop={stop}
            onOpen={setOpenId}
            showFinished={showFinished}
            toggleFinished={() => setShowFinished((v) => !v)}
            clearFinished={clearFinished}
          />
        )}
      </div>
    </div>
  );
}

function TaskSummary({ waiting, running, finished, onOpen }: {
  waiting: BackgroundEntry[];
  running: number;
  finished: BackgroundEntry[];
  onOpen: (id: string) => void;
}) {
  const completed = finished.filter(({ task }) => task.status === "succeeded").length;
  const failed = finished.filter(({ task }) => task.status === "failed" || task.status === "timed_out").length;
  const stopped = finished.length - completed - failed;
  const counts = [
    { count: running, label: "running", Icon: ClockIcon, color: "text-[var(--accent)]" },
    { count: completed, label: "completed", Icon: CheckCircleIcon, color: "text-[var(--success)]" },
    { count: failed, label: "failed", Icon: XCircleIcon, color: "text-[var(--danger)]" },
    { count: stopped, label: "stopped", Icon: StopIcon, color: "text-[var(--muted)]" },
  ];
  return (
    <div role="group" aria-label="Task status" className="flex flex-col gap-2 pt-3 text-[13px] tabular-nums">
      {waiting.length > 0 && (
        <button
          type="button"
          className="flex items-center gap-2 rounded-lg bg-[var(--warning)]/10 px-3 py-2 text-left font-medium hover:bg-[var(--warning)]/15"
          onClick={() => onOpen(entryId(waiting[0]))}
        >
          <AlertCircleIcon className="h-4 w-4 shrink-0 text-[var(--warning)]" />
          <span className="flex-1">{waiting.length} waiting for approval</span>
          Review
          <ChevronRightIcon className="h-3.5 w-3.5 shrink-0" />
        </button>
      )}
      {counts.some(({ count }) => count > 0) && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-1 pb-1 text-[var(--muted)]">
          {counts.map(({ count, label, Icon, color }) => count > 0 && (
            <span key={label} className="flex items-center gap-1">
              <Icon className={`h-3.5 w-3.5 ${color}`} />
              {count} {label}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

function TaskList({ entries, busyId, onOpen, onStop, showFinished, toggleFinished, clearFinished }: {
  entries: BackgroundEntry[];
  busyId: string | null;
  onOpen: (id: string) => void;
  onStop: (entry: BackgroundEntry) => void;
  showFinished: boolean;
  toggleFinished: () => void;
  clearFinished: () => void;
}) {
  const { hidden, tabbed } = useDockPanel();
  const [now, setNow] = useState(() => Date.now());
  const allTasks = entries.map((entry) => entry.task);
  const active = orderEntries(entries.filter(isEntryActive).reverse());
  const finished = orderEntries(entries.filter((entry) => !isEntryActive(entry)).reverse());
  // The first Review link and the notification should open the same, oldest pending task.
  const waiting = entries.filter(({ task }) => task.status === "needs_approval");
  const running = tabbed ? [...waiting, ...active.filter(({ task }) => task.status === "running")] : active;
  useEffect(() => {
    if (hidden || running.length === 0) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [running.length, hidden]);

  return (
    <div className="flex flex-col gap-2 px-3 pb-4">
      {entries.length === 0 && (
        <p className="px-3 py-8 text-center text-sm text-[var(--muted)]">
          Sub-agents, scripts and commands this conversation runs in the background show up here.
        </p>
      )}
      {tabbed && entries.length > 0 && (
        <TaskSummary waiting={waiting} running={running.length - waiting.length} finished={finished} onOpen={onOpen} />
      )}
      {running.length > 0 && (
        <>
          {!tabbed && <h3 className="px-1 pt-1 text-sm text-[var(--muted)]">Running</h3>}
          {running.map((entry) => (
            <RunningCard
              key={entryId(entry)}
              entry={entry}
              followsUp={followUpOf(entry.task, allTasks)}
              now={now}
              busy={busyId === entryId(entry)}
              onStop={() => onStop(entry)}
              onOpen={() => onOpen(entryId(entry))}
            />
          ))}
        </>
      )}
      {finished.length > 0 && (
        <div className="mt-1 flex flex-col">
          <div className="flex items-center justify-between gap-2">
            <button
              type="button"
              aria-expanded={showFinished}
              className="flex items-center gap-1 rounded-md px-1 py-1 text-sm text-[var(--muted)] hover:text-[var(--fg)]"
              onClick={toggleFinished}
            >
              Finished {finished.length}
              <ChevronRightIcon
                className={`h-3.5 w-3.5 transition-transform motion-reduce:transition-none ${showFinished ? "rotate-90" : ""}`}
              />
            </button>
            <button
              type="button"
              title="Clear finished"
              aria-label="Clear finished"
              className="flex h-7 w-7 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
              onClick={clearFinished}
            >
              <TrashIcon className="h-4 w-4" />
            </button>
          </div>
          {showFinished &&
            finished.map((entry) => (
              <FinishedRow
                key={entryId(entry)}
                entry={entry}
                followsUp={followUpOf(entry.task, allTasks)}
                onOpen={() => onOpen(entryId(entry))}
              />
            ))}
        </div>
      )}
    </div>
  );
}
