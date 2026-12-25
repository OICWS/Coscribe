import { greet, type GreetingKey } from "../lib/greetings";
import type { useCommandMenu } from "../lib/useCommandMenu";
import type { CommandInfo } from "../types/session";

type Menu = ReturnType<typeof useCommandMenu>;

const OWN: Record<string, GreetingKey> = {
  compact: "commandCompact",
  clear: "commandClear",
  doctor: "commandDoctor",
  fork: "commandFork",
  init: "commandInit",
  "create-skill": "commandCreateSkill",
};

const describe = (command: CommandInfo) => {
  const key = command.source === "app" ? OWN[command.name] : undefined;
  return key ? greet(key) : command.description;
};

/** The "/" menu: names only, so a long description cannot widen the list or wrap a row; the
 * highlighted command's description shows beside it, whole. */
export function CommandMenu({ menu, onPick }: { menu: Menu; onPick: (index: number) => void }) {
  const current = menu.matches[menu.index];
  return (
    <div className="absolute bottom-full left-0 z-20 mb-1 flex items-start">
      <div
        ref={menu.listRef}
        role="listbox"
        onScroll={menu.placeTip}
        className="max-h-72 w-56 overflow-y-auto rounded-[14px] border border-[var(--border)] bg-[var(--bg)] p-1 shadow-[var(--shadow)]"
      >
        {menu.matches.map((cmd, i) => (
          <div
            key={cmd.name}
            ref={menu.itemRef(i)}
            role="option"
            aria-selected={i === menu.index}
            className={`truncate rounded-lg px-2.5 py-1.5 text-sm ${i === menu.index ? "bg-[var(--card-bg)]" : ""}`}
            onMouseEnter={() => menu.setIndex(i)}
            onMouseDown={(e) => {
              e.preventDefault();
              onPick(i);
            }}
          >
            {cmd.name}
          </div>
        ))}
      </div>
      {current?.description && (
        <div
          ref={menu.tipRef}
          role="tooltip"
          style={{ top: menu.tipTop }}
          className="absolute left-[calc(14rem+0.5rem)] w-max max-w-sm rounded-md bg-[var(--fg)] px-2 py-1 text-xs leading-snug text-[var(--bg)]"
        >
          {describe(current)}
        </div>
      )}
    </div>
  );
}

/** What a "/" typed during a reply gets instead of the menu: commands wait for the reply. */
export function CommandsAfterReply() {
  return (
    <div role="status" className="absolute bottom-full left-0 z-20 mb-1 rounded-[10px] border border-[var(--border)] bg-[var(--bg)] px-3 py-2 text-xs text-[var(--muted)] shadow-[var(--shadow)]">
      {greet("wait")}
    </div>
  );
}
