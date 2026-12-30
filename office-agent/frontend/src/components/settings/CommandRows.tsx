import { cap } from "../../lib/capabilitiesCopy";
import { t } from "../../lib/i18n";
import { useEffect, useRef, useState } from "react";
import type { Capabilities, CommandSandbox } from "../../types/settings";
import { ConfirmDialog } from "../ConfirmDialog";
import { SelectMenu } from "../SelectMenu";
import { ToggleSwitch } from "../ToggleSwitch";
import { secondaryButtonClass, SettingRow, SubRows } from "./SettingRow";
import type { useCommandSandbox } from "./useCommandSandbox";

type SandboxChoice = "none" | "basic" | "full";

const SANDBOX_OPTIONS: { value: SandboxChoice; label: Parameters<typeof cap>[0] }[] = [
  { value: "basic", label: "basic" },
  { value: "full", label: "full" },
  { value: "none", label: "none" },
];

const SANDBOX_TEXT: Record<SandboxChoice, Parameters<typeof cap>[0]> = {
  basic: "basicHint",
  full: "fullHint",
  none: "noneHint",
};

function sandboxChoice(sandbox: CommandSandbox | null): SandboxChoice {
  if (sandbox?.state !== "ready") return "none";
  return sandbox.mode === "unelevated" ? "basic" : "full";
}

/** Moves the command sandbox to the one picked: removes the one in use, sets the other up, and
 * goes back to what was there when that fails (the full sandbox needs an administrator). */
function useSandboxChoice(control: ReturnType<typeof useCommandSandbox>) {
  const { sandbox, busy } = control;
  const current = sandboxChoice(sandbox);
  const [wanted, setWanted] = useState<SandboxChoice | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const previous = useRef<SandboxChoice>("none");
  const attempted = useRef<SandboxChoice | null>(null);
  useEffect(() => {
    if (wanted === null || busy || sandbox === null) return;
    if (wanted === current) {
      attempted.current = null;
      setWanted(null);
    } else if (sandbox.state === "ready") {
      control.remove();
    } else if (attempted.current !== wanted) {
      attempted.current = wanted;
      control.setUp(wanted === "full" ? "elevated" : "unelevated");
    } else {
      const back = previous.current === wanted ? "none" : previous.current;
      setNotice(cap("failed", {
        name: cap(wanted === "full" ? "fullFailed" : "basicFailed"),
        detail: cap(SANDBOX_OPTIONS.find((o) => o.value === back)?.label ?? "none").toLowerCase(),
      }));
      attempted.current = null;
      previous.current = back;
      setWanted(back === "none" ? null : back);
    }
  }, [wanted, busy, sandbox, current, control]);
  const pick = (choice: SandboxChoice) => {
    if (choice === current && wanted === null) return;
    setNotice(null);
    previous.current = current;
    attempted.current = null;
    setWanted(choice);
  };
  return { value: wanted ?? current, working: wanted !== null || busy, notice, pick };
}

// Turning commands on, and then letting them run outside the sandbox, are two separate risks,
// each confirmed once (decision 0022).
const CONFIRMATIONS = {
  commands: {
    title: "enable",
    description:
      "enableHint",
    confirmLabel: "turnOn",
  },
  commands_without_sandbox: {
    title: "disable",
    description:
      "disableHint",
    confirmLabel: "allow",
  },
} as const;

interface CommandRowsProps {
  capabilities: Capabilities;
  set: (name: keyof Capabilities, on: boolean) => void;
  control: ReturnType<typeof useCommandSandbox>;
  onOpenEnvironments: () => void;
  onOpenActivity: () => void;
}

/** Run commands, and under it the sandbox they run in. Coscribe sets the sandbox up itself; a
 * person only picks which one. */
export function CommandRows({ capabilities, set, control, onOpenEnvironments, onOpenActivity }: CommandRowsProps) {
  const [confirm, setConfirm] = useState<keyof typeof CONFIRMATIONS | null>(null);
  const sandbox = control.sandbox;
  const choice = useSandboxChoice(control);
  const supported = sandbox !== null && sandbox.state !== "unsupported";
  const pickSandbox = (next: SandboxChoice) => {
    if (next === "none" && !capabilities.commands_without_sandbox) setConfirm("commands_without_sandbox");
    else choice.pick(next);
  };
  const confirmed = (what: keyof typeof CONFIRMATIONS) => {
    setConfirm(null);
    set(what, true);
    if (what === "commands_without_sandbox") choice.pick("none");
    else if (supported && sandbox.state !== "ready") choice.pick("basic");
  };
  return (
    <>
      <SettingRow
        label={t("commands")}
        description={cap("commands")}
        control={<ToggleSwitch label={t("commands")} on={capabilities.commands} onClick={() => (capabilities.commands ? set("commands", false) : setConfirm("commands"))} />}
      />
      {capabilities.commands && (
        <SubRows>
          <SettingRow
            label={t("sandbox")}
            description={
              sandbox?.state === "unsupported" ? (
                cap("unsupported")
              ) : (
                <>
                  {cap(SANDBOX_TEXT[choice.value])}
                  {choice.working && <span className="mt-1 block">{cap("setup")}</span>}
                  {choice.notice && <span className="mt-1 block text-[var(--danger)]">{choice.notice}</span>}
                </>
              )
            }
            control={supported ? <SelectMenu ariaLabel={t("sandbox")} value={choice.value} options={SANDBOX_OPTIONS.map(({ value, label }) => ({ value, label: cap(label) }))} onChange={pickSandbox} /> : null}
          />
          <SettingRow
            label={t("privateFolders")}
            description={cap("folders")}
            control={
              <button type="button" className={secondaryButtonClass} onClick={onOpenEnvironments}>
                {cap("manage")}
              </button>
            }
          />
        </SubRows>
      )}
      {confirm && (
        <ConfirmDialog
          title={cap(CONFIRMATIONS[confirm].title)}
          confirmLabel={cap(CONFIRMATIONS[confirm].confirmLabel)}
          description={<>{cap(CONFIRMATIONS[confirm].description)}{confirm === "commands" && <> {cap("recorded")} <button type="button" className="text-[var(--accent-ink)] underline" onClick={onOpenActivity}>{cap("activity")}</button>{cap("end")}</>}</>}
          onCancel={() => setConfirm(null)}
          onConfirm={() => confirmed(confirm)}
        />
      )}
    </>
  );
}
