import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { deliverables, EMPTY_OUTPUTS, type DeliveryEvidence } from "../lib/taskDeliverables";
import { useDockPanel } from "./dock";
import { TaskPanelSection as Section } from "./TaskPanelSection";
import {
  acceptWorkspaceNotes,
  getThreadActivity,
  openThreadFile,
  rereadFolderBrief,
  threadFileDownloadUrl,
} from "../lib/rest";
import { formatRunTime, runSourceLabel } from "../lib/runLabels";
import { toolLabel } from "../lib/toolLabels";
import { primaryButton } from "../lib/formStyles";
import { ruleSentence } from "../lib/folderRules";
import type { ScheduledRun, ScheduledTask } from "../types/settings";
import { ApprovalCounts, Chip, ContextGroup, hasApprovals } from "./contextParts";
import type {
  ActivityFile,
  ActivityToolUse,
  FolderBrief,
  ThreadActivity,
  WorkspaceNotes,
} from "../types/session";
import type { ProgressItem, ProgressStatus } from "../lib/workflowProgress";
import {
  CheckIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  CloseIcon,
  DownloadIcon,
  FolderIcon,
  WorkflowIcon,
} from "./icons";
import { RunStatusIcon } from "./RunStatusIcon";

// Coalesces the burst of tool results a single model step can produce.
const REFRESH_DEBOUNCE_MS = 500;
// A brief is written in the background after a folder is attached; nothing else signals it.
const BRIEF_POLL_MS = 3000;

interface TaskPanelProps {
  threadId: string;
  title: string;
  /** Set when this conversation is a scheduled run. */
  task: ScheduledTask | null;
  run: ScheduledRun | null;
  /** A workflow run's steps, shown as Progress in place of the plan. */
  workflowSteps: ProgressItem[] | null;
  /** Changes whenever the conversation may have done something new. */
  refreshSignal: string;
  delivery: DeliveryEvidence;
  onOpenTask: (task: ScheduledTask) => void;
  /** Offered once the conversation has used tools; absent on a run. */
  onSaveAsWorkflow?: () => void;
  /** A reply is still being written, so the conversation isn't settled. */
  busy?: boolean;
  /** Shows a file in the viewer panel; files it can't show open in their own app. */
  onView?: (path: string) => boolean;
  /** Opens the Plan panel, which then shows the task list instead of Progress here. */
  onOpenPlan?: () => void;
}

