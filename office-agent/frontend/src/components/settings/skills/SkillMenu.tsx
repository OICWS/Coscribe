import { markCreated, useCreatedPlugins } from "./createdPlugins";
import { itemClass, menuClass } from "../../menuStyle";
import { sk } from "../../../lib/skillsCopy";
import { exportSkill } from "../../../lib/pluginRest";
import { saveBlob } from "../../../lib/slides";
import { usePluginMenu } from "../usePluginMenu";
import { MoreIcon } from "../../icons";

/** "Off"/"On" for a skill or a plugin, Export as a .zip and, unless it ships with coscribe, Remove. */
export function SkillMenu({
  label,
  creationKey,
  identity,
  enabled,
  removable,
  plugin = false,
  sourceId,
  onToggle,
  onRemove,
}: {
  label: string;
  creationKey?: string | null;
  identity?: string;
  enabled: boolean;
  removable: boolean;
  /** `label` names a plugin, and Export takes its whole folder. */
  plugin?: boolean;
  sourceId?: string;
  onToggle?: () => void;
  onRemove: () => void;
}) {
  const { open, close, trigger, container } = usePluginMenu();
  const created = useCreatedPlugins();
  return (
    <div className="relative" {...container} onClick={(e) => e.stopPropagation()}>
      <button
        type="button"
        aria-label={sk("options", { name: label })}
        {...trigger}
        className="flex h-8 w-8 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)] aria-expanded:bg-[var(--card-bg)]"
      >
        <MoreIcon className="h-[18px] w-[18px] rotate-90" />
      </button>
      {open && (
        <div
          role="menu"
          className={`${menuClass} absolute right-0 top-full mt-1 min-w-36`}
        >
          {onToggle && <button
            type="button"
            role="menuitem"
            className={itemClass}
            onClick={() => {
              close();
              onToggle();
            }}
          >
            {enabled ? sk("disable") : sk("enable")}
          </button>}
          <button
            type="button"
            role="menuitem"
            className={itemClass}
            onClick={() => {
              close();
              exportSkill(identity ?? label, plugin, sourceId)
                .then(({ blob, name }) => saveBlob(blob, name))
                .catch((error: unknown) => console.error(sk("exportError"), error));
            }}
          >
            {sk("export")}
          </button>
          {creationKey && <button type="button" role="menuitem" className={itemClass}
            onClick={() => { close(); markCreated(creationKey, !created.has(creationKey)); }}>
            {sk(created.has(creationKey) ? "unmarkMine" : "markMine")}
          </button>}
          {removable && (
            <button
              type="button"
              role="menuitem"
              className={`${itemClass} text-[var(--danger)]`}
              onClick={() => {
                close();
                onRemove();
              }}
            >
              {sk("remove")}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
