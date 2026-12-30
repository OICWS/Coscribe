import { quickText } from "../../lib/quickCopy";
import type { ReactNode, SVGProps } from "react";
import { KIND_COLOR, KIND_LABEL, OP_LABEL, formatValue, splitTemplate } from "../../lib/workflowLabels";
import type { Condition, Operand, StepKind, WorkflowStep } from "../../types/workflow";
import { originalToolId } from "../../lib/toolLabels";
import {
  BranchIcon,
  ClockIcon,
  FileTextIcon,
  HelpIcon,
  LoopIcon,
  SearchIcon,
  ShieldCheckIcon,
  SparkIcon,
  TerminalIcon,
  ToolIcon,
  UserIcon,
} from "../icons";

/** An agent step: feather-icons "target" -- it works toward a goal. Kept
 * here, not in ../icons, since only step tiles use it. */
export function TargetIcon(props: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} {...props}>
      <circle cx="12" cy="12" r="9" />
      <circle cx="12" cy="12" r="5" />
      <circle cx="12" cy="12" r="1" />
    </svg>
  );
}

/** A remember step, and a task's memory: feather-icons "bookmark" -- it keeps a place for next
 * time. */
function BookmarkIcon(props: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} {...props}>
      <path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z" />
    </svg>
  );
}

/** A step that runs another task: feather-icons "layers" -- a task stacked inside this one. */
export function LayersIcon(props: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} {...props}>
      <path d="M12 2 2 7l10 5 10-5-10-5z" />
      <path d="m2 17 10 5 10-5" />
      <path d="m2 12 10 5 10-5" />
    </svg>
  );
}

/** A step that runs lanes at the same time: three lanes side by side, two of them carrying on. */
function ParallelIcon(props: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M3 5h14m-3-3 3 3-3 3M3 19h14m-3-3 3 3-3 3M3 12h10" />
    </svg>
  );
}

function StepIcon({ step, className }: { step: WorkflowStep; className: string }) {
  if (step.kind === "llm") return <SparkIcon className={className} />;
  if (step.kind === "agent") return <TargetIcon className={className} />;
  if (step.kind === "check") return <ShieldCheckIcon className={className} />;
  if (step.kind === "approval") return <UserIcon className={className} />;
  if (step.kind === "ask") return <HelpIcon className={className} />;
  if (step.kind === "wait") return <ClockIcon className={className} />;
  if (step.kind === "remember") return <BookmarkIcon className={className} />;
  if (step.kind === "run_task") return <LayersIcon className={className} />;
  if (step.kind === "script") return <TerminalIcon className={className} />;
  if (step.kind === "branch" || step.kind === "choice") return <BranchIcon className={className} />;
  if (step.kind === "loop") return <LoopIcon className={className} />;
  if (step.kind === "parallel") return <ParallelIcon className={className} />;
  const id = originalToolId(step.tool);
  if (id.startsWith("search")) return <SearchIcon className={className} />;
  if (/^(write|edit|fill|add|insert|replace|format)_/.test(id)) return <FileTextIcon className={className} />;
  return <ToolIcon className={className} />;
}

const KIND_ICON: Record<StepKind, (props: { className: string }) => ReactNode> = {
  tool: ToolIcon,
  script: TerminalIcon,
  llm: SparkIcon,
  agent: TargetIcon,
  check: ShieldCheckIcon,
  approval: UserIcon,
  ask: HelpIcon,
  wait: ClockIcon,
  remember: BookmarkIcon,
  run_task: LayersIcon,
  branch: BranchIcon,
  choice: BranchIcon,
  parallel: ParallelIcon,
  loop: LoopIcon,
};

/** A kind's tile before there's a step to show (the add-step menu). */
export function KindTile({ kind }: { kind: StepKind }) {
  const color = KIND_COLOR[kind];
  const Glyph = KIND_ICON[kind];
  return (
    <span
      aria-hidden="true"
      className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg"
      style={{ color, backgroundColor: `color-mix(in srgb, ${color} 13%, transparent)` }}
    >
      <Glyph className="h-[15px] w-[15px]" />
    </span>
  );
}

/** The colored square that says what kind of step this is. */
export function StepKindTile({ step, size = "md" }: { step: WorkflowStep; size?: "sm" | "md" }) {
  const color = KIND_COLOR[step.kind];
  return (
    <span
      aria-hidden="true"
      className={`flex shrink-0 items-center justify-center ${size === "md" ? "h-7 w-7 rounded-lg" : "h-5 w-5 rounded-md"}`}
      style={{ color, backgroundColor: `color-mix(in srgb, ${color} 13%, transparent)` }}
    >
      <StepIcon step={step} className={size === "md" ? "h-[15px] w-[15px]" : "h-3 w-3"} />
    </span>
  );
}

export function KindLegend() {
  const kinds: StepKind[] = ["tool", "script", "llm", "agent", "check", "approval", "wait", "remember", "run_task", "branch", "loop"];
  return (
    <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1 text-xs text-[var(--muted)]">
      {kinds.map((kind) => (
        <span key={kind} className="inline-flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-[3px]" style={{ backgroundColor: KIND_COLOR[kind] }} />
          {KIND_LABEL[kind]}
        </span>
      ))}
    </div>
  );
}

/** A value by name. Inputs (what you give each run) are tinted; values
 * earlier steps produce are neutral. */
export function VarToken({ name, isInput }: { name: string; isInput: boolean }) {
  return (
    <span
      className={`inline-block max-w-full truncate rounded-[5px] px-1.5 py-px align-baseline font-mono text-[12px] leading-[1.45] ${
        isInput ? "bg-[var(--accent-soft)] text-[var(--accent-ink)]" : "bg-[var(--card-bg)] text-[var(--fg)]"
      }`}
    >
      {name}
    </span>
  );
}

export function TemplateText({ text, inputNames }: { text: string; inputNames: Set<string> }) {
  return (
    <>
      {splitTemplate(text).map((part, index) =>
        "ref" in part ? (
          <VarToken key={index} name={part.ref} isInput={inputNames.has(part.ref.split(".")[0])} />
        ) : (
          <span key={index}>{part.text}</span>
        ),
      )}
    </>
  );
}

export function OperandText({ operand, inputNames }: { operand: Operand; inputNames: Set<string> }) {
  if ("ref" in operand) return <VarToken name={operand.ref} isInput={inputNames.has(operand.ref.split(".")[0])} />;
  if ("count" in operand) {
    return (
      <>
        {quickText("countOf")} <VarToken name={operand.count} isInput={inputNames.has(operand.count.split(".")[0])} />
      </>
    );
  }
  return <span className="font-mono text-[12.5px]">{formatValue(operand.value)}</span>;
}

export function ConditionText({ condition, inputNames }: { condition: Condition; inputNames: Set<string> }) {
  return (
    <span className="inline-flex flex-wrap items-baseline gap-x-1.5 gap-y-1">
      <OperandText operand={condition.left} inputNames={inputNames} />
      <span className="text-[var(--muted)]">{OP_LABEL[condition.op]}</span>
      {condition.right && <OperandText operand={condition.right} inputNames={inputNames} />}
    </span>
  );
}

export function SectionHeading({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="mb-2.5 flex flex-wrap items-baseline justify-between gap-2">
      <h2 className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--muted)]">{children}</h2>
      {aside}
    </div>
  );
}
