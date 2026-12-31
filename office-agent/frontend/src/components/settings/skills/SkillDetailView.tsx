import { uploadCreationKey } from "./createdPlugins";
import { sk } from "../../../lib/skillsCopy";
import { useEffect, useState } from "react";
import { getTools } from "../../../lib/rest";
import { getSkillFileContent, getSkillFiles } from "../../../lib/pluginRest";
import type { SkillInfo } from "../../../types/plugins";
import { useFetchOnActive } from "../../../lib/useFetchOnActive";
import { FetchRetry } from "../FetchRetry";
import { PluginHeader } from "./PluginHeader";
import { ToggleSwitch } from "../../ToggleSwitch";
import { skillSource, skillTitle, PREVIEWABLE, extension, shortDate } from "./helpers";
import { SkillBadge } from "./badges";
import { SkillMenu } from "./SkillMenu";
import { ContentBrowser, FileTabs } from "./PackageContents";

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
  const [showFiles, setShowFiles] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [mentionedTools, setMentionedTools] = useState<string[]>([]);

  const identity = skill.identity ?? skill.name;
  const folder = useFetchOnActive(true, () => getSkillFiles(identity, skill.source_id), { files: [] });
  const files = folder.status === "success" ? folder.data.files : null;

  // Which of coscribe's tools the skill names, from its text files only.
  useEffect(() => {
    if (showFiles || !files) return;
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
  }, [showFiles, files, identity, skill.source_id]);

  const removable = skill.source !== "builtin" && !skill.plugin;

  return (
    <div className="@container flex min-w-0 flex-col gap-6 max-sm:gap-4">
      <PluginHeader name={skillTitle(skill)} onBack={onBack} backLabel={backLabel} icon={<SkillBadge large />}
        source={skillSource(skill)}>
        <ToggleSwitch on={skill.enabled} onClick={onToggle} label={skill.enabled ? sk("disable") : sk("enable")} />
        {removable && <SkillMenu creationKey={uploadCreationKey(skill)} label={skillTitle(skill)} identity={identity} sourceId={skill.source_id} enabled={skill.enabled} removable onToggle={onToggle} onRemove={onRemove} />}
      </PluginHeader>
      <FileTabs files={showFiles} onChange={setShowFiles} count={files?.length} />
      {!showFiles ? (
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
        <FetchRetry status={folder.status} error={folder.error} onRetry={folder.retry} />
      ) : (
        <ContentBrowser files={files} source={skill.source_id ?? ""} selected={selected ?? (files.includes("SKILL.md") ? "SKILL.md" : null)} onSelect={setSelected}
          name={skillTitle(skill)} updated={skill.updated} download={{ identity, plugin: false }}
          load={(path) => getSkillFileContent(identity, path, skill.source_id)} />
      )}
    </div>
  );
}
