import { canvasText } from "../../lib/canvasCopy";
import { type ReactNode, useEffect, useState } from "react";
import {
  getWorkflowPermissions,
  type CalledTaskPermissions,
  type PermissionsResult,
  type WorkflowAgentPermissions,
} from "../../lib/rest";
import { toolLabel } from "../../lib/toolLabels";
import { AUTONOMY_LABEL } from "../../lib/workflowLabels";
import type { Workflow } from "../../types/workflow";
import { AlertCircleIcon, FolderIcon, GlobeIcon, TerminalIcon } from "../icons";
import { LayersIcon, TargetIcon } from "./parts";

interface Props {
  workflow: Workflow;
  /** A saved task: what its runs were allowed since counts too. */
  triggerId?: string;
  /** Mark what this version adds to the task's saved one. */
  againstSaved?: boolean;
  /** Changes when something was allowed since, so the list is read again. */
  version?: string;
  className?: string;
  /** The task page's simple view: one short line per kind of reach, without the caveats. */
  simple?: boolean;
}

function New() {
  return (
    <span className="ml-1.5 rounded-full bg-[color-mix(in_srgb,var(--warning)_18%,transparent)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--fg)]">
      {canvasText("new")}
    </span>
  );
}

function Row({ icon, label, children }: { icon: ReactNode; label: string; children: ReactNode }) {
  return (
    <div className="flex gap-3 px-3.5 py-2.5">
      <span className="mt-0.5 h-4 w-4 shrink-0 text-[var(--muted)]">{icon}</span>
      <div className="min-w-0 flex-1">
        <div className="text-[13px] font-medium">{label}</div>
        <div className="mt-0.5 text-[13px] text-[var(--muted)]">{children}</div>
      </div>
    </div>
  );
}

function List({ items, fresh }: { items: string[]; fresh: string[] }) {
  return (
    <>
      {items.map((item, index) => (
        <span key={item} className="break-all">
          {index > 0 && ", "}
          <span className="text-[var(--fg)]">{item}</span>
          {fresh.includes(item) && <New />}
        </span>
      ))}
    </>
  );
}

function AgentLine({ agent, fresh }: { agent: WorkflowAgentPermissions; fresh: boolean }) {
  const reach =
    agent.autonomy === "bounded"
      ? canvasText("canUse", { v1: agent.tools.map(toolLabel).join(", ") })
      : canvasText("canUseAnyOfCoscribeS");
  const places = [
    agent.folders.length > 0 ? canvasText("changeFilesIn", { v1: agent.folders.join(", ") }) : "",
    agent.sites.length > 0 ? canvasText("open", { v1: agent.sites.join(", ") }) : "",
  ].filter(Boolean);
  return (
    <div>
      <span className="text-[var(--fg)]">{agent.title}</span>
      {fresh && <New />}
      <span>
        {" "}
        · {AUTONOMY_LABEL[agent.autonomy]}: {reach}
        {places.length > 0 && canvasText("text609", { v1: places.join(", ") })}{canvasText("atMost610")} {agent.max_steps} {canvasText("modelCalls")}
      </span>
      {agent.read_only && <span> {canvasText("itOnlyReadsBecauseWhatIt")}</span>}
    </div>
  );
}

function taskReach(task: CalledTaskPermissions): string {
  const places = [
    task.sites.length > 0 ? canvasText("opens", { v1: task.sites.join(", ") }) : "",
    task.folders.length > 0 ? canvasText("changesFilesIn", { v1: task.folders.join(", ") }) : "",
  ].filter(Boolean);
  return places.length > 0 ? places.join(", ") : canvasText("onlyItsOwnWorkspace");
}

/** A task its steps run (decision 0035): what it may use is its own, set on its own page. */
function TaskLine({ task, fresh }: { task: CalledTaskPermissions; fresh: boolean }) {
  return (
    <div>
      <span className="text-[var(--fg)]">“{task.name}”</span>
      {fresh && <New />}
      <span> · {taskReach(task)}</span>
    </div>
  );
}

function TasksRow({ tasks, fresh }: { tasks: CalledTaskPermissions[]; fresh: string[] }) {
  if (tasks.length === 0) return null;
  return (
    <Row icon={<LayersIcon className="h-4 w-4" />} label={canvasText("tasksItRuns")}>
      <div className="flex flex-col gap-1">
        {tasks.map((task) => (
          <TaskLine key={task.task} task={task} fresh={fresh.includes(task.task)} />
        ))}
      </div>
      <div className="mt-1">{canvasText("eachRunsWithItsOwnApproval")}</div>
    </Row>
  );
}

function SimpleLine({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <li className="flex gap-2.5">
      <span className="mt-0.5 h-4 w-4 shrink-0 text-[var(--muted)]">{icon}</span>
      <span className="min-w-0 break-words">{children}</span>
    </li>
  );
}

