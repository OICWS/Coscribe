import { uploadCreationKey } from "./createdPlugins";
import { sk } from "../../../lib/skillsCopy";
import { entryKey, originLabel, skillTitle, canToggle, isBuiltin, type ListEntry } from "./helpers";
import { SkillBadge } from "./badges";
import { SkillMenu } from "./SkillMenu";
import { PluginRow } from "./PluginRow";

export function SkillRow({ entry, hasConnection, onOpen, onSetup, onToggle, onRemove }: {
  entry: ListEntry;
  hasConnection: boolean;
  onOpen: () => void;
  onSetup?: () => void;
  onToggle: () => void;
  onRemove: () => void;
}) {
  const plugin = entry.kind === "plugin";
  const item = plugin ? entry.info : entry.skill;
  const enabled = plugin ? entry.enabled : entry.skill.enabled;
  const title = plugin ? item.name : skillTitle(entry.skill);
  const parts = plugin ? [...new Set(entry.info.components?.map((part) => sk(`kind_${part.kind}`)))] : [];
  const type = plugin ? parts.join(" + ") || sk("count", { count: entry.skills.length }) : sk("kind_skill");
  const source = item.source_repo || (plugin && entry.info.author);
  const editable = canToggle(entry);
  const declared = plugin && !entry.skills.length;
  let status: string | undefined;
  if (declared && !hasConnection && !onSetup) status = sk("declared");
  if (!declared && !enabled) status = sk(plugin ? "skillsOff" : "off");
  return (
    <PluginRow rowKey={entryKey(entry)} title={title} badge={originLabel(item)} icon={<SkillBadge />} metadata={[type, source].filter(Boolean).join(" · ")} status={status} onOpen={onOpen}
      onSetup={onSetup}
      actions={
        <SkillMenu creationKey={uploadCreationKey(item)} label={title} identity={plugin ? item.name : entry.skill.identity} enabled={enabled} removable={!isBuiltin(entry)} sourceId={item.source_id}
          plugin={plugin} onToggle={editable ? onToggle : undefined} onRemove={onRemove} />
      }
    />
  );
}
