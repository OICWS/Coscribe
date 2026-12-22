import { msg } from "../../lib/workspaceCopy";
import { useState, type ReactNode } from "react";
import { ActivityTab } from "../settings";
import { ToggleSwitch } from "../ToggleSwitch";
import type { MachineLimits, RunSwitches } from "./drafts";

function SwitchRow({
  label,
  detail,
  on,
  disabled,
  onClick,
}: {
  label: string;
  detail: ReactNode;
  on: boolean;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <div className="flex items-start gap-3 rounded-xl border border-[var(--border)] px-4 py-3">
      <span className="flex min-w-0 flex-1 flex-col gap-1">
        <span className="text-[15px] font-medium">{label}</span>
        <span className="text-[13px] leading-relaxed text-[var(--muted)]">{detail}</span>
      </span>
      <ToggleSwitch label={label} on={on} disabled={disabled} onClick={onClick} />
    </div>
  );
}

/** What the environment's conversations may run, within what Settings › Capabilities allows. */
export function ScriptsPage({
  run,
  limits,
  onChange,
}: {
  run: RunSwitches;
  limits: MachineLimits;
  onChange: (run: RunSwitches) => void;
}) {
  // Show the same Activity page here so a workspace draft stays mounted.
  const [activity, setActivity] = useState(false);
  if (activity) return (
    <>
      <button type="button" className="mb-4 text-sm text-[var(--accent-ink)] hover:underline" onClick={() => setActivity(false)}>{msg("return")}</button>
      <ActivityTab onNavigate={() => setActivity(false)} />
    </>
  );
  const scriptsOff = limits.capabilities?.scripts === false;
  const commandsOff = limits.capabilities?.commands !== true;
  const failed = limits.isolation?.state === "failed";
  return (
    <section className="flex flex-col gap-3">
      <p className="text-[13px] leading-relaxed text-[var(--muted)]">
        {msg("limits")}
      </p>
      <SwitchRow
        label={msg("scripts")}
        detail={
          scriptsOff
            ? msg("disabled")
            : msg("isolated")
        }
        on={run.scripts && !scriptsOff}
        disabled={scriptsOff}
        onClick={() => onChange({ ...run, scripts: !run.scripts })}
      />
      <SwitchRow
        label={msg("commands")}
        detail={
          commandsOff
            ? msg("disabled")
            : msg("commandHint")
        }
        on={run.commands && !commandsOff}
        disabled={commandsOff}
        onClick={() => onChange({ ...run, commands: !run.commands })}
      />
      {failed && !scriptsOff && (
        <SwitchRow
          label={msg("without")}
          detail={
            <>
              {msg("warn")}{" "}<button type="button" className="text-[var(--accent-ink)] underline" onClick={() => setActivity(true)}>{msg("activity")}</button>{msg("period")}
            </>
          }
          on={run.unisolated}
          onClick={() => onChange({ ...run, unisolated: !run.unisolated })}
        />
      )}
    </section>
  );
}
