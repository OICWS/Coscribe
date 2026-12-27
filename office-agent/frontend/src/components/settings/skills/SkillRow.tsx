import { sk } from "../../../lib/skillsCopy";
import { originLabel, skillSource, canToggle, isBuiltin, type ListEntry } from "./helpers";
import { SkillBadge } from "./badges";
import { SkillMenu } from "./SkillMenu";
import { PluginRow } from "./PluginRow";

export function SkillRow({ entry, onOpen, onToggle, onRemove }: {
  entry: ListEntry;
  onOpen: () => void;
  onToggle: () => void;
  onRemove: () => void;
}) {
  const plugin = entry.kind === "plugin";
  const item = plugin ? entry.info : entry.skill;
  const enabled = plugin ? entry.enabled : entry.skill.enabled;
  const conflict = plugin ? entry.skills.some((skill) => skill.conflict) : entry.skill.conflict;
  const parts = plugin ? [...new Set(entry.info.components?.map((part) => sk(`kind_${part.kind}`)))] : [];
  const type = plugin ? parts.join(" + ") || sk("count", { count: entry.skills.length }) : sk("kind_skill");
  const source = conflict ? skillSource(item) : [originLabel(item), item.source_repo || (plugin && entry.info.author)].filter(Boolean).join(" · ");
  const editable = canToggle(entry);
  const declared = plugin && !entry.skills.length;
  const status = declared ? sk("declared") : conflict && !editable ? sk("conflict") : !enabled ? sk("off") : conflict ? sk("selected") : null;
  return (
    <PluginRow title={item.name} icon={<SkillBadge />} metadata={[source, type, item.description].filter(Boolean).join(" · ")} status={status} onOpen={onOpen}
      actions={(editable || declared) && (
        <SkillMenu label={item.name} enabled={enabled} removable={!isBuiltin(entry)} sourceId={item.source_id}
          plugin={plugin} onToggle={editable ? onToggle : undefined} onRemove={onRemove} />
      )}
    />
  );
}
