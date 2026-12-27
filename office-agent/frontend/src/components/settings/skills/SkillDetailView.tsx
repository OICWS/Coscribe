import { sk } from "../../../lib/skillsCopy";
import { useEffect, useState } from "react";
import { getTools } from "../../../lib/rest";
import { getSkillFileContent, getSkillFiles } from "../../../lib/pluginRest";
import type { SkillInfo } from "../../../types/plugins";
import { ListSkeleton } from "../../Skeleton";
import { primaryButtonClass } from "../SettingRow";
import { PluginHeader } from "./PluginHeader";
import { ToggleSwitch } from "../../ToggleSwitch";
import { skillSource, isSelected, PREVIEWABLE, extension, shortDate, tabClass } from "./helpers";
import { SkillBadge } from "./badges";
import { SkillMenu } from "./SkillMenu";
import { ContentBrowser } from "./PackageContents";

export function SkillDetailView({
  skill,
  backLabel,
  onBack,
  onSelect,
  onToggle,
  onRemove,
}: {
  skill: SkillInfo;
  backLabel: string;
  onBack: () => void;
  onSelect: () => void;
  onToggle: () => void;
  onRemove: () => void;
}) {
  const [tab, setTab] = useState<"overview" | "contents">("overview");
  const [files, setFiles] = useState<string[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [mentionedTools, setMentionedTools] = useState<string[]>([]);

  const activeSource = isSelected(skill);
  const inspectable = activeSource || !!skill.source_id;
  useEffect(() => {
    if (!inspectable) return;
    let cancelled = false;
    getSkillFiles(skill.name, skill.source_id)
      .then((result) => {
        if (cancelled) return;
        setFiles(result.files);
        setSelected(result.files.includes("SKILL.md") ? "SKILL.md" : (result.files[0] ?? null));
      })
      .catch(() => !cancelled && setFiles([]));
    return () => {
      cancelled = true;
    };
  }, [skill.name, skill.source_id, inspectable]);

  // Which of coscribe's tools the skill names, from its text files only.
  useEffect(() => {
    if (!inspectable || tab !== "overview" || !files) return;
    let cancelled = false;
    const textFiles = files.filter((path) => PREVIEWABLE.has(extension(path))).slice(0, 40);
    Promise.all([getTools(), ...textFiles.map((path) => getSkillFileContent(skill.name, path, skill.source_id))])
      .then(([tools, ...contents]) => {
        if (cancelled) return;
        const text = contents.map((c) => ("content" in c ? c.content : "")).join("\n");
        setMentionedTools(tools.tools.map((t) => t.name).filter((name) => new RegExp(`\\b${name}\\b`).test(text)).sort());
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [tab, files, skill.name, skill.source_id, inspectable]);

  const removable = skill.source !== "builtin" && !skill.plugin;

  return (
    <div className="@container flex h-full min-h-0 flex-col gap-5">
      <PluginHeader name={skill.name} onBack={onBack} backLabel={backLabel} icon={<SkillBadge large />}
        source={skillSource(skill)}>
        {activeSource && <ToggleSwitch on={skill.enabled} onClick={onToggle} label={skill.enabled ? sk("disable") : sk("enable")} />}
        {activeSource && removable && <SkillMenu label={skill.name} sourceId={skill.source_id} enabled={skill.enabled} removable onToggle={onToggle} onRemove={onRemove} />}
      </PluginHeader>
      {skill.conflict && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl bg-[var(--card-bg)] p-4 text-sm">
          <div className="min-w-0 flex-1 basis-44">
            <p className="font-medium">{activeSource ? sk("selected") : sk("conflictHint")}</p>
            <p className="break-all text-[var(--muted)]">{skill.source_id}</p>
          </div>
          {!activeSource && skill.source_id && <button type="button" className={primaryButtonClass} onClick={onSelect}>{sk("selectSource")}</button>}
        </div>
      )}
      <div className="flex flex-wrap border-b border-[var(--border)]">
        <button type="button" className={tabClass(tab === "overview")} onClick={() => setTab("overview")}>
          {sk("overview")}
        </button>
        {inspectable && <button type="button" className={tabClass(tab === "contents")} onClick={() => setTab("contents")}>
          {sk("contents")}{files ? <span className="text-[var(--muted)]"> &middot; {files.length}</span> : null}
        </button>}
      </div>

      {tab === "overview" ? (
        <div className="flex flex-col gap-4">
          <p className="text-[15px] leading-relaxed">{skill.description}</p>
          <p className="text-sm text-[var(--muted)]">
            {skill.plugin ? sk("part", { name: skill.plugin }) : sk("kind_skill")} {sk("updated")} {shortDate(skill.updated)}
          </p>
          {skill.source === "anthropic" && (
            <p className="text-sm text-[var(--muted)]">
              {sk("licenseInfo")}
            </p>
          )}
          {mentionedTools.length > 0 && (
            <div>
              <div className="mb-1.5 text-xs font-medium uppercase tracking-wide text-[var(--muted)]">{sk("tools")}</div>
              <div className="flex flex-wrap gap-1.5">
                {mentionedTools.map((name) => (
                  <code key={name} className="rounded bg-[var(--card-bg)] px-1.5 py-0.5 font-mono text-xs">
                    {name}
                  </code>
                ))}
              </div>
            </div>
          )}
        </div>
      ) : files === null ? (
        <ListSkeleton label={sk("loading")} />
      ) : (
        <ContentBrowser files={files} source={skill.source_id ?? skill.name} selected={selected} onSelect={setSelected}
          load={(path) => getSkillFileContent(skill.name, path, skill.source_id)} />
      )}
    </div>
  );
}
