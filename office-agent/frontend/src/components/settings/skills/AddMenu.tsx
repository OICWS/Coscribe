import { sk } from "../../../lib/skillsCopy";
import { usePluginMenu } from "../usePluginMenu";
import { cx } from "../../../lib/connectionsCopy";
import { primaryButtonClass } from "../SettingRow";
import { menuClass, itemClass } from "../../menuStyle";
import { ChevronDownIcon, GlobeIcon, LinkIcon, MessageCircleIcon, SettingsIcon, UploadIcon } from "../../icons";

/** Settings > Plugins' Add: upload a plugin or a skill, or write a skill with coscribe. */
export function AddMenu({ onUpload, onCreate, onSource, onManage, onCustom }: {
  onUpload: () => void;
  onCreate: () => void;
  onSource: () => void;
  onManage: () => void;
  onCustom: () => void;
}) {
  const { open, close, trigger, container } = usePluginMenu();
  return (
    <div className="relative" {...container}>
      <button
        type="button"
        {...trigger}
        className={`${primaryButtonClass} flex items-center gap-1.5 @max-sm:px-2.5 @min-2xl:text-base`}
      >
        {sk("add")} <ChevronDownIcon className="h-3.5 w-3.5" />
      </button>
      {open && (
        <div role="menu" className={`${menuClass} absolute right-0 top-full mt-1 w-max max-w-[min(16rem,94cqw)] p-1.5`}>
          {[
            { label: sk("upload"), icon: UploadIcon, select: onUpload },
            { label: cx("customAdd"), icon: LinkIcon, select: onCustom },
            { label: sk("create"), icon: MessageCircleIcon, select: onCreate, divider: true },
            { label: sk("addSource"), icon: GlobeIcon, select: onSource, divider: true },
            { label: sk("manageSources"), icon: SettingsIcon, select: onManage },
          ].map(({ label, icon: Icon, select, divider }) => (
            <div key={label} className={divider ? "mt-1 border-t border-[var(--border)] pt-1" : ""}>
              <button type="button" role="menuitem" className={`${itemClass} rounded-md`} onClick={() => { close(); select(); }}>
                <Icon className="h-4 w-4 shrink-0" /> {label}
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
