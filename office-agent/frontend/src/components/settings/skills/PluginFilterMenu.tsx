import { useLayoutEffect, useRef, type KeyboardEvent } from "react";
import { sk } from "../../../lib/skillsCopy";
import { CheckIcon, CloseIcon } from "../../icons";
import { menuClass, itemClass } from "../../menuStyle";
import { usePluginMenu } from "../usePluginMenu";

export type PluginScope = "custom" | "verified" | "community";

export function PluginFilterMenu({ market, value, onChange }: {
  market: boolean;
  value: PluginScope | null;
  onChange: (scope: PluginScope | null) => void;
}) {
  const { trigger, container, open, close } = usePluginMenu();
  const menu = useRef<HTMLDivElement>(null);
  const choices: PluginScope[] = market ? ["verified", "community"] : ["custom"];
  useLayoutEffect(() => {
    const items = menu.current?.querySelectorAll("button");
    if (items) (menu.current?.querySelector<HTMLButtonElement>("[aria-checked=true]") ?? items[0])?.focus();
  }, [open]);

  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const items = [...event.currentTarget.querySelectorAll("button")];
    const at = items.findIndex((item) => item === event.target);
    const next = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: items.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    event.stopPropagation();
    items[(next + items.length) % items.length].focus();
  };

  return (
    <div {...container} className="relative">
      <button type="button" {...trigger} aria-label={sk("filter")} title={sk("filter")}
        className={`flex h-8 w-8 items-center justify-center rounded-lg hover:bg-[var(--card-bg)] aria-expanded:bg-[var(--card-bg)] ${value ? "text-[var(--accent)]" : "text-[var(--muted)]"}`}>
        <svg aria-hidden="true" width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeLinecap="round" strokeWidth="1.5">
          <path d="M2 4h16M5 10h10M8 16h4" />
        </svg>
      </button>
      {open && <div ref={menu} role="menu" aria-label={sk("filter")} onKeyDown={move}
        className={`${menuClass} absolute right-0 top-full mt-1 min-w-40 whitespace-nowrap @max-[13rem]:min-w-36`}>
        {choices.map((choice) => <button key={choice} type="button" role="menuitemcheckbox" tabIndex={-1}
          aria-checked={value === choice} className={`${itemClass} justify-between`}
          onClick={() => { close(); onChange(value === choice ? null : choice); trigger.ref.current?.focus(); }}>
          {sk(choice)}
          {choice === value && <CheckIcon className="h-4 w-4 text-[var(--accent)]" />}
        </button>)}
      </div>}
    </div>
  );
}

export function ActiveFilter({ value, onClear }: { value: PluginScope; onClear: () => void }) {
  return (
    <div className="-mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
      <button type="button" onClick={onClear} aria-label={sk("clearFilter", { name: sk(value) })}
        className="flex items-center gap-1 rounded-full bg-[var(--card-bg)] px-2.5 py-1 text-sm hover:text-[var(--accent)]">
        {sk(value)} <CloseIcon className="h-3.5 w-3.5" />
      </button>
      <span className="min-w-0 flex-1 basis-56 text-xs text-[var(--muted)]">{sk(`${value}Hint`)}</span>
    </div>
  );
}
