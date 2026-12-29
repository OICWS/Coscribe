import { sk } from "../../../lib/skillsCopy";
import { usePluginMenu } from "../usePluginMenu";
import { cx } from "../../../lib/connectionsCopy";
import { primaryButtonClass } from "../SettingRow";
import { menuClass, itemClass } from "../../menuStyle";
import { ChevronDownIcon, LinkIcon, SearchIcon, PencilIcon, UploadIcon } from "../../icons";

/** Settings > Plugins' Add: upload a plugin or a skill, or write a skill with coscribe. */
export function AddMenu({ onUpload, onCreate, onSource, onCustom }: {
  onUpload: () => void;
  onCreate: () => void;
  onSource: () => void;
  onCustom: () => void;
}) {
  const { open, close, trigger, container } = usePluginMenu();
  return (
    <div className="relative" {...container}>
      <button
        type="button"
        {...trigger}
        className={`${primaryButtonClass} flex items-center gap-1.5`}
      >
        {sk("add")} <ChevronDownIcon className="h-3.5 w-3.5" />
      </button>
      {open && (
        <div role="menu" className={`${menuClass} absolute right-0 top-full mt-1 w-max min-w-48 whitespace-nowrap`}>
          {[
            { label: sk("addSource"), icon: SearchIcon, select: onSource },
            { label: cx("customAdd"), icon: LinkIcon, select: onCustom },
            { label: sk("upload"), icon: UploadIcon, select: onUpload },
            { label: sk("create"), icon: PencilIcon, select: onCreate },
          ].map(({ label, icon: Icon, select }) => (
            <button key={label} type="button" role="menuitem" className={itemClass} onClick={() => { close(); select(); }}>
              <Icon className="h-3.5 w-3.5" /> {label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
