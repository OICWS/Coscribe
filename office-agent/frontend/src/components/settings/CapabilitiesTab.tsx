import { cap } from "../../lib/capabilitiesCopy";
import { t } from "../../lib/i18n";
import { useEffect, useState } from "react";
import { getCapabilities, getScriptIsolation, retestScriptIsolation, setCapability } from "../../lib/rest";
import { useCodePermissions } from "../../lib/useCodePermissions";
import { useCodeStatus } from "../../lib/useCodeStatus";
import type { Capabilities, ScriptIsolation } from "../../types/settings";
import { CHECK_WORDS } from "./checkWords";
import { ToggleSwitch } from "../ToggleSwitch";
import { AdvancedSection } from "./AdvancedSection";
import { CommandRows } from "./CommandRows";
import { ConfiguredModelSelect } from "./ConfiguredModelSelect";
import { CODE_MODEL_KEY, CODE_MODULE_ENABLED_KEY } from "./fields";
import { SettingRow, SettingRows, SettingsSection, SubRows } from "./SettingRow";
import { useCommandSandbox } from "./useCommandSandbox";
import { ListSkeleton } from "../Skeleton";

function useCapabilities(active: boolean) {
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (active) getCapabilities().then(setCapabilities, () => setError(cap("readFailed")));
  }, [active]);
  const set = (name: keyof Capabilities, on: boolean) => {
    setError(null);
    setCapability(name, on).then(setCapabilities, (err: unknown) => setError(err instanceof Error ? err.message : cap("saveFailed")));
  };
  return { capabilities, error, set };
}

/** The isolation check, run by Coscribe itself: nothing shows while it holds, one line with a
 * way to try again when it doesn't. */
function useScriptIsolation(active: boolean) {
  const [status, setStatus] = useState<ScriptIsolation | null>(null);
  const [checking, setChecking] = useState(false);
  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    getScriptIsolation()
      .then((result) => (result.state === "untested" ? retestScriptIsolation() : result))
      .then((result) => !cancelled && setStatus(result))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [active]);
  const retry = () => {
    setChecking(true);
    retestScriptIsolation()
      .then(setStatus, () => undefined)
      .finally(() => setChecking(false));
  };
  return { status, checking, retry };
}

function isolationProblem(status: ScriptIsolation | null): string | null {
  if (status?.state === "setup_failed") return cap("missing", { name: status.detail });
  if (status?.state === "failed")
    return cap("disabled", { name: (
      CHECK_WORDS[status.failed] ?? status.failed
    ).toLowerCase() });
  return null;
}

function ScriptsRow({ active, on, toggle }: { active: boolean; on: boolean; toggle: () => void }) {
  const isolation = useScriptIsolation(active);
  const problem = isolationProblem(isolation.status);
  return (
    <SettingRow
      label={t("scripts")}
      description={
        <>
          {cap("scripts")}
          {on && problem && (
            <span className="mt-1 block text-[var(--danger)]">
              {isolation.checking ? cap("recheck") : problem}{" "}
              {!isolation.checking && (
                <button type="button" className="underline" onClick={isolation.retry}>
                  {cap("retry")}
                </button>
              )}
            </span>
          )}
        </>
      }
      control={<ToggleSwitch label={t("scripts")} on={on} onClick={toggle} />}
    />
  );
}

interface CodeRowsProps {
  values: Record<string, string>;
  onChange: (key: string, value: string) => void;
  code: ReturnType<typeof useCodeStatus>;
}

/** Handing work to Code is only a switch: Codex itself is a download the person starts, under Advanced. */
function CodeRows({ values, onChange, code }: CodeRowsProps) {
  const approvals = useCodePermissions();
  const on = values[CODE_MODULE_ENABLED_KEY] === "true";
  const problem = code.error ?? code.status?.model_problem;
  return (
    <>
      <SettingRow
        label={t("codeTasks")}
        description={
          <>
            {cap("code")}
            {code.status && !code.status.installed && cap("needsCodex")}
            {on && problem && <span className="mt-1 block text-[var(--danger)]">{problem}</span>}
          </>
        }
        control={<ToggleSwitch label={t("codeTasks")} on={on} onClick={() => onChange(CODE_MODULE_ENABLED_KEY, on ? "false" : "true")} />}
      />
      {on && (
        <SubRows>
          <SettingRow
            label={t("codeModel")}
            description={cap("model")}
            control={<ConfiguredModelSelect ariaLabel={t("codeModel")} value={values[CODE_MODEL_KEY] ?? ""} onChange={(v) => onChange(CODE_MODEL_KEY, v)} />}
          />
          {approvals.permissions && (
            <SettingRow
              label={t("withoutAsking")}
              description={cap("ask")}
              control={
                <ToggleSwitch
                  label={t("withoutAsking")}
                  on={approvals.permissions.apply_code_change === "allow"}
                  onClick={() => approvals.set("apply_code_change", approvals.permissions?.apply_code_change === "allow" ? "ask" : "allow")}
                />
              }
            />
          )}
        </SubRows>
      )}
    </>
  );
}

interface CapabilitiesTabProps {
  active: boolean;
  values: Record<string, string>;
  onChange: (key: string, value: string) => void;
  onOpenEnvironments: () => void;
  onOpenActivity: () => void;
}

/** Everything Coscribe may do on this computer, one switch each (#588). Coscribe sets up what a
 * switch needs (a sandbox, a check) itself; a large download is the person's to start, under
 * Advanced. An environment or a mode can only narrow what is on here. */
export function CapabilitiesTab({ active, values, onChange, onOpenEnvironments, onOpenActivity }: CapabilitiesTabProps) {
  const { capabilities, error, set } = useCapabilities(active);
  const sandbox = useCommandSandbox(active);
  const code = useCodeStatus();

  if (capabilities === null) {
    return error ? <p className="text-sm text-[var(--muted)]">{error}</p> : <ListSkeleton label={t("loadingList")} rows={4} />;
  }
  return (
    <div className="flex flex-col gap-10">
      <SettingsSection title={cap("title")}>
        {error && <p className="text-sm text-[var(--danger)]">{error}</p>}
        <SettingRows>
          <SettingRow
            label={t("editFiles")}
            description={cap("files")}
            control={<ToggleSwitch label={t("editFiles")} on={capabilities.files} onClick={() => set("files", !capabilities.files)} />}
          />
          {capabilities.files && (
            <SubRows>
              <SettingRow
                label={t("artifacts")}
                description={t("artifactsInfo")}
                control={<ToggleSwitch label={t("artifacts")} on={capabilities.artifacts} onClick={() => set("artifacts", !capabilities.artifacts)} />}
              />
            </SubRows>
          )}
          <ScriptsRow active={active} on={capabilities.scripts} toggle={() => set("scripts", !capabilities.scripts)} />
          <CommandRows capabilities={capabilities} set={set} control={sandbox} onOpenEnvironments={onOpenEnvironments} onOpenActivity={onOpenActivity} />
          <CodeRows values={values} onChange={onChange} code={code} />
        </SettingRows>
      </SettingsSection>
      <AdvancedSection active={active} code={code} codexRunsSandbox={sandbox.sandbox?.source !== "bundled"} />
    </div>
  );
}
