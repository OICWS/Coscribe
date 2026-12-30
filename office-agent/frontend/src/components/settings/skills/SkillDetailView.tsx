import { uploadCreationKey } from "./createdPlugins";
import { sk } from "../../../lib/skillsCopy";
import { useEffect, useState } from "react";
import { getTools } from "../../../lib/rest";
import { getSkillFileContent, getSkillFiles } from "../../../lib/pluginRest";
import type { SkillInfo } from "../../../types/plugins";
import { ListSkeleton } from "../../Skeleton";
import { PluginHeader } from "./PluginHeader";
import { ToggleSwitch } from "../../ToggleSwitch";
import { skillSource, skillTitle, PREVIEWABLE, extension, shortDate, tabClass } from "./helpers";
import { SkillBadge } from "./badges";
import { SkillMenu } from "./SkillMenu";
import { ContentBrowser } from "./PackageContents";

export function SkillDetailView({
  skill,
  backLabel,
  onBack,
  onToggle,
  onRemove,
}: {
  skill: SkillInfo;
  backLabel: string;
  onBack: () => void;
  onToggle: () => void;
  onRemove: () => void;
}) {
  const [tab, setTab] = useState<"overview" | "contents">("overview");
  const [files, setFiles] = useState<string[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [mentionedTools, setMentionedTools] = useState<string[]>([]);

  const identity = skill.identity ?? skill.name;
  useEffect(() => {
    let cancelled = false;
    getSkillFiles(identity, skill.source_id)
      .then((result) => {
        if (cancelled) return;
        setFiles(result.files);
        setSelected(result.files.includes("SKILL.md") ? "SKILL.md" : (result.files[0] ?? null));
      })
      .catch(() => !cancelled && setFiles([]));
    return () => {
      cancelled = true;
    };
  }, [identity, skill.source_id]);

  // Which of coscribe's tools the skill names, from its text files only.
  useEffect(() => {
    if (tab !== "overview" || !files) return;
    let cancelled = false;
    const textFiles = files.filter((path) => PREVIEWABLE.has(extension(path))).slice(0, 40);
    Promise.all([getTools(), ...textFiles.map((path) => getSkillFileContent(identity, path, skill.source_id))])
      .then(([tools, ...contents]) => {
        if (cancelled) return;
        const text = contents.map((c) => ("content" in c ? c.content : "")).join("\n");
        setMentionedTools(tools.tools.map((t) => t.name).filter((name) => new RegExp(`\\b${name}\\b`).test(text)).sort());
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [tab, files, identity, skill.source_id]);

  const removable = skill.source !== "builtin" && !skill.plugin;

  return (
    <div className="@container flex h-full min-h-0 flex-col gap-5">
      <PluginHeader name={skillTitle(skill)} onBack={onBack} backLabel={backLabel} icon={<SkillBadge large />}
        source={skillSource(skill)}>
        <ToggleSwitch on={skill.enabled} onClick={onToggle} label={skill.enabled ? sk("disable") : sk("enable")} />
        {removable && <SkillMenu creationKey={uploadCreationKey(skill)} label={skillTitle(skill)} identity={identity} sourceId={skill.source_id} enabled={skill.enabled} removable onToggle={onToggle} onRemove={onRemove} />}
      </PluginHeader>
      <div className="flex flex-wrap border-b border-[var(--border)]">
        <button type="button" className={tabClass(tab === "overview")} onClick={() => setTab("overview")}>
          {sk("overview")}
        </button>
        <button type="button" className={tabClass(tab === "contents")} onClick={() => setTab("contents")}>
          {sk("contents")}{files ? <span className="text-[var(--muted)]"> &middot; {files.length}</span> : null}
        </button>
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
          load={(path) => getSkillFileContent(identity, path, skill.source_id)} />
      )}
    </div>
  );
}
