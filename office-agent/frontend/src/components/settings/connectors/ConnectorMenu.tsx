import { itemClass, menuClass } from "../../menuStyle";
import { sk } from "../../../lib/skillsCopy";
import { cx } from "../../../lib/connectionsCopy";
import { MoreIcon } from "../../icons";
import { usePluginMenu } from "../usePluginMenu";

export function ConnectorMenu({
  pinned, label, connected, onRemove,
  onReconnect,
  onCheckUpdate,
}: {
  pinned?: boolean;
  label?: string;
  connected?: boolean;
  onRemove?: () => void;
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
        className="flex h-9 w-9 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)] aria-expanded:bg-[var(--card-bg)]"
      >
        <MoreIcon className="h-[18px] w-[18px] rotate-90" />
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
          {onRemove && (
            <>
              <div role="separator" className="mx-3 my-1 border-t border-[var(--border)]" />
              <button
                type="button"
                role="menuitem"
                className={`${itemClass} text-[var(--danger)]`}
                onClick={() => {
                  // The menu item unmounts. Give the dialog a stable focus target for Cancel.
                  trigger.ref.current?.focus();
                  close();
                  onRemove();
                }}
              >
                {cx("removeConnector")}
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
