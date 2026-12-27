import { useState } from "react";
import { sk } from "../../../lib/skillsCopy";
import type { SkillInfo } from "../../../types/plugins";
import { ToggleSwitch } from "../../ToggleSwitch";
import { skillSource, canToggle, isBuiltin, shortDate, tabClass, type ListEntry } from "./helpers";
import { SkillBadge } from "./badges";
import { SkillMenu } from "./SkillMenu";
import { PluginHeader, Requirements } from "./PluginHeader";
import { ComponentGroups } from "./ComponentGroups";
import { PackageContents } from "./PackageContents";

type PluginEntry = Extract<ListEntry, { kind: "plugin" }>;

export function InstalledPluginView({ entry, onBack, onOpenSkill, onToggle, onRemove }: {
  entry: PluginEntry;
  onBack: () => void;
  onOpenSkill: (skill: SkillInfo) => void;
  onToggle: () => void;
  onRemove: () => void;
}) {
  const { info, skills } = entry;
  const editable = canToggle(entry);
  const [files, setFiles] = useState(false);
  return (
    <div className="@container flex flex-col gap-5">
      <PluginHeader name={info.name} source={skillSource(info)} onBack={onBack} icon={<SkillBadge large />}>
        {editable && <ToggleSwitch on={entry.enabled} onClick={onToggle} label={entry.enabled ? sk("disable") : sk("enable")} />}
        <SkillMenu label={info.name} enabled={entry.enabled} removable={!isBuiltin(entry)} plugin sourceId={info.source_id}
          onToggle={editable ? onToggle : undefined} onRemove={onRemove} />
      </PluginHeader>
      <div className="flex flex-wrap border-b border-[var(--border)]">
        <button type="button" className={tabClass(!files)} aria-pressed={!files} onClick={() => setFiles(false)}>{sk("overview")}</button>
        {info.source_id && <button type="button" className={tabClass(files)} aria-pressed={files} onClick={() => setFiles(true)}>{sk("contents")}</button>}
      </div>
      {files && info.source_id ? <PackageContents name={info.name} sourceId={info.source_id} /> : (
        <div className="grid grid-cols-1 gap-6 @2xl:grid-cols-[minmax(0,1fr)_12rem]">
          <div className="flex min-w-0 flex-col gap-5 text-sm leading-relaxed [overflow-wrap:anywhere]">
            {info.description && <p className="text-[15px]">{info.description}</p>}
            {!editable && skills.length > 0 && <p>{sk("conflictHint")}</p>}
            <ComponentGroups items={info.components} skills={skills} onSkill={onOpenSkill} />
            {info.tools.length > 0 && <p>{sk("builtInTools", { count: info.tools.length, tools: info.tools.join(", ") })}</p>}
            {info.unused.length > 0 && <p className="text-[var(--muted)]">{sk("unused", { items: info.unused.join(", ") })}</p>}
          </div>
          <aside className="flex min-w-0 flex-col gap-4 text-sm [overflow-wrap:anywhere]">
            <div>
              <h3 className="mb-1 font-semibold">{sk("about")}</h3>
              {info.author && <p>{sk("author", { name: info.author })}</p>}
              {info.version && <p>{sk("version", { name: info.version })}</p>}
              {info.license && <p>{sk("licenseName", { name: info.license })}</p>}
              {entry.updated && <p>{shortDate(entry.updated)}</p>}
              <p className="text-[var(--muted)]">{info.source_id}</p>
            </div>
            <div>
              <h3 className="mb-1 font-semibold">{sk("permissions")}</h3>
              <p className="leading-relaxed text-[var(--muted)]">{sk(skills.length ? "skillAccess" : "declaration")}</p>
            </div>
            <Requirements items={info.requirements} />
          </aside>
        </div>
      )}
    </div>
  );
}
