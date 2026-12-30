import { useState } from "react";
import { inputClass } from "../../lib/formStyles";
import { taskText } from "../../lib/scheduleCopy";
import { originalToolId } from "../../lib/toolLabels";
import { allSteps } from "../../lib/workflowTree";
import type { BrowserViewport, ScheduledTask } from "../../types/settings";
import type { Workflow } from "../../types/workflow";
import { ToggleRow } from "../ToggleSwitch";

const DEFAULT = { width: 1280, height: 768 };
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

export function useTaskViewport(task: ScheduledTask | null, workflow: Workflow | null, proposed?: BrowserViewport | Record<string, number>) {
  const saved = task?.browser_viewport;
  const initial = proposed ?? saved ?? DEFAULT;
  const [fixed, setFixed] = useState(Boolean(proposed || saved || !task));
  const [width, setWidth] = useState(String(initial.width));
  const [height, setHeight] = useState(String(initial.height));
  const [expanded, setExpanded] = useState(Boolean(proposed));
  const w = Number(width), h = Number(height);
  if (!mayBrowse(workflow)) return { changes: {}, fields: null, invalid: false };
  const invalid = fixed && (!Number.isInteger(w) || !Number.isInteger(h) || w < 320 || w > 3840 || h < 240 || h > 2160);
  const suggested = fixed && proposed && proposed.width === w && proposed.height === h;
  const changed = fixed ? !saved || w !== saved.width || h !== saved.height : Boolean(saved || !task);
  // An unrelated settings edit must not restore a size from a stale form.
  const changes = changed ? { browser_viewport: fixed ? { width: w, height: h } : null } : {};
  const hint = fixed ? taskText("runViewportHint") : taskText(workflow ? "runViewportLegacyWorkflow" : "runViewportLegacyPrompt");
  const fields = (
    <div className="rounded-lg border border-[var(--border)] text-sm">
      <button type="button" className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 rounded-lg px-3 py-2.5 text-left hover:bg-[var(--card-bg)]"
        aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        <span className="mr-auto font-medium">{taskText("runViewport")}</span>
        {suggested && <span className="text-xs text-[var(--muted)]">{taskText("runViewportSuggested")}</span>}
        <span className="tabular-nums text-[var(--muted)]">{fixed ? width + " × " + height : taskText("runViewportLegacy")}</span>
        <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true" className={expanded ? "rotate-180" : ""}>
          <path d="m4 6 4 4 4-4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {expanded && (
        <div className="flex flex-col gap-3 border-t border-[var(--border)] px-3 py-3">
          <ToggleRow label={taskText("runViewportLock")} hint={hint} on={fixed} onChange={setFixed} />
          {fixed && (
            <div className="grid grid-cols-2 gap-3">
              <label className="min-w-0 text-xs text-[var(--muted)]">
                {taskText("runViewportWidth")}
                <input type="number" min={320} max={3840} className={inputClass + " mt-1 text-[var(--fg)]"} value={width} onChange={e => setWidth(e.target.value)} />
              </label>
              <label className="min-w-0 text-xs text-[var(--muted)]">
                {taskText("runViewportHeight")}
                <input type="number" min={240} max={2160} className={inputClass + " mt-1 text-[var(--fg)]"} value={height} onChange={e => setHeight(e.target.value)} />
              </label>
            </div>
          )}
          {task && <p className="text-xs text-[var(--muted)]">{taskText("runViewportNext")}</p>}
        </div>
      )}
    </div>
  );
  return { changes, fields, invalid };
}
