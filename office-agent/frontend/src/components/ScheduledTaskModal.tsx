import { taskText } from "../lib/scheduleCopy";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { createScheduledTask, getProviders, patchScheduledTask, providerModelIds } from "../lib/rest";
import type { Workflow } from "../types/workflow";
import type { ApprovalMode, BrowserViewport, ScheduledTask } from "../types/settings";
import type { TaskDraft } from "../types/wire";
import { CloseIcon } from "./icons";
import {
  fileInputs,
  initialSchedule,
  scheduleProblem,
  scheduleChanges,
  schedulePayload,
  webhookTaskId,
  type ScheduleForm,
} from "../lib/scheduleForm";
import { allSteps } from "../lib/workflowTree";
import { DEFAULT_ENVIRONMENT } from "./EnvironmentDialog";
import { EnvironmentPicker } from "./EnvironmentPicker";
import { useTaskViewport } from "./workflow";
import { FrequencyRow } from "./ScheduleFields";
import { SelectMenu } from "./SelectMenu";
import { DIALOG_INSET_CLASS } from "../lib/titleBar";

const APPROVAL_OPTIONS: { value: ApprovalMode; label: string }[] = [
  { value: "manual", get label() { return taskText("askBeforeEveryAction"); } },
  { value: "auto", get label() { return taskText("automaticallyApprove"); } },
  { value: "skip", get label() { return taskText("neverAsk"); } },
];

// No banner for "manual" -- it's the safe default, and no reference
// screenshot shows one for it (only "auto" does). "coscribe," not
// "Claude" -- this app's own product name, not a verbatim copy of the
// reference's own wording (that screenshot is Claude Cowork's own UI).
const APPROVAL_BANNER: Partial<Record<ApprovalMode, string>> = {
  get auto() { return taskText("forThisTaskCoscribeWillCreate"); },
  get skip() { return taskText("forThisTaskCoscribeWillNever"); },
};

const APPROVAL_VALUES = new Set<string>(APPROVAL_OPTIONS.map((o) => o.value));

/** The form's starting values: an existing task being edited, a draft the
 * model proposed (never trusted blindly -- anything the form can't
 * represent falls back to a default), or blank. */
function initialValues(task: ScheduledTask | null, draft: TaskDraft | undefined) {
  if (draft) {
    return {
      name: draft.name ?? "",
      instructions: draft.prompt ?? "",
      model: draft.model ?? "",
      approvalMode: (APPROVAL_VALUES.has(draft.approval_mode ?? "") ? draft.approval_mode : "manual") as ApprovalMode,
    };
  }
  return {
    name: task?.name ?? "",
    instructions: task?.prompt ?? "",
    model: task?.model ?? "",
    approvalMode: task?.approval_mode ?? "manual",
  };
}

const DEFAULT_MAX_STEPS = 150;
const MOST_STEPS = 1000;

/** What a run of written instructions may do without a person: how far it goes without asking,
 * and after how many steps it stops, since nobody is there to stop it. */
