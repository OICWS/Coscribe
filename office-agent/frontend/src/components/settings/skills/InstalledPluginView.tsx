import { sk } from "../../../lib/skillsCopy";
import { ArrowLeftIcon } from "../../icons";
import { ToggleSwitch } from "../../ToggleSwitch";
import { SOURCE_BYLINE, shortDate, type ListEntry } from "./helpers";
import { SkillBadge } from "./badges";
import { SkillMenu } from "./SkillMenu";

type PluginEntry = Extract<ListEntry, { kind: "plugin" }>;

/** An added plugin: what it is, and its skills, each opening its own page. */
export function InstalledPluginView({
  entry,
  onBack,
  onOpenSkill,
  onToggle,
  onRemove,
}: {
  entry: PluginEntry;
  onBack: () => void;
  onOpenSkill: (name: string) => void;
  onToggle: () => void;
  onRemove: () => void;
}) {
  const { info, skills } = entry;
  const byline = info.author ? sk("author", { name: info.author }) : sk(SOURCE_BYLINE[entry.source]).replace(/^./, (c) => c.toUpperCase());
  return (
    <div className="flex flex-col gap-5">
      <button type="button" className="flex w-fit items-center gap-2 text-[15px] text-[var(--fg)] hover:opacity-70" onClick={onBack}>
        <ArrowLeftIcon className="h-4 w-4" /> {sk("yourSkills")}
      </button>
      <div className="flex items-center gap-4">
        <SkillBadge large />
        <div className="min-w-0 flex-1">
          <div className="truncate text-lg font-semibold">{info.name}</div>
          <div className="text-sm text-[var(--muted)]">
            {byline}
            {info.version && <> &middot; v{info.version}</>} {sk("updated")} {shortDate(entry.updated)}
          </div>
        </div>
        <ToggleSwitch on={entry.enabled} onClick={onToggle} label={entry.enabled ? sk("disable") : sk("enable")} />
        <SkillMenu label={info.name} enabled={entry.enabled} removable={entry.source !== "builtin"} plugin onToggle={onToggle} onRemove={onRemove} />
      </div>
      {info.description && <p className="text-[15px] leading-relaxed">{info.description}</p>}
      <div>
        <div className="mb-2 flex items-center gap-2 text-sm font-medium">
          {sk("skills")} <span className="rounded-full bg-[var(--card-bg)] px-2 py-0.5 text-xs tabular-nums text-[var(--muted)]">{skills.length}</span>
        </div>
        <div className="flex flex-wrap gap-2">
          {skills.map((skill) => (
            <button
              key={skill.name}
              type="button"
              title={skill.description}
              className={`rounded-full border border-[var(--border)] px-3 py-1 text-[13px] hover:bg-[var(--card-bg)] ${
                skill.enabled ? "" : "text-[var(--muted)] line-through"
              }`}
              onClick={() => onOpenSkill(skill.name)}
            >
              {skill.name}
            </button>
          ))}
        </div>
      </div>
      {info.tools.length > 0 && (
        <p className="text-sm text-[var(--muted)]">
          {sk("builtInTools", { count: info.tools.length, tools: info.tools.join(", ") })}
        </p>
      )}
      {info.unused.length > 0 && (
        <p className="text-sm text-[var(--muted)]">
          {sk("unused", { items: formatList(info.unused) })}
        </p>
      )}
    </div>
  );
}

function formatList(items: string[]): string {
  if (items.length <= 1) return items.join("");
  return sk("list", { name: items.slice(0, -1).join(", "), detail: items[items.length - 1] });
}