function SimplePermissions({ p, className }: { p: PermissionsResult["permissions"]; className: string }) {
  const sites = [...new Set([...p.sites, ...p.agents.flatMap((a) => a.sites)])];
  const folders = [...new Set([...p.folders, ...p.agents.flatMap((a) => a.folders)])];
  const unbounded = p.agents.filter((a) => a.autonomy !== "bounded");
  return (
    <ul
      aria-label={canvasText("permissions")}
      data-testid="workflow-permissions"
      className={`flex flex-col gap-1.5 text-sm ${className}`}
    >
      {sites.length > 0 && <SimpleLine icon={<GlobeIcon className="h-4 w-4" />}>{canvasText("opens619")} {sites.join(", ")}</SimpleLine>}
      {p.sites_at_run_time.length > 0 && (
        <SimpleLine icon={<GlobeIcon className="h-4 w-4" />}>
          {canvasText("opensAPageWhoseAddressIs")}{p.sites_at_run_time.join(", ")}{canvasText("itAsksYouFirst")}
        </SimpleLine>
      )}
      <SimpleLine icon={<FolderIcon className="h-4 w-4" />}>
        {canvasText("changesFilesInItsWorkspace")}
        {folders.length > 0 && canvasText("and", { v1: folders.join(", ") })}
      </SimpleLine>
      {p.scripts.length > 0 && (
        <SimpleLine icon={<TerminalIcon className="h-4 w-4" />}>
          {canvasText("scripts", { count: p.scripts.length })}
        </SimpleLine>
      )}
      {p.notable.length > 0 && (
        <SimpleLine icon={<AlertCircleIcon className="h-4 w-4" />}>
          {canvasText("actsOutsideThisComputer")} {p.notable.map((n) => n.title).join(", ")}
        </SimpleLine>
      )}
      {(p.tasks ?? []).map((task) => (
        <SimpleLine key={task.task} icon={<LayersIcon className="h-4 w-4" />}>
          {canvasText("runsYourTask")}{task.name}{canvasText("which")} {taskReach(task)}
        </SimpleLine>
      ))}
      {unbounded.length > 0 && (
        <SimpleLine icon={<TargetIcon className="h-4 w-4" />}>
          {unbounded.map((a) => a.title).join(", ")} {canvasText("mayUseAnyOfCoscribeS")}
        </SimpleLine>
      )}
    </ul>
  );
}

/** What a workflow will be able to do once saved -- saving is the consent,
 * and a run that needs more stops and asks. Plain about what scripts are:
 * checked for where they write, not contained. */
export function WorkflowPermissions({
  workflow,
  triggerId,
  againstSaved = false,
  version = "",
  className = "mt-5",
  simple = false,
}: Props) {
  const [result, setResult] = useState<PermissionsResult | null>(null);
  const key = JSON.stringify(workflow);

  useEffect(() => {
    let current = true;
    getWorkflowPermissions(workflow, triggerId, againstSaved).then((next) => {
      if (current && !("error" in next)) setResult(next);
    });
    return () => {
      current = false;
    };
    // The workflow's content, not its identity, decides when to ask again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, triggerId, againstSaved, version]);

  if (!result) return null;
  const { permissions: p, added } = result;
  if (simple) return <SimplePermissions p={p} className={className} />;
  const fresh = {
    sites: added?.sites ?? [],
    folders: added?.folders ?? [],
    scripts: added?.scripts ?? [],
    notable: added?.notable.map((n) => n.tool) ?? [],
    agents: added?.agents?.map((a) => a.title) ?? [],
  };
  return (
    <section
      aria-label={canvasText("permissions")}
      data-testid="workflow-permissions"
      className={`overflow-hidden rounded-xl border border-[var(--border)] ${className}`}
    >
      <div className="border-b border-[var(--border)] bg-[var(--card-bg)] px-3.5 py-2.5">
        <div className="text-sm font-medium">{canvasText("whatThisWorkflowCanDo")}</div>
        <div className="text-[13px] text-[var(--muted)]">
          {canvasText("savingAllowsExactlyThisAnythingElse")}
        </div>
      </div>
      <div className="divide-y divide-[var(--border)]">
        <Row icon={<GlobeIcon className="h-4 w-4" />} label={canvasText("websites")}>
          {p.sites.length > 0 ? <List items={p.sites} fresh={fresh.sites} /> : canvasText("noneNamedInItsSteps")}
          {p.sites_at_run_time.length > 0 && (
            <div>{canvasText("decidedAtRunTimeIn")} {p.sites_at_run_time.join(", ")}{canvasText("thoseStopAndAsk")}</div>
          )}
        </Row>
        <Row icon={<FolderIcon className="h-4 w-4" />} label={canvasText("foldersItCanChange")}>
          {canvasText("itsWorkspace")}
          {p.folders.length > 0 && (
            <>
              {canvasText("and640")} <List items={p.folders} fresh={fresh.folders} />
            </>
          )}
        </Row>
        {p.scripts.length > 0 && (
          <Row icon={<TerminalIcon className="h-4 w-4" />} label={canvasText("runsScripts")}>
            <List items={p.scripts} fresh={fresh.scripts} />
            <div>
              {canvasText("scriptsArenTSandboxedTheyCan")}
            </div>
          </Row>
        )}
        {p.notable.length > 0 && (
          <Row icon={<AlertCircleIcon className="h-4 w-4" />} label={canvasText("actsOutsideThisComputer643")}>
            {p.notable.map((n, index) => (
              <span key={`${n.tool}-${index}`}>
                {index > 0 && ", "}
                <span className="text-[var(--fg)]">{n.title}</span>
                {fresh.notable.includes(n.tool) && <New />}
              </span>
            ))}
          </Row>
        )}
        {p.agents.length > 0 && (
          <Row icon={<TargetIcon className="h-4 w-4" />} label={canvasText("agentSteps")}>
            <div className="flex flex-col gap-1">
              {p.agents.map((agent, index) => (
                <AgentLine key={`${agent.title}-${index}`} agent={agent} fresh={fresh.agents.includes(agent.title)} />
              ))}
            </div>
          </Row>
        )}
        <TasksRow tasks={p.tasks ?? []} fresh={added?.tasks?.map((t) => t.task) ?? []} />
      </div>
    </section>
  );
}
