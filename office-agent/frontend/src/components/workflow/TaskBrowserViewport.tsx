import { useState } from "react";
import { taskText } from "../../lib/scheduleCopy";
import { originalToolId } from "../../lib/toolLabels";
import { allSteps } from "../../lib/workflowTree";
import type { BrowserViewport, ScheduledTask } from "../../types/settings";
import type { Workflow } from "../../types/workflow";
import { SelectMenu } from "../SelectMenu";
import { ToggleRow } from "../ToggleSwitch";

const DEFAULT = { width: 1280, height: 768 };
const PRESETS = [
  { width: 1280, height: 720 },
  DEFAULT,
  { width: 1366, height: 768 },
  { width: 1440, height: 900 },
  { width: 1920, height: 1080 },
];
type Proposal = BrowserViewport | Record<string, number>;
const matches = (a: BrowserViewport, b?: Proposal) => !!b && a.width === b.width && a.height === b.height;

function valid({ width, height }: Proposal): boolean {
  return Number.isInteger(width) && width >= 320 && width <= 3840 &&
    Number.isInteger(height) && height >= 240 && height <= 2160;
}

function pageSizes(saved?: BrowserViewport, proposed?: Proposal) {
  const sizes = [...PRESETS];
  // Rounding an existing layout to the nearest preset can move a recorded click.
  for (const size of [saved, proposed]) {
    if (size && valid(size) && !sizes.some(s => matches(s, size))) {
      sizes.push({ width: size.width, height: size.height });
    }
  }
  return sizes;
}

function sizeDescription(size: BrowserViewport, saved?: BrowserViewport, proposed?: Proposal) {
  if (matches(size, proposed)) return taskText("runViewportSuggested");
  if (matches(size, saved)) return taskText("saved");
  if (matches(size, DEFAULT)) return taskText("default");
}

const browserTool = (tool: string) => originalToolId(tool).startsWith("browser_");

// A scheduled prompt chooses tools at run time. A bounded step has a known list.
function mayBrowse(workflow: Workflow | null): boolean {
  return !workflow || allSteps(workflow).some((step) =>
    step.kind === "run_task" ||
    (step.kind === "tool" && browserTool(step.tool)) ||
    (step.kind === "agent" && (step.autonomy !== "bounded" || step.tools.some(browserTool)))
  );
}

export function TaskViewportSummary({ workflow, size }: { workflow: Workflow; size?: BrowserViewport }) {
  if (!mayBrowse(workflow)) return null;
  return (
    <div className="flex flex-wrap gap-x-2 text-sm text-[var(--muted)]">
      <span>{taskText("runViewport")}</span>
      <span className="tabular-nums">{size ? taskText("runViewportSize", { width: size.width, height: size.height }) : taskText("runViewportLegacy")}</span>
    </div>
  );
}

export function useTaskViewport(task: ScheduledTask | null, workflow: Workflow | null, proposed?: Proposal) {
  const [saved] = useState(task?.browser_viewport);
  const initial = proposed ?? saved ?? DEFAULT;
  const [fixed, setFixed] = useState(Boolean(proposed || saved || !task));
  const [size, setSize] = useState({ width: initial.width, height: initial.height });
  const [expanded, setExpanded] = useState(Boolean(proposed));
  if (!mayBrowse(workflow)) return { changes: {}, fields: null, invalid: false };
  const sizes = pageSizes(saved, proposed);
  const selected = sizes.findIndex(s => matches(s, size));
  const invalid = fixed && selected < 0;
  const suggested = fixed && !invalid && matches(size, proposed);
  const changed = fixed ? !matches(size, saved) : Boolean(saved || !task);
  // An unrelated settings edit must not restore a size from a stale form.
  const changes = changed && !invalid ? { browser_viewport: fixed ? size : null } : {};
  const hint = fixed ? taskText("runViewportHint") : taskText(workflow ? "runViewportLegacyWorkflow" : "runViewportLegacyPrompt");
  const fields = (
    <div className="rounded-lg border border-[var(--border)] text-sm">
      <button type="button" className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 rounded-lg px-3 py-2.5 text-left hover:bg-[var(--card-bg)]"
        aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        <span className="mr-auto font-medium">{taskText("runViewport")}</span>
        {suggested && <span className="text-xs text-[var(--muted)]">{taskText("runViewportSuggested")}</span>}
        {!expanded && !invalid && <span className="tabular-nums text-[var(--muted)]">{fixed ? size.width + " × " + size.height : taskText("runViewportLegacy")}</span>}
        <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true" className={expanded ? "rotate-180" : ""}>
          <path d="m4 6 4 4 4-4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {expanded && (
        <div className="flex flex-col gap-3 border-t border-[var(--border)] px-3 py-3">
          <ToggleRow label={taskText("runViewportLock")} hint={hint} on={fixed} onChange={setFixed} />
          {fixed && (
            <SelectMenu
              ariaLabel={taskText("runViewportSelect")}
              variant="field"
              value={selected}
              invalid={invalid}
              placeholder={taskText("runViewportSelect")}
              options={sizes.map((s, value) => ({
                value, label: taskText("runViewportSize", s),
                description: sizeDescription(s, saved, proposed),
              }))}
              onChange={index => setSize(sizes[index])}
            />
          )}
          {task && <p className="text-xs text-[var(--muted)]">{taskText("runViewportNext")}</p>}
        </div>
      )}
    </div>
  );
  return { changes, fields, invalid };
}
