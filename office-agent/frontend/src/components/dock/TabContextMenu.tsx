import { panelsCopy } from "../../lib/panelsCopy";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent } from "react";
import { createPortal } from "react-dom";
import type { BrowserTabAction } from "../../lib/electron";
import { ChevronRightIcon } from "../icons";

type TabId = string | number;
type Target<T> = { id: T; node: HTMLElement; keyboard: boolean };
type Options<T> = { ids: readonly T[]; disabled?: boolean } & (
  | { onClose: (ids: T[]) => void; onMove: (id: T, direction: -1 | 1) => void }
  | { onAction: (id: T, action: BrowserTabAction) => void; canOpenExternally: (id: T) => boolean; browserName: (id: T) => Promise<string> }
);

/** Resolve the target by identity. Opening a menu never selects a tab, and
 * live additions or removals must not retarget an already open menu. */
export function useTabContextMenu<T extends TabId>(options: Options<T>) {
  const [target, setTarget] = useState<Target<T> | null>(null);
  const close = useCallback(() => setTarget(null), []);
  const { ids, disabled } = options;
  const index = target ? ids.indexOf(target.id) : -1;
  if (target && (disabled || index < 0)) setTarget(null);
  const trigger = (id: T) => ({
    "data-menu-open": target?.id === id ? "true" : undefined,
    onContextMenu: (event: MouseEvent<HTMLElement>) => {
      if (disabled) return;
      event.preventDefault();
      event.stopPropagation();
      setTarget({ id, node: event.currentTarget, keyboard: false });
    },
    onKeyDownCapture: (event: KeyboardEvent<HTMLElement>) => {
      if (disabled || !(event.key === "ContextMenu" || (event.shiftKey && event.key === "F10"))) return;
      event.preventDefault();
      event.stopPropagation();
      setTarget({ id, node: event.currentTarget, keyboard: true });
    },
  });
  const act = (action: BrowserTabAction) => {
    if (!target || index < 0) return;
    if ("onAction" in options) return options.onAction(target.id, action);
    if (action === "moveLeft" || action === "moveRight") return options.onMove(target.id, action === "moveLeft" ? -1 : 1);
    if (action === "close") options.onClose([target.id]);
    if (action === "closeOthers") options.onClose(ids.filter((id) => id !== target.id));
    if (action === "closeRight") options.onClose(ids.slice(index + 1));
    if (action === "closeAll") options.onClose([...ids]);
  };
  const browserName = target && "browserName" in options && options.canOpenExternally(target.id) ? options.browserName : undefined;
  const popup = target && !disabled && index >= 0 && (
    <TabMenu key={target.id} target={target} index={index} count={ids.length} act={act}
      browserName={browserName} close={close} />
  );
  return { trigger, popup };
}

const box = "max-h-[calc(100dvh-1rem)] max-w-[calc(100vw-1rem)] overflow-y-auto rounded-[14px] border border-[var(--border)] bg-[var(--panel-bg)] p-1.5 text-[14px] text-[var(--fg)] shadow-[var(--shadow)]";
const item = "flex min-h-[35px] w-full cursor-default items-center justify-between gap-2 rounded-lg px-[11px] py-1.5 text-left leading-5 outline-none enabled:hover:bg-[var(--card-bg)] focus-visible:bg-[var(--card-bg)] disabled:text-[var(--muted)] disabled:opacity-60";
const divider = <div role="separator" className="mx-2 my-1 border-t border-[var(--border)]" />;

function position(menu: HTMLElement, x: number, y: number, parent?: DOMRect) {
  const right = window.innerWidth - menu.offsetWidth - 8;
  const bottom = window.innerHeight - menu.offsetHeight - 8;
  const left = parent && x > right ? parent.left - menu.offsetWidth : x;
  menu.style.left = Math.max(8, Math.min(left, right)) + "px";
  menu.style.top = Math.max(8, Math.min(y, bottom)) + "px";
}

function step(event: KeyboardEvent, menu: HTMLElement) {
  const buttons = [...menu.querySelectorAll<HTMLButtonElement>("button:enabled")];
  const i = buttons.indexOf(document.activeElement as HTMLButtonElement);
  const next = { ArrowDown: i + 1, ArrowUp: i <= 0 ? -1 : i - 1, Home: 0, End: -1 }[event.key];
  if (next === undefined) return;
  event.preventDefault();
  buttons.at(next % buttons.length)?.focus();
}

function useDismiss(close: () => void, root: React.RefObject<HTMLDivElement | null>, anchor: HTMLElement) {
  useEffect(() => {
    const outside = (event: Event) => {
      if (!root.current?.contains(event.target as Node)) close();
    };
    // Revealing a clipped tab can queue a scroll event that arrives after
    // contextmenu. Dismiss only when the tab has actually moved since opening.
    const initial = anchor.getBoundingClientRect();
    const onScroll = (event: Event) => {
      if (!(event.target instanceof Node) || !event.target.contains(anchor)) return;
      const rect = anchor.getBoundingClientRect();
      if (rect.left !== initial.left || rect.bottom !== initial.bottom) close();
    };
    document.addEventListener("pointerdown", outside, true);
    document.addEventListener("focusin", outside, true);
    document.addEventListener("scroll", onScroll, true);
    window.addEventListener("blur", close);
    window.addEventListener("resize", close);
    return () => {
      document.removeEventListener("pointerdown", outside, true);
      document.removeEventListener("focusin", outside, true);
      document.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("blur", close);
      window.removeEventListener("resize", close);
    };
  }, [close, root, anchor]);
}

