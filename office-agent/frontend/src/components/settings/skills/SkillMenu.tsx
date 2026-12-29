import { itemClass, menuClass } from "../../menuStyle";
import { sk } from "../../../lib/skillsCopy";
import { exportSkill } from "../../../lib/pluginRest";
import { saveBlob } from "../../../lib/slides";
import { usePluginMenu } from "../usePluginMenu";
import { MoreIcon } from "../../icons";

/** "Off"/"On" for a skill or a plugin, Export as a .zip and, unless it ships with coscribe, Remove. */
export function SkillMenu({
  label,
  identity,
  enabled,
  removable,
  plugin = false,
  sourceId,
  onToggle,
  onRemove,
}: {
  label: string;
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
  return (
    <div className="relative" {...container} onClick={(e) => e.stopPropagation()}>
      <button
        type="button"
        aria-label={sk("options", { name: label })}
        {...trigger}
        className="flex h-8 w-8 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
      >
        <MoreIcon className="h-4 w-4" />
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
