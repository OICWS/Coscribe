import { useState } from "react";
import { sk } from "../../../lib/skillsCopy";
import type { BuiltinPlugin } from "../../../types/plugins";
import { GlobeIcon } from "../../icons";
import { secondaryButtonClass } from "../SettingRow";
import { tabClass } from "./helpers";
import { PluginHeader } from "./PluginHeader";

export function BuiltinIcon({ large }: { id: BuiltinPlugin["id"]; large?: boolean }) {
  return (
    <span className={`flex shrink-0 items-center justify-center border border-[var(--border)] bg-[var(--field-bg)] ${large ? "h-14 w-14 rounded-xl" : "h-7 w-7 rounded-lg"}`}>
      <GlobeIcon className={large ? "h-6 w-6" : "h-4 w-4"} />
    </span>
  );
}

export function BuiltinView({ item, backLabel, onBack, onOpenBrowser, onOpenWorkspaces }: {
  item: BuiltinPlugin;
  backLabel: string;
  onBack: () => void;
  onOpenBrowser: () => void;
  onOpenWorkspaces: () => void;
}) {
  const [permissions, setPermissions] = useState(false);
  return (
    <div className="flex flex-col gap-5">
      <PluginHeader name={sk(item.id)} source={sk("builtins")} onBack={onBack} backLabel={backLabel} icon={<BuiltinIcon id={item.id} large />}>
      </PluginHeader>
      <div className="flex flex-wrap border-b border-[var(--border)]">
        <button type="button" className={tabClass(!permissions)} aria-pressed={!permissions} onClick={() => setPermissions(false)}>{sk("overview")}</button>
        <button type="button" className={tabClass(permissions)} aria-pressed={permissions} onClick={() => setPermissions(true)}>{sk("permissions")}</button>
      </div>
      <div className="flex flex-col gap-4 text-sm leading-relaxed">
        <p>{sk("browserIntro")}</p>
        {permissions ? (
          <>
            <p className="rounded-lg bg-[var(--card-bg)] p-4">{sk("browserAccess")}</p>
              <div className="flex flex-wrap gap-2">
                <button type="button" className={secondaryButtonClass} onClick={onOpenBrowser}>{sk("browserSettings")}</button>
                <button type="button" className={secondaryButtonClass} onClick={onOpenWorkspaces}>{sk("workspaceSettings")}</button>
              </div>
          </>
        ) : (
          <>
            <h3 className="font-semibold">{sk("includedTools")}</h3>
            {item.tools.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {item.tools.map((tool) => <code className="break-all rounded bg-[var(--card-bg)] px-2 py-1 text-xs" key={tool}>{tool}</code>)}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
