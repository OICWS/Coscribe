import { sk } from "../../../lib/skillsCopy";
import { useRef, useState } from "react";
import { useClickOutside } from "../../../lib/useClickOutside";
import { cx } from "../../../lib/connectionsCopy";
import { primaryButtonClass } from "../SettingRow";
import { menuClass, itemClass } from "../../menuStyle";
import { ChevronDownIcon, LinkIcon, SearchIcon, PencilIcon, PlusIcon, UploadIcon } from "../../icons";

/** Settings > Plugins' Add: upload a plugin or a skill, or write a skill with coscribe. */
export function AddMenu({ onUpload, onCreate, onBrowse, onCustom }: {
  onUpload: () => void;
  onCreate: () => void;
  onBrowse: () => void;
  onCustom: () => void;
}) {
  const [addMenuOpen, setAddMenuOpen] = useState(false);
  const addMenuRef = useRef<HTMLDivElement>(null);
  useClickOutside(addMenuRef, () => setAddMenuOpen(false), addMenuOpen);
  return (
    <div className="relative" ref={addMenuRef}>
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={addMenuOpen}
        className={`${primaryButtonClass} flex items-center gap-1.5`}
        onClick={() => setAddMenuOpen((v) => !v)}
      >
        <PlusIcon className="h-4 w-4" /> {sk("add")} <ChevronDownIcon className="h-3.5 w-3.5" />
      </button>
      {addMenuOpen && (
        <div role="menu" className={`${menuClass} absolute right-0 top-full mt-1 w-max min-w-48 whitespace-nowrap`}>
          {[
            { label: cx("browse"), icon: SearchIcon, select: onBrowse },
            { label: cx("customAdd"), icon: LinkIcon, select: onCustom },
            { label: sk("upload"), icon: UploadIcon, select: onUpload },
            { label: sk("create"), icon: PencilIcon, select: onCreate },
          ].map(({ label, icon: Icon, select }) => (
            <button key={label} type="button" role="menuitem" className={itemClass} onClick={() => { setAddMenuOpen(false); select(); }}>
              <Icon className="h-3.5 w-3.5" /> {label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