/** What the conversation did, fetched again a moment after each signal. */
function useThreadActivity(threadId: string, refreshSignal: string) {
  const [activity, setActivity] = useState<ThreadActivity | null>(null);
  const [failed, setFailed] = useState(false);
  const [briefPoll, setBriefPoll] = useState(0);
  const requestRef = useRef(0);

  useEffect(() => {
    const request = ++requestRef.current;
    const timer = window.setTimeout(() => {
      getThreadActivity(threadId)
        .then((next) => {
          if (request !== requestRef.current) return;
          setActivity(next);
          setFailed(false);
        })
        .catch(() => {
          if (request === requestRef.current) setFailed(true);
        });
    }, REFRESH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [threadId, refreshSignal, briefPoll]);

  const briefWriting = activity?.folders?.some((folder) => folder.writing) ?? false;
  useEffect(() => {
    if (!briefWriting) return;
    const timer = window.setTimeout(() => setBriefPoll((n) => n + 1), BRIEF_POLL_MS);
    return () => window.clearTimeout(timer);
  }, [briefWriting, activity]);

  const rereadBrief = useCallback(
    async (path: string) => {
      const written = await rereadFolderBrief(threadId, path);
      setActivity((prev) =>
        prev && { ...prev, folders: prev.folders?.map((folder) => (folder.path === path ? { ...folder, ...written } : folder)) },
      );
    },
    [threadId],
  );
  const acceptNotes = useCallback(
    async (path: string) => {
      const { workspace } = await acceptWorkspaceNotes(threadId, path);
      setActivity((prev) =>
        prev && { ...prev, folders: prev.folders?.map((folder) => (folder.path === path ? { ...folder, workspace } : folder)) },
      );
    },
    [threadId],
  );
  const retry = () => {
    setFailed(false);
    setBriefPoll((n) => n + 1);
  };
  return { activity, failed, retry, rereadBrief, acceptNotes };
}

/** A late activity response or file action belongs to its original conversation. */
export function TaskPanel(props: TaskPanelProps) {
  return <ThreadTaskPanel key={props.threadId} {...props} />;
}

function ThreadTaskPanel(props: TaskPanelProps) {
  const { threadId, workflowSteps, refreshSignal, delivery, onSaveAsWorkflow, busy = false, onView, onOpenPlan } = props;
  const { activity, failed, retry, rereadBrief, acceptNotes } = useThreadActivity(threadId, refreshSignal);
  const [fileError, setFileError] = useState<string | null>(null);

  useEffect(() => {
    if (!fileError) return;
    const timer = window.setTimeout(() => setFileError(null), 6000);
    return () => window.clearTimeout(timer);
  }, [fileError]);

  const openFile = useCallback(
    async (file: ActivityFile, reveal: boolean) => {
      if (!reveal && onView?.(file.path)) return;
      const error = await openThreadFile(threadId, file.path, reveal).catch(() => `Couldn't open ${file.name}.`);
      setFileError(error);
    },
    [threadId, onView],
  );

  const { tabbed } = useDockPanel();
  const progressItems = workflowSteps ?? activity?.tasks;
  const outputs = activity && deliverables(activity, delivery);
  const context = activity ? contextCount(activity) : undefined;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <TaskHeader {...props} />
      <div className="min-h-0 flex-1 overflow-y-auto [overflow-wrap:anywhere]">
        {tabbed && failed ? (
          <div role="alert" className="flex items-center justify-between gap-2 border-t border-[var(--border)] px-4 py-2 text-xs">
            {activity ? "Couldn’t refresh task details." : "Couldn’t load task details."}
            <button type="button" onClick={retry} className="rounded px-2 py-1 font-medium text-[var(--accent-ink)] hover:bg-[var(--accent-soft)]">Retry</button>
          </div>
        ) : tabbed && !activity && <p role="status" className="px-4 pb-3 text-xs text-[var(--muted)]">Loading task details…</p>}
        <Section id="progress" count={progressItems?.length} done={progressItems?.filter((t) => t.status === "completed").length}>
          <ProgressSection tasks={progressItems?.length ? progressItems : null} steps={workflowSteps} onOpenPlan={onOpenPlan} />
        </Section>

        <Section id="outputs" count={outputs?.length}>
          {outputs && outputs.length > 0 ? (
            <ul className="-mx-2 flex flex-col">
              {outputs.map((file) => (
                <FileRow key={file.path} file={file} threadId={threadId} onOpen={openFile} />
              ))}
            </ul>
          ) : (
            <EmptyState art={<OutputsArt />} text={EMPTY_OUTPUTS} />
          )}
        </Section>

        <Section id="context" count={context}>
          {activity && context ? (
            <ContextView activity={activity} threadId={threadId} onOpen={openFile} onReread={rereadBrief} onAcceptNotes={acceptNotes} />
          ) : (
            <EmptyState art={<ContextArt />} text="Track tools and referenced files used in this task." />
          )}
        </Section>
      </div>

      {fileError && <p role="alert" className="px-4 py-2 text-xs text-[var(--danger)] [overflow-wrap:anywhere]">{fileError}</p>}
      {onSaveAsWorkflow && activity && activity.tools.length > 0 && (
        <div className="border-t border-[var(--border)] px-4 py-3">
          <button
            type="button"
            disabled={busy}
            title={busy ? "Wait for the reply to finish" : undefined}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-[var(--border)] px-3 py-2 text-sm font-medium hover:border-[var(--border-hover)] hover:bg-[var(--card-bg)] disabled:pointer-events-none disabled:opacity-50"
            onClick={onSaveAsWorkflow}
          >
            <WorkflowIcon className="h-4 w-4 text-[var(--muted)]" />
            Save as workflow
          </button>
          <p className="mt-1.5 text-center text-xs text-[var(--muted)]">
            Turn what this conversation did into fixed steps you can rerun.
          </p>
        </div>
      )}
    </div>
  );
}

function TaskHeader({ title, task, run, onOpenTask }: TaskPanelProps) {
  const dock = useDockPanel();
  return (
    <div className="px-4 pb-3 pt-3.5" {...dock.headerProps}>
      <div className="flex items-center gap-1">
        <div className="min-w-0 flex-1">
          {task ? (
            <button
              type="button"
              className="group flex max-w-full items-center gap-1 text-left text-sm font-medium"
              onClick={() => onOpenTask(task)}
              title="Task details"
            >
              <span className="truncate">{task.name}</span>
              <ChevronRightIcon className="h-3.5 w-3.5 shrink-0 text-[var(--muted)] transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none" />
            </button>
          ) : (
            <div className="truncate text-sm font-medium">{title}</div>
          )}
        </div>
        <div className="-my-1 -mr-2 flex shrink-0 items-center gap-0.5">{dock.controls}</div>
      </div>
      {run && (
        <div className="mt-2.5 flex items-center gap-2 rounded-lg bg-[var(--card-bg)] px-2.5 py-2 text-[13px]">
          <RunStatusIcon status={run.status} />
          <span className="min-w-0 truncate">
            Run · {formatRunTime(run.started_at)}
            <span className="text-[var(--muted)]"> · {runSourceLabel(run)}</span>
          </span>
        </div>
      )}
    </div>
  );
}

function EmptyState({ art, text }: { art: ReactNode; text: string }) {
  if (useDockPanel().tabbed) return <p className="text-[13px] text-[var(--muted)]">{text}</p>;
  return (
    <div>
      {art}
      <p className="mt-3 text-xs text-[var(--muted)]">{text}</p>
    </div>
  );
}

// -- Progress ---------------------------------------------------------------

const DOT_SIZE = { md: "h-5 w-5", sm: "h-4 w-4" } as const;

function StepDot({ status, size = "md" }: { status: ProgressStatus; size?: keyof typeof DOT_SIZE }) {
  const box = `${DOT_SIZE[size]} flex shrink-0 items-center justify-center rounded-full`;
  if (status === "failed") {
    return (
      <span
        className={box}
        style={{ color: "var(--danger)", backgroundColor: "color-mix(in srgb, var(--danger) 16%, transparent)" }}
      >
        <CloseIcon className={size === "md" ? "h-3 w-3" : "h-2.5 w-2.5"} strokeWidth={3} />
      </span>
    );
  }
  if (status === "completed") {
    return (
      <span className={`${box} border border-[var(--border-hover)] text-[var(--muted)]`}>
        <CheckIcon className={size === "md" ? "h-3 w-3" : "h-2.5 w-2.5"} />
      </span>
    );
  }
  if (status === "in_progress") {
    return (
      <span className={`${box} border border-[var(--border-hover)]`}>
        <span
          className={`${size === "md" ? "h-3 w-3" : "h-2.5 w-2.5"} animate-spin rounded-full border-[1.5px] border-[var(--border)] border-t-[var(--accent)] motion-reduce:animate-none`}
        />
      </span>
    );
  }
  return <span className={`${box} bg-[var(--card-bg)]`} />;
}

const STEP_TEXT_CLASS: Record<ProgressStatus, string> = {
  pending: "",
  in_progress: "font-medium",
  completed: "text-[var(--muted)]",
  failed: "font-medium text-[var(--danger)]",
};

/** Progress: the task list's summary and a way into the Plan panel, which shows the list itself. */
function ProgressSection({ tasks, steps, onOpenPlan }: { tasks: ProgressItem[] | null; steps: ProgressItem[] | null; onOpenPlan?: () => void }) {
  const { tabbed } = useDockPanel();
  if (tasks && !steps && onOpenPlan) {
    const current = tasks.find((t) => t.status === "in_progress") ?? tasks.find((t) => t.status === "pending");
    if (tabbed) return (
      <button
        type="button"
        onClick={onOpenPlan}
        className="flex w-full items-start gap-2 rounded-lg bg-[var(--card-bg)] px-2.5 py-2 text-left text-[13px] hover:bg-[var(--accent-soft)]"
      >
        <span className="mt-0.5"><StepDot status={current?.status ?? "completed"} size="sm" /></span>
        <span className="min-w-0 flex-1">
          {current && <span className="sr-only">{current.status === "in_progress" ? "In progress" : "Up next"} </span>}
          <span className="line-clamp-2 font-medium" title={current?.content}>{current?.content ?? "Plan complete"}</span>
          <span className="mt-1 flex items-center gap-0.5 text-xs text-[var(--accent-ink)]">
            Open plan <ChevronRightIcon className="h-3 w-3" />
          </span>
        </span>
      </button>
    );
    return (
      <button
        type="button"
        className="flex w-full items-center justify-between gap-2 rounded-lg border border-[var(--border)] px-3 py-2 text-left text-[13px] hover:bg-[var(--card-bg)]"
        onClick={onOpenPlan}
      >
        <span className="tabular-nums text-[var(--muted)]">
          {tasks.filter((t) => t.status === "completed").length} of {tasks.length} done
        </span>
        <span>Open plan</span>
      </button>
    );
  }
  if (tasks) return <ProgressView tasks={tasks} unit={steps ? "steps" : undefined} />;
  return <EmptyState art={<ProgressArt />} text="See task progress for longer tasks." />;
}

function ProgressView({ tasks, unit }: { tasks: ProgressItem[]; unit?: string }) {
  const { tabbed, hidden } = useDockPanel();
  const done = tasks.filter((t) => t.status === "completed").length;
  const stopped = tasks.some((t) => t.status === "failed");
  const list = useRef<HTMLOListElement>(null);
  const current = tasks.findIndex((task) => task.status === "in_progress" || task.status === "failed");
  useLayoutEffect(() => {
    // Follow a new step inside this list without scrolling Outputs out of view.
    const box = list.current;
    if (!box || !tabbed || hidden || current < 0) return;
    const row = box.children[current] as HTMLElement;
    if (row.offsetTop < box.scrollTop || row.offsetTop + row.offsetHeight > box.scrollTop + box.clientHeight) {
      box.scrollTop = row.offsetTop - Math.max(0, (box.clientHeight - row.offsetHeight) / 2);
    }
  }, [current, tabbed, hidden]);
  return (
    <div>
      {!tabbed && <div className="flex flex-wrap items-center gap-y-2" aria-hidden="true">
        {tasks.map((task, index) => (
          <span key={task.id} className="flex items-center">
            {index > 0 && <span className="h-px w-2.5 bg-[var(--border-hover)]" />}
            <StepDot status={task.status} />
          </span>
        ))}
      </div>}
      <p hidden={tabbed && !stopped} className="mt-2.5 text-xs tabular-nums text-[var(--muted)]">
        {done} of {tasks.length} {unit ?? "done"}
        {stopped && " · stopped"}
      </p>
      <ol ref={list} className={`flex flex-col gap-1.5 ${tabbed ? "relative max-h-48 overflow-y-auto" : "mt-2"}`}>
        {tasks.map((task) => (
          <li key={task.id} aria-current={task.status === "in_progress" ? "step" : undefined} className="flex items-start gap-2 text-[13px] leading-5">
            <span className="mt-0.5">
              <span className="sr-only">{task.status.replace("_", " ")} </span>
              <StepDot status={task.status} size="sm" />
            </span>
            <span className={`min-w-0 ${STEP_TEXT_CLASS[task.status]}`}>{task.content}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

// -- Files --------------------------------------------------------------------

const FILE_KINDS: { extensions: string[]; color: string }[] = [
  { extensions: ["xlsx", "xls", "xlsm", "csv"], color: "var(--file-sheet)" },
  { extensions: ["docx", "doc", "md", "txt"], color: "var(--file-doc)" },
  { extensions: ["pptx", "ppt"], color: "var(--file-slides)" },
  { extensions: ["pdf"], color: "var(--file-pdf)" },
  { extensions: ["png", "jpg", "jpeg", "gif", "webp", "svg"], color: "var(--file-image)" },
];

function extensionOf(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
}

function FileBadge({ name, small }: { name: string; small?: boolean }) {
  const ext = extensionOf(name);
  const color = FILE_KINDS.find((k) => k.extensions.includes(ext))?.color ?? "var(--muted)";
  return (
    <span
      aria-hidden="true"
      className={`flex shrink-0 items-center justify-center rounded-md font-semibold uppercase tracking-wide ${small ? "h-6 w-6 text-[8px]" : "h-8 w-8 text-[9px]"}`}
      style={{ color, backgroundColor: `color-mix(in srgb, ${color} 14%, transparent)` }}
    >
      {ext.slice(0, 4) || "file"}
    </span>
  );
}

function folderOf(path: string): string {
  const slash = Math.max(path.lastIndexOf("/"), path.lastIndexOf("\\"));
  return slash > 0 ? path.slice(0, slash) : "";
}

function FileRow({
  file,
  threadId,
  onOpen,
  compact,
}: {
  file: ActivityFile;
  threadId: string;
  onOpen: (file: ActivityFile, reveal: boolean) => void;
  compact?: boolean;
}) {
  const parts = [file.action === "read" ? "Read" : "", folderOf(file.path)];
  if (!file.exists) parts.push("No longer on disk");
  else if (file.modified_at && !compact) {
    parts.push(`${file.action === "created" ? "Created" : "Edited"} ${formatRunTime(file.modified_at)}`);
  }
  const subtitle = parts.filter(Boolean).join(" · ");
  const iconButton =
    "flex h-7 w-7 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--bg)] hover:text-[var(--fg)]";
  return (
    <li className="group relative">
      <button
        type="button"
        disabled={!file.exists}
        title={file.openable ? `Open ${file.name}` : `Show ${file.name} in its folder`}
        className="flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left hover:bg-[var(--card-bg)] focus-visible:bg-[var(--card-bg)] disabled:opacity-50 disabled:hover:bg-transparent"
        onClick={() => onOpen(file, !file.openable)}
      >
        <FileBadge name={file.name} small={compact} />
        <span className="min-w-0 flex-1 pr-14">
          <span className="block truncate text-[13px]">{file.name}</span>
          {subtitle && <span className="block truncate text-xs text-[var(--muted)]">{subtitle}</span>}
        </span>
      </button>
      {file.exists && (
        <span className="absolute right-1.5 top-1/2 flex -translate-y-1/2 items-center opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100 motion-reduce:transition-none">
          <button
            type="button"
            className={iconButton}
            title="Show in folder"
            aria-label={`Show ${file.name} in folder`}
            onClick={() => onOpen(file, true)}
          >
            <FolderIcon className="h-3.5 w-3.5" />
          </button>
          <a
            className={iconButton}
            href={threadFileDownloadUrl(threadId, file.path)}
            download={file.name}
            title="Download"
            aria-label={`Download ${file.name}`}
          >
            <DownloadIcon className="h-3.5 w-3.5" />
          </a>
        </span>
      )}
    </li>
  );
}

// -- Context ------------------------------------------------------------------

function contextCount(activity: ThreadActivity): number {
  return activity.references.length + activity.tools.length + activity.connectors.length +
    activity.skills.length + Number(hasApprovals(activity)) + shownBriefs(activity).length;
}

/** A folder without a brief (empty, or the side model failed) shows nothing rather than a blank. */
function shownBriefs(activity: ThreadActivity): FolderBrief[] {
  return (activity.folders ?? []).filter((folder) => folder.brief || folder.writing || folder.workspace);
}

function count(n: number, noun: string): string {
  return n === 1 ? `1 ${noun}` : `${n} ${noun}s`;
}

function notesSummary(notes: WorkspaceNotes): string {
  const parts = [
    notes.notes && "its own notes",
    notes.skills.length > 0 && count(notes.skills.length, "skill"),
    notes.settings && "settings",
    notes.connectors.length > 0 && count(notes.connectors.length, "connector"),
  ].filter((part): part is string => Boolean(part));
  return parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}` : (parts[0] ?? "settings");
}

interface DetailItem {
  key: string;
  text: string;
  title?: string;
  code: boolean;
}

function ruleItems(rules: string[]): DetailItem[] {
  return rules.map((rule) => {
    const sentence = ruleSentence(rule);
    return { key: rule, text: sentence ?? rule, title: sentence ? rule : undefined, code: sentence === null };
  });
}

/** What accepting would let the folder do, in words, named before the person says yes; the rule
 * as written is on hover for whoever checks it. */
function NotesDetail({ notes }: { notes: WorkspaceNotes }) {
  const plain = (names: string[]) => names.map((name) => ({ key: name, text: name, code: false }));
  const groups: [string, DetailItem[]][] = [
    ["Skills", plain(notes.skills)],
    ["Connectors", plain(notes.connectors)],
    ["Runs without asking", ruleItems(notes.rules.allow)],
    ["Always asks first", ruleItems(notes.rules.ask)],
    ["Never runs", ruleItems(notes.rules.deny)],
    [
      "Variables for scripts",
      Object.entries(notes.variables).map(([name, value]) => ({ key: name, text: name, title: value, code: true })),
    ],
  ];
  const shown = groups.filter(([, items]) => items.length > 0);
  if (shown.length === 0) return null;
  return (
    <dl className="mt-3 flex flex-col gap-2.5">
      {shown.map(([label, items]) => (
        <div key={label}>
          <dt className="mb-1 text-[11px] font-medium uppercase tracking-wider text-[var(--muted)]">{label}</dt>
          <dd className="flex flex-wrap gap-1">
            {items.map((item) => (
              <span
                key={item.key}
                title={item.title}
                className={`break-all rounded bg-[var(--card-bg)] px-1.5 py-0.5 ${item.code ? "font-mono text-[11.5px]" : "text-xs"}`}
              >
                {item.text}
              </span>
            ))}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** A folder's `.coscribe` notes and skills are instructions from whoever can write the folder, so
 * they wait for the person's "Use them" before a conversation reads them. */
function FolderNotes({ notes, onAccept }: { notes: WorkspaceNotes; onAccept: () => Promise<void> }) {
  const [state, setState] = useState<"idle" | "busy" | "failed">("idle");
  const title = notes.skills.length ? `Skills: ${notes.skills.join(", ")}` : undefined;
  if (notes.trusted) {
    return (
      <p className="mt-1 text-xs text-[var(--muted)]" title={title}>
        Uses {notesSummary(notes)} from .coscribe
      </p>
    );
  }
  const accept = () => {
    setState("busy");
    onAccept()
      .then(() => setState("idle"))
      .catch(() => setState("failed"));
  };
  return (
    <div className="mt-2 rounded-lg border border-[var(--border-hover)] bg-[var(--bg)] p-3 text-xs" title={title}>
      <p className="text-[13px] font-medium">This folder brings its own {notesSummary(notes)}</p>
      <p className="mt-0.5 text-[var(--muted)]">
        Whoever can change the folder wrote them, so they apply only once you say so.
      </p>
      <NotesDetail notes={notes} />
      <div className="mt-3 flex items-center gap-2">
        <button type="button" disabled={state === "busy"} className={primaryButton} onClick={accept}>
          Use them
        </button>
        {state === "failed" && <span className="text-[var(--danger)]">Couldn't save that</span>}
      </div>
    </div>
  );
}

function FolderBriefs({
  folders,
  onReread,
  onAcceptNotes,
}: {
  folders: FolderBrief[];
  onReread: (path: string) => Promise<void>;
  onAcceptNotes: (path: string) => Promise<void>;
}) {
  const [rereading, setRereading] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const reread = (path: string) => {
    setRereading(path);
    setFailed(null);
    onReread(path)
      .catch(() => setFailed(path))
      .finally(() => setRereading(null));
  };
  const several = folders.length > 1;
  // The brief is written for the model, so it stays folded: the notes need the person's yes and
  // are shown either way.
  return (
    <div className="flex flex-col gap-2.5">
      <button
        type="button"
        aria-expanded={open}
        className="-mx-1 flex items-center gap-1 rounded px-1 text-left text-[13px] text-[var(--muted)] hover:text-[var(--fg)]"
        onClick={() => setOpen((v) => !v)}
        title="Coscribe reads only the file names, so it knows how the folder is laid out without listing it in every conversation."
      >
        {open ? <ChevronDownIcon className="h-3.5 w-3.5 shrink-0" /> : <ChevronRightIcon className="h-3.5 w-3.5 shrink-0" />}
        {several ? "What Coscribe knows about these folders" : "What Coscribe knows about this folder"}
      </button>
      {folders.map((folder) => {
        const busy = folder.writing || rereading === folder.path;
        if (!open && !folder.workspace) return null;
        return (
          <div key={folder.path} className="text-[13px] leading-relaxed">
            {several && (
              <div className="mb-0.5 flex items-center gap-1.5 font-medium" title={folder.path}>
                <FolderIcon className="h-3.5 w-3.5 shrink-0 text-[var(--muted)]" />
                <span className="truncate">{folder.name}</span>
              </div>
            )}
            {open &&
              (busy && !folder.brief ? (
                <p className="text-[var(--muted)]">Reading the file names…</p>
              ) : (
                folder.brief && <p>{folder.brief}</p>
              ))}
            {folder.workspace && <FolderNotes notes={folder.workspace} onAccept={() => onAcceptNotes(folder.path)} />}
            {open && (
              <div className="mt-1 flex items-center gap-2 text-xs text-[var(--muted)]">
                <button
                  type="button"
                  disabled={busy}
                  className="underline-offset-2 hover:text-[var(--fg)] hover:underline disabled:pointer-events-none disabled:opacity-60"
                  onClick={() => reread(folder.path)}
                  title="Write this again from the folder's current file names"
                >
                  {busy ? "Reading…" : "Read again"}
                </button>
                {failed === folder.path && <span className="text-[var(--danger)]">Couldn't read it again</span>}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function ContextView({
  activity,
  threadId,
  onOpen,
  onReread,
  onAcceptNotes,
}: {
  activity: ThreadActivity;
  threadId: string;
  onOpen: (file: ActivityFile, reveal: boolean) => void;
  onReread: (path: string) => Promise<void>;
  onAcceptNotes: (path: string) => Promise<void>;
}) {
  const tools: ActivityToolUse[] = [...activity.tools].sort((a, b) => b.count - a.count);
  const briefs = shownBriefs(activity);
  return (
    <div className="flex flex-col gap-4">
      {briefs.length > 0 && <FolderBriefs folders={briefs} onReread={onReread} onAcceptNotes={onAcceptNotes} />}
      {activity.references.length > 0 && (
        <ContextGroup label="Files read">
          <ul className="-mx-2 flex flex-col">
            {activity.references.map((file) => (
              <FileRow key={file.path} file={file} threadId={threadId} onOpen={onOpen} compact />
            ))}
          </ul>
        </ContextGroup>
      )}
      {activity.skills.length > 0 && (
        <ContextGroup label="Skills">
          <div className="flex flex-wrap gap-1.5">
            {activity.skills.map((skill) => (
              <Chip key={skill} label={skill} />
            ))}
          </div>
        </ContextGroup>
      )}
      {activity.connectors.length > 0 && (
        <ContextGroup label="Connectors">
          <div className="flex flex-wrap gap-1.5">
            {activity.connectors.map((connector) => (
              <Chip
                key={connector.server}
                label={connector.server}
                count={connector.tools.reduce((sum, t) => sum + t.count, 0)}
              />
            ))}
          </div>
        </ContextGroup>
      )}
      {activity.approvals && hasApprovals(activity) && <ApprovalCounts approvals={activity.approvals} />}
      {tools.length > 0 && (
        <ContextGroup label="Tools">
          <div className="flex flex-wrap gap-1.5">
            {tools.map((tool) => (
              <Chip key={tool.name} label={toolLabel(tool.name)} count={tool.count} />
            ))}
          </div>
        </ContextGroup>
      )}
    </div>
  );
}

// -- Empty-state art ------------------------------------------------------------

function ProgressArt() {
  return (
    <div className="flex items-center" aria-hidden="true">
      {[0, 1, 2].map((i) => (
        <span key={i} className="flex items-center">
          {i > 0 && <span className="h-px w-2.5 bg-[var(--border-hover)]" />}
          <span
            className={`flex h-6 w-6 items-center justify-center rounded-full ${i < 2 ? "border border-[var(--border-hover)] text-[var(--muted)]" : "bg-[var(--card-bg)]"}`}
          >
            {i < 2 && <CheckIcon className="h-3 w-3" />}
          </span>
        </span>
      ))}
    </div>
  );
}

function OutputsArt() {
  return (
    <svg width="60" height="38" viewBox="0 0 60 38" aria-hidden="true" className="block">
      <rect x="0.5" y="0.5" width="59" height="37" rx="6" fill="var(--card-bg)" stroke="var(--border-hover)" />
      <rect x="18" y="16" width="4" height="12" rx="1" fill="var(--border-hover)" />
      <rect x="25" y="11" width="4" height="17" rx="1" fill="var(--border-hover)" />
      <rect x="32" y="13" width="4" height="15" rx="1" fill="var(--border-hover)" />
      <rect x="39" y="9" width="4" height="19" rx="1" fill="var(--border-hover)" />
    </svg>
  );
}

function ContextArt() {
  const lines = (x: number, y: number) =>
    [0, 1, 2].map((i) => (
      <rect key={i} x={x} y={y + i * 5} width={i === 2 ? 10 : 16} height="1.5" rx="0.75" fill="var(--border-hover)" />
    ));
  return (
    <svg width="112" height="48" viewBox="0 0 112 48" aria-hidden="true" className="block">
      <rect x="0.5" y="16.5" width="32" height="31" rx="5" fill="var(--card-bg)" stroke="var(--border-hover)" />
      {lines(8, 26)}
      <rect x="38.5" y="16.5" width="32" height="31" rx="5" fill="var(--card-bg)" stroke="var(--border-hover)" />
      {lines(46, 26)}
      <rect x="62.5" y="0.5" width="32" height="38" rx="5" fill="var(--bg)" stroke="var(--border-hover)" />
      {lines(70, 9)}
    </svg>
  );
}
