import { useState } from "react";
import { inputClass, primaryButton, secondaryButton } from "../../lib/formStyles";
import { checkReach, editStepWrite, useTaskReach } from "../../lib/taskReach";
import type { ScheduledTask } from "../../types/settings";
import { SelectMenu } from "../SelectMenu";
import { ToggleSwitch } from "../ToggleSwitch";

const writers = new Map([
  ["txt", "Write"], ["md", "Write"], ["csv", "Write"],
  ["docx", "WriteDocument"], ["xlsx", "WriteCells"], ["pptx", "WritePresentation"],
]);

export function StepWrite({ task }: { task: ScheduledTask }) {
  const steps = task.workflow?.steps.filter((step) => step.kind === "agent").filter((step) =>
    step.autonomy === "bounded" && !step.irreversible &&
      Array.from(writers.values()).some((writer) => !step.tools.includes(writer)),
  ) ?? [];
  const { reach, reload } = useTaskReach(task.trigger_id);
  const [step, setStep] = useState(steps[0]?.id ?? "");
  const [file, setFile] = useState("");
  const [overwrite, setOverwrite] = useState(false);
  const [checked, setChecked] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!reach || !steps.length) return null;
  const saved = reach.step_write;
  const writer = writers.get(file.trim().split(".").pop()?.toLowerCase() ?? "");
  const alreadyAllowed = (tools: string[]) => !!writer && tools.includes(writer);
  const selected = steps.find((s) => s.id === step);

  const review = async () => {
    setBusy(true);
    const result = await checkReach(task.trigger_id, file);
    setBusy(false);
    if ("error" in result || result.inside !== "workspace" || !/\.(txt|md|csv|docx|xlsx|pptx)$/i.test(result.path)) {
      setError("Choose a .txt, .md, .csv, .docx, .xlsx or .pptx file inside this workspace.");
      return;
    }
    setError("");
    setChecked(result.path);
  };
  const save = async () => {
    setBusy(true);
    const result = await editStepWrite(task.trigger_id, task.version ?? 1, saved?.step ?? step, saved ? null : checked, overwrite);
    setBusy(false);
    if ("error" in result) return setError(result.error);
    setError("");
    setChecked("");
    setOverwrite(false);
    setFile("");
    reload();
  };
  return (
    <section aria-label="Future runs" className="space-y-3 rounded-xl border border-[var(--border)] px-4 py-3 text-sm">
      <h3 className="font-medium">Allow this step on future runs</h3>
      <p className="text-[13px] text-[var(--muted)]">
        Save permission for one step to write one report (.txt, .md, .csv, .docx, .xlsx or .pptx). Changing the workflow or its folder access requires a new approval.
      </p>
      {saved || checked ? (
        <>
          <div className="space-y-1">
            <p className="font-medium">{steps.find((s) => s.id === (saved?.step ?? step))?.title}</p>
            <p className="break-all font-mono text-xs">{saved?.path ?? checked}</p>
            <p className="text-[13px] text-[var(--muted)]">{(saved?.overwrite ?? overwrite)
              ? "May replace this file. Coscribe keeps one previous copy in local task data."
              : "Create only. Overwriting still asks."}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" className={saved ? secondaryButton : primaryButton} disabled={busy} onClick={save}>
              {saved ? "Remove permission" : "Save workflow permission"}
            </button>
            {!saved && <button type="button" className={secondaryButton} disabled={busy} onClick={() => setChecked("")}>Back</button>}
          </div>
        </>
      ) : (
        <fieldset disabled={busy} className="flex flex-col gap-3">
          <div className="flex flex-col gap-1">
            <label htmlFor="step-write-step">Workflow step</label>
            <SelectMenu
              id="step-write-step"
              variant="field"
              value={step}
              disabled={busy}
              options={steps.map((s) => ({ value: s.id, label: s.title, disabled: alreadyAllowed(s.tools) }))}
              onChange={setStep}
            />
          </div>
          <label className="flex flex-col gap-1">Report in this workspace
            <input className={inputClass} placeholder="Reports/summary.txt" value={file} onChange={(e) => setFile(e.target.value)} />
          </label>
          <div className="flex items-center justify-between gap-4">
            <div className="flex min-w-0 flex-col gap-0.5">
              <span>Allow replacing this file</span>
              <span className="text-[13px] text-[var(--muted)]">Coscribe keeps one previous copy in local task data. When off, replacing it still asks.</span>
            </div>
            <ToggleSwitch label="Allow replacing this file" on={overwrite} onClick={() => setOverwrite(!overwrite)} />
          </div>
          <button type="button" className={secondaryButton + " self-start"} disabled={!file.trim() || !selected || alreadyAllowed(selected.tools)} onClick={review}>Review permission</button>
        </fieldset>
      )}
      {error && <p role="alert" className="text-[13px] text-[var(--danger)]">{error}</p>}
    </section>
  );
}
