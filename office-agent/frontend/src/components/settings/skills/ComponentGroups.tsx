import { sk } from "../../../lib/skillsCopy";
import type { PluginComponent, SkillInfo } from "../../../types/plugins";
import { ChevronDownIcon } from "../../icons";
import { CountBadge } from "./badges";
import { isSelected } from "./helpers";

const GROUPS = ["connector", "mcp", "skill", "agent", "command", "hook"] as const;

export function ComponentGroups({ items, skills, onSkill }: {
  items?: PluginComponent[];
  skills?: SkillInfo[];
  onSkill?: (skill: SkillInfo) => void;
}) {
  return GROUPS.map((kind) => {
    const parts = items?.filter((part) => part.kind === kind) ?? [];
    const rows = kind === "skill" && skills?.length ? skills : parts;
    if (!rows.length) return null;
    return (
      <section key={kind} className="flex flex-col gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          {sk(`group_${kind}`)} <CountBadge count={rows.length} />
          {kind !== "skill" && <span className="text-xs font-normal text-[var(--muted)]">{sk("declared")}</span>}
        </h3>
        <div className="divide-y divide-[var(--border)] rounded-xl bg-[var(--card-bg)]/60">
          {rows.map((item, index) => {
            const key = `${item.name}:${index}`;
            const content = (
              <span className="block min-w-0 flex-1 text-sm [overflow-wrap:anywhere]">
                <span className="font-medium">{item.name}</span>
                {item.description && <span className="mt-1 block text-[13px] text-[var(--muted)]">{item.description}</span>}
              </span>
            );
            if (!onSkill || !("enabled" in item)) return <div key={key} className="p-3">{content}</div>;
            return (
              <button key={key} className="flex w-full items-center gap-2 rounded-lg p-3 text-left hover:bg-[var(--card-bg)]"
                type="button" onClick={() => onSkill(item)}>
                {content}
                {!isSelected(item) && <span className="text-xs text-[var(--muted)]">{sk("conflict")}</span>}
                {isSelected(item) && !item.enabled && <span className="text-xs text-[var(--muted)]">{sk("off")}</span>}
                <ChevronDownIcon className="h-4 w-4 -rotate-90 text-[var(--muted)]" />
              </button>
            );
          })}
        </div>
      </section>
    );
  });
}