function TabMenu<T extends TabId>({ target, count, index, browserName, act, close }: {
  target: Target<T>;
  count: number;
  index: number;
  browserName?: (id: T) => Promise<string>;
  act: (action: BrowserTabAction) => void;
  close: () => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const main = useRef<HTMLDivElement>(null);
  const reorder = useRef<HTMLButtonElement>(null);
  const sub = useRef<HTMLDivElement>(null);
  const [flyout, setFlyout] = useState<"pointer" | "keyboard" | null>(null);
  const [name, setName] = useState("");
  const others = count > 1;
  const right = index < count - 1;
  useDismiss(close, root, target.node);
  useEffect(() => {
    if (browserName) void browserName(target.id).then(setName).catch(() => setName(""));
  }, [browserName, target.id]);
  useLayoutEffect(() => {
    const menu = main.current!;
    if (target.keyboard) menu.querySelector("button")?.focus();
    else menu.focus({ preventScroll: true });
  }, [target]);
  useLayoutEffect(() => {
    const tab = target.node.getBoundingClientRect();
    position(main.current!, tab.left, tab.bottom);
    if (!sub.current) return;
    const menu = main.current!.getBoundingClientRect();
    position(sub.current, menu.right, reorder.current!.getBoundingClientRect().top - 6, menu);
    if (flyout === "keyboard") sub.current.querySelector<HTMLButtonElement>("button:enabled")?.focus();
  }, [target, flyout, right, others, name, index]);
  const dismiss = () => {
    close();
    const node = target.node;
    const tab = node.matches('[role="tab"]') ? node : node.querySelector<HTMLElement>('[role="tab"]');
    tab?.focus({ preventScroll: true });
  };
  const choose = (action: BrowserTabAction) => {
    const strip = target.node.closest('[role="tablist"]');
    dismiss();
    act(action);
    if (target.keyboard && action === "close") requestAnimationFrame(() => {
      if (document.activeElement === document.body) strip?.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]')?.focus();
    });
  };
  const key = (e: KeyboardEvent<HTMLDivElement>) => {
    e.stopPropagation();
    const nested = sub.current?.contains(e.target as Node);
    if (e.key === "Tab") return dismiss();
    if (e.key === "Escape" || e.key === "ArrowLeft") {
      e.preventDefault();
      if (!flyout) return dismiss();
      setFlyout(null);
      reorder.current?.focus();
    } else if (e.key === "ArrowRight" && e.target === reorder.current) {
      e.preventDefault();
      setFlyout("keyboard");
    } else {
      if (!nested && e.key.startsWith("Arrow")) setFlyout(null);
      step(e, nested ? sub.current! : main.current!);
    }
  };
  const row = (title: string, action: BrowserTabAction, disabled = false) => (
    <button role="menuitem" type="button" tabIndex={-1} className={item} disabled={disabled}
      onPointerEnter={() => { if (!action.startsWith("move")) setFlyout(null); }}
      onClick={() => choose(action)}>{title}</button>
  );
  return createPortal(
    <div ref={root} onKeyDown={key} onContextMenu={(event) => event.preventDefault()}>
      <div ref={main} role="menu" tabIndex={-1} aria-label={panelsCopy("tabTabActions")} data-native-overlay=""
        className={`${box} fixed z-[70] w-56 outline-none`} onScroll={() => setFlyout(null)}>
        {browserName && <>{row(name ? panelsCopy("tabOpenInName", { name }) : panelsCopy("tabOpenInDefaultBrowser"), "openExternal")}{divider}</>}
        {row(panelsCopy("closeTab"), "close")}
        {others && row(panelsCopy("tabCloseOtherTabs"), "closeOthers")}
        {right && row(panelsCopy("tabCloseTabsToTheRight"), "closeRight")}
        {others && row(panelsCopy("tabCloseAllTabs"), "closeAll")}
        {divider}
        <button ref={reorder} type="button" tabIndex={-1} role="menuitem" aria-haspopup="menu" aria-expanded={!!flyout}
          disabled={!others} onPointerEnter={() => { if (others) setFlyout("pointer"); }}
          onClick={() => setFlyout("keyboard")} className={`${item} aria-expanded:bg-[color-mix(in_srgb,var(--fg)_2.5%,var(--card-bg))]`}>
          {panelsCopy("tabReorder")} <ChevronRightIcon className={`size-4 ${flyout ? "text-[color-mix(in_srgb,var(--fg)_40%,var(--muted))]" : "text-[var(--muted)]"}`} />
        </button>
      </div>
      {flyout && others && (
        // Keep the visible gap inside the pointer target on either side of the menu.
        <div ref={sub} className="fixed z-[70] w-max px-0.5">
          <div role="menu" aria-label={panelsCopy("tabReorder")} data-native-overlay="" className={`${box} w-40`}>
            {row(panelsCopy("tabMoveLeft"), "moveLeft", index === 0)}
            {row(panelsCopy("tabMoveRight"), "moveRight", !right)}
          </div>
        </div>
      )}
    </div>, document.body,
  );
}