function RunLimits({
  approvalMode,
  onApprovalMode,
  maxSteps,
  onMaxSteps,
}: {
  approvalMode: ApprovalMode;
  onApprovalMode: (mode: ApprovalMode) => void;
  maxSteps: number;
  onMaxSteps: (steps: number) => void;
}) {
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <label className="w-24 shrink-0 text-sm font-medium">{taskText("permissions")}</label>
        <SelectMenu ariaLabel={taskText("permissions")} variant="field" className="w-56" value={approvalMode} options={APPROVAL_OPTIONS} onChange={onApprovalMode} />
      </div>
      {APPROVAL_BANNER[approvalMode] && (
        <div className="rounded-md border border-[var(--border)] px-3 py-2 text-sm text-[var(--muted)]">{APPROVAL_BANNER[approvalMode]}</div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <label htmlFor="task-max-steps" className="w-24 shrink-0 text-sm font-medium">
          {taskText("mostSteps")}
        </label>
        <input
          id="task-max-steps"
          type="number"
          min={1}
          max={MOST_STEPS}
          className="w-24 rounded-md border border-[var(--border)] bg-transparent px-2 py-1.5 text-sm outline-none focus:border-[var(--accent)]"
          value={maxSteps}
          onChange={(e) => onMaxSteps(Math.min(MOST_STEPS, Math.max(1, Math.round(Number(e.target.value) || 1))))}
        />
        <span className="text-sm text-[var(--muted)]">{taskText("aRunStopsAfterThisMany")}</span>
      </div>
    </>
  );
}

function modalTitle(isEdit: boolean, fromDraft: boolean, newWorkflow: Workflow | undefined): string {
  if (isEdit && fromDraft) return taskText("reviewChanges");
  if (isEdit) return taskText("editScheduledTask");
  if (fromDraft) return taskText("reviewScheduledTask");
  if (!newWorkflow) return taskText("createScheduledTask");
  return newWorkflow.steps.length > 0 ? taskText("saveWorkflow") : taskText("buildAWorkflow");
}

function workflowSummary(workflow: Workflow, isEdit: boolean): string {
  const count = allSteps(workflow).length;
  if (count === 0) return taskText("youLlAddTheWorkflowS");
  const steps = taskText("stepCount", { count });
  if (isEdit) return taskText("thisTaskRunsAWorkflowOf", { v1: steps });
  return taskText("runsItsChooseWhenIt", { v1: steps });
}

interface ScheduledTaskModalProps {
  task: ScheduledTask | null; // null = create; otherwise editing this task
  /** Prefills a new task from what the model drafted in a conversation. */
  draft?: TaskDraft;
  onClose: () => void;
  onSaved: (task: ScheduledTask) => void;
  /** Create a task that runs this workflow (empty: steps are then built
   * on its page). */
  newWorkflow?: Workflow;
  suggestedViewport?: BrowserViewport;
  initialName?: string;
  /** The environment runs use, when the task comes from a conversation: that conversation's. */
  initialEnvironment?: string | null;
  /** The conversation draft `newWorkflow` came from, and that conversation. */
  fromDraft?: string;
  fromThread?: string;
}

/** What the workflow task runs, and under it its environment, picked as under the message box. */
function WorkflowBox({ summary, environment, onPick }: { summary: string; environment: string; onPick: (id: string) => void }) {
  return (
    <div>
      <div className="rounded-md border border-[var(--border)] px-3 py-2.5 text-sm text-[var(--muted)]">{summary}</div>
      <div className="-ml-0.5 flex items-center pt-1.5">
        <EnvironmentPicker current={environment} disabled={false} onPick={onPick} forTask />
      </div>
    </div>
  );
}

/** Create or edit a workflow or a scheduled prompt, including a draft from chat. */
export function ScheduledTaskModal(props: ScheduledTaskModalProps) {
  const { task, draft, onClose, onSaved, newWorkflow, suggestedViewport } = props;
  const { initialName, initialEnvironment, fromDraft, fromThread } = props;
  const isEdit = task !== null;
  const workflow = task?.workflow ?? newWorkflow ?? null;
  const proposal = !task || draft?.changed?.includes("browser_viewport") ? draft?.browser_viewport : null;
  const viewport = useTaskViewport(task, workflow, suggestedViewport ?? proposal ?? undefined);
  const [initial] = useState(() => ({ ...initialValues(task, draft), ...(initialName ? { name: initialName } : {}) }));
  const [name, setName] = useState(initial.name);
  const [instructions, setInstructions] = useState(initial.instructions);
  const [model, setModel] = useState(initial.model);
  const [environment, setEnvironment] = useState(task?.environment ?? initialEnvironment ?? DEFAULT_ENVIRONMENT);
  const [schedule, setSchedule] = useState<ScheduleForm>(() => initialSchedule(task, draft));
  const [approvalMode, setApprovalMode] = useState<ApprovalMode>(initial.approvalMode);
  const [maxSteps, setMaxSteps] = useState(task?.max_steps ?? DEFAULT_MAX_STEPS);
  const [models, setModels] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getProviders()
      .then((providers) => setModels(providerModelIds(providers)))
      .catch(() => {});
  }, []);

  const save = async () => {
    const trimmedName = name.trim();
    const trimmedInstructions = instructions.trim();
    if (!trimmedName) return setError(taskText("nameIsRequired"));
    if (!trimmedInstructions && !workflow) return setError(taskText("instructionsAreRequired"));
    const missing = scheduleProblem(schedule);
    if (missing) return setError(missing);
    if (viewport.invalid) return setError(taskText("runViewportInvalid"));
    const payload = {
      name: trimmedName,
      ...viewport.changes,
      prompt: trimmedInstructions,
      model: model || null,
      approval_mode: approvalMode,
      ...(workflow ? {} : { max_steps: maxSteps }),
      notes_enabled: task?.notes_enabled ?? true,
      workflow,
      environment,
      ...(fromDraft ? { from_draft: fromDraft } : {}),
      ...(fromThread ? { from_thread: fromThread } : {}),
    };
    setSaving(true);
    setError(null);
    // An edit leaves the steps and notes to their own editors, which may
    // have saved since this form loaded.
    const { workflow: _steps, notes_enabled: _notes, ...formFields } = payload;
    const inputs = fileInputs(workflow);
    const result = isEdit
      ? await patchScheduledTask(task.trigger_id, { ...formFields, ...scheduleChanges(schedule, task, inputs) })
      : await createScheduledTask({ ...payload, ...schedulePayload(schedule, inputs) });
    setSaving(false);
    if ("error" in result) {
      setError(result.error);
      return;
    }
    onSaved(result);
    onClose();
  };

  return createPortal(
    <div className={`fixed inset-0 z-50 flex items-center justify-center bg-black/60 ${DIALOG_INSET_CLASS}`} onClick={onClose}>
      <div
        className="flex max-h-full w-[min(720px,100%)] flex-col rounded-[16px] border border-[var(--border)] bg-[var(--panel-bg)] p-6 shadow-[var(--shadow)]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-start justify-between gap-4">
          <div>
            <h2 className="text-lg font-semibold">{modalTitle(isEdit, Boolean(draft), newWorkflow)}</h2>
            {draft && (
              <p className="mt-0.5 text-sm text-[var(--muted)]">
                {isEdit
                  ? taskText("proposedInYourConversationTheTask")
                  : taskText("draftedFromYourConversationAdjustAnything")}
              </p>
            )}
          </div>
          <button
            type="button"
            aria-label={taskText("close")}
            className="flex h-7 w-7 items-center justify-center rounded-md border border-[var(--border)] text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
            onClick={onClose}
          >
            <CloseIcon className="h-4 w-4" />
          </button>
        </div>

        <div className="flex min-h-0 flex-col gap-4 overflow-y-auto">
          <div>
            <label className="mb-1 block text-sm font-medium">
              {taskText("name")} <span className="text-[var(--danger)]">*</span>
            </label>
            <input
              className="w-full rounded-md border border-[var(--border)] bg-transparent px-3 py-2 text-sm outline-none focus:border-[var(--accent)]"
              placeholder={taskText("dailyBriefing")}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>

          {workflow ? (
            <WorkflowBox summary={workflowSummary(workflow, isEdit)} environment={environment} onPick={setEnvironment} />
          ) : (
            <div>
              <label className="mb-1 block text-sm font-medium">
                {taskText("instructions")} <span className="text-[var(--danger)]">*</span>
              </label>
              <div className="overflow-hidden rounded-md border border-[var(--border)]">
                <textarea
                  className="w-full resize-none bg-transparent px-3 py-2 text-sm outline-none"
                  placeholder={taskText("summarizeMyCalendarAndUnreadEmails")}
                  rows={5}
                  value={instructions}
                  onChange={(e) => setInstructions(e.target.value)}
                />
              </div>
              <div className="-ml-0.5 flex items-center justify-between pt-1.5 text-sm">
                <EnvironmentPicker current={environment} disabled={false} onPick={setEnvironment} forTask />
                <SelectMenu
                  ariaLabel={taskText("model")}
                  value={model}
                  options={[
                    { value: "", label: taskText("defaultModel") },
                    ...models.map((value) => {
                      const [provider, ...rest] = value.split(":");
                      return { value, label: rest.join(":"), group: provider };
                    }),
                  ]}
                  onChange={setModel}
                />
              </div>
            </div>
          )}

          <FrequencyRow form={schedule} onChange={setSchedule} workflow={workflow} taskId={webhookTaskId(task)} />

          {viewport.fields}

          {!workflow && <RunLimits approvalMode={approvalMode} onApprovalMode={setApprovalMode} maxSteps={maxSteps} onMaxSteps={setMaxSteps} />}

          {error && <div className="text-sm text-[var(--danger)]">{error}</div>}
        </div>

        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            className="rounded-md border border-[var(--border)] px-4 py-1.5 text-sm hover:bg-[var(--card-bg)]"
            onClick={onClose}
          >
            {taskText("cancel")}
          </button>
          <button
            type="button"
            disabled={saving}
            className="rounded-md bg-[var(--primary)] px-4 py-1.5 text-sm font-medium text-[var(--primary-fg)] disabled:opacity-60"
            onClick={save}
          >
            {taskText("save")}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
