import { useState } from "react";
import { sk } from "../../../lib/skillsCopy";
import { setBuiltinEnabled } from "../../../lib/pluginRest";
import type { BuiltinPlugin } from "../../../types/plugins";
import { GlobeIcon, MonitorIcon } from "../../icons";
import { ToggleSwitch } from "../../ToggleSwitch";
import { secondaryButtonClass } from "../SettingRow";
import { tabClass } from "./helpers";
import { PluginHeader } from "./PluginHeader";

export function BuiltinIcon({ id, large }: { id: BuiltinPlugin["id"]; large?: boolean }) {
  const Icon = id === "browser" ? GlobeIcon : MonitorIcon;
  return (
    <span className={`flex shrink-0 items-center justify-center border border-[var(--border)] bg-[var(--field-bg)] ${large ? "h-14 w-14 rounded-xl" : "h-7 w-7 rounded-lg"}`}>
      <Icon className={large ? "h-6 w-6" : "h-4 w-4"} />
    </span>
  );
}

export function BuiltinView({ item, onBack, onChanged, onOpenBrowser, onOpenWorkspaces }: {
  item: BuiltinPlugin;
  onBack: () => void;
  onChanged: () => void;
  onOpenBrowser: () => void;
  onOpenWorkspaces: () => void;
}) {
  const browser = item.id === "browser";
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [permissions, setPermissions] = useState(false);
  const toggle = async () => {
    setError(null);
    setSaving(true);
    const result = await setBuiltinEnabled(item.id, !item.enabled);
    if ("error" in result) setError(result.error);
    else onChanged();
    setSaving(false);
  };
  return (
    <div className="flex flex-col gap-5">
      <PluginHeader name={sk(item.id)} source={sk("builtins")} onBack={onBack} icon={<BuiltinIcon id={item.id} large />}>
        <span className="text-sm text-[var(--muted)]">{sk(item.enabled ? "on" : "off")}</span>
        <ToggleSwitch label={sk(item.enabled ? "disable" : "enable")} on={item.enabled} onClick={toggle} disabled={saving} />
      </PluginHeader>
      {error && <p role="alert" className="text-sm text-[var(--danger)]">{error}</p>}
      <div className="flex flex-wrap border-b border-[var(--border)]">
        <button type="button" className={tabClass(!permissions)} aria-pressed={!permissions} onClick={() => setPermissions(false)}>{sk("overview")}</button>
        <button type="button" className={tabClass(permissions)} aria-pressed={permissions} onClick={() => setPermissions(true)}>{sk("permissions")}</button>
      </div>
      <div className="flex flex-col gap-4 text-sm leading-relaxed">
        <p>{sk(browser ? "browserIntro" : "computerIntro")}</p>
        {permissions ? (
          <>
            <p className="rounded-lg bg-[var(--card-bg)] p-4">{sk(browser ? "browserAccess" : "computerAccess")}</p>
            {browser && (
              <div className="flex flex-wrap gap-2">
                <button type="button" className={secondaryButtonClass} onClick={onOpenBrowser}>{sk("browserSettings")}</button>
                <button type="button" className={secondaryButtonClass} onClick={onOpenWorkspaces}>{sk("workspaceSettings")}</button>
              </div>
            )}
          </>
        ) : (
          <>
            <h3 className="font-semibold">{sk("includedTools")}</h3>
            {item.tools.length > 0 ? (
              <div className="flex flex-wrap gap-2">
                {item.tools.map((tool) => <code className="break-all rounded bg-[var(--card-bg)] px-2 py-1 text-xs" key={tool}>{tool}</code>)}
              </div>
            ) : <p className="text-[var(--muted)]">{sk("labTools")}</p>}
          </>
        )}
      </div>
    </div>
  );
}
