import { itemClass, menuClass } from "../../menuStyle";
import { sk } from "../../../lib/skillsCopy";
import { cx } from "../../../lib/connectionsCopy";
import { MoreIcon } from "../../icons";
import { usePluginMenu } from "../usePluginMenu";

export function ConnectorMenu({
  pinned, label, connected, onDisconnect,
  onReconnect,
  onCheckUpdate,
}: {
  pinned?: boolean;
  label?: string;
  connected?: boolean;
  onDisconnect?: () => void;
  onReconnect: () => void;
  onCheckUpdate?: () => void;
}) {
  const { open, close, trigger, container } = usePluginMenu();
  return (
    <div className="relative" {...container}>
      <button
        type="button"
        aria-label={label ? sk("options", { name: label }) : cx("more")}
        {...trigger}
        className="flex h-9 w-9 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
      >
        <MoreIcon className="h-4 w-4" />
      </button>
      {open && (
        <div
          role="menu"
          className={`${menuClass} absolute right-0 top-full mt-1 min-w-44`}
        >
          <button
            type="button"
            role="menuitem"
            className={itemClass}
            onClick={() => {
              close();
              onReconnect();
            }}
          >
            {connected ? sk("refreshTools") : cx("reconnect")}
          </button>
          {onDisconnect && (
            <button type="button" role="menuitem" className={itemClass} onClick={() => { close(); onDisconnect(); }}>
              {cx("disconnect")}
            </button>
          )}
          {pinned && onCheckUpdate && (
            <button
              type="button"
              role="menuitem"
              className={itemClass}
              onClick={() => {
                close();
                onCheckUpdate();
              }}
            >
              {cx("check")}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
