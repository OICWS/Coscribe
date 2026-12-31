import { useClickOutside } from "../../lib/useClickOutside";
import { panelsCopy } from "../../lib/panelsCopy";
import { useEffect, useRef, useState, type ComponentType, type SVGProps } from "react";
import { createPortal } from "react-dom";
import { STAYS_IN_MAIN_WINDOW, type Direction, type Edge, type PanelId } from "../../lib/dockLayout";
import {
  CloseIcon,
  ExpandIcon,
  LayoutBottomIcon,
  LayoutColumnsIcon,
  LayoutFillIcon,
  LayoutLeftIcon,
  LayoutRightIcon,
  LayoutRowsIcon,
  LayoutTopIcon,
  ShrinkIcon,
} from "../icons";
import { NewWindowIcon } from "./windowIcons";

export interface DockActions {
  filled: PanelId | null;
  panelCount: number;
  edgeOf: (id: PanelId) => Edge | null;
  move: (id: PanelId, edge: Edge) => void;
  fill: (id: PanelId | null) => void;
  arrange: (dir: Direction) => void;
  close: (id: PanelId) => void;
  setMenuOpen: (id: PanelId, open: boolean) => void;
  /** Absent where a panel can't have a window of its own (a browser tab). */
  popOut?: (id: PanelId) => void;
}

const MOVES: { edge: Edge; icon: ComponentType<SVGProps<SVGSVGElement>> }[] = [
  { edge: "left", icon: LayoutLeftIcon },
  { edge: "right", icon: LayoutRightIcon },
  { edge: "top", icon: LayoutTopIcon },
  { edge: "bottom", icon: LayoutBottomIcon },
];

const headerButton =
  "flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]";
const menuButton =
  "flex h-8 w-10 items-center justify-center rounded-lg text-[var(--fg)] hover:bg-[var(--card-bg)] disabled:opacity-35 disabled:hover:bg-transparent";
const menuButtonOn = "flex h-8 w-10 items-center justify-center rounded-lg bg-[var(--accent-soft)] text-[var(--accent-ink)]";

// Long enough to cross the gap from the button into the menu.
const CLOSE_DELAY_MS = 220;

/** Expand (click: fill the window; hover: Move and Fill and arrange) and close. */
export function DockControls({ id, title, actions, tabbed = false }: { tabbed?: boolean; id: PanelId; title: string; actions: DockActions }) {
  const buttonRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const [anchor, setAnchor] = useState<DOMRect | null>(null);
  // After a click the pointer is still on the button; the menu waits until it leaves.
  const [quiet, setQuiet] = useState(false);
  const closeTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const filled = actions.filled === id;
  const { setMenuOpen } = actions;

  const open = () => {
    clearTimeout(closeTimer.current);
    if (quiet || !buttonRef.current) return;
    setAnchor(buttonRef.current.getBoundingClientRect());
  };
  const closeSoon = () => {
    clearTimeout(closeTimer.current);
    closeTimer.current = setTimeout(() => setAnchor(null), CLOSE_DELAY_MS);
  };
  const closeNow = () => {
    clearTimeout(closeTimer.current);
    setAnchor(null);
  };

  useClickOutside(menuRef, closeNow, tabbed && !!anchor);
  useEffect(() => {
    setMenuOpen(id, anchor !== null);
  }, [anchor, id, setMenuOpen]);
  useEffect(() => () => setMenuOpen(id, false), [id, setMenuOpen]);
  useEffect(() => () => clearTimeout(closeTimer.current), []);
  useEffect(() => {
    if (!anchor) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (menuRef.current?.contains(document.activeElement)) buttonRef.current?.focus();
        closeNow();
      }
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("resize", closeNow);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", closeNow);
    };
  }, [anchor]);

  const run = (action: () => void) => {
    closeNow();
    action();
  };

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        aria-label={filled ? panelsCopy("restorePanel", { title }) : panelsCopy("expandPanel", { title })}
        aria-haspopup="menu"
        aria-expanded={anchor !== null}
        className={headerButton}
        onPointerEnter={open}
        onPointerLeave={() => {
          setQuiet(false);
          closeSoon();
        }}
        onFocus={open}
        onKeyDown={(event) => {
          if (event.key !== "ArrowDown") return;
          event.preventDefault();
          setQuiet(false);
          setAnchor(event.currentTarget.getBoundingClientRect());
          requestAnimationFrame(() => menuRef.current?.querySelector<HTMLButtonElement>("button:not(:disabled)")?.focus());
        }}
        onClick={() => {
          closeNow();
          setQuiet(true);
          actions.fill(filled ? null : id);
        }}
      >
        {filled ? <ShrinkIcon className="h-4 w-4" /> : <ExpandIcon className="h-4 w-4" />}
      </button>
      {!tabbed && <button type="button" title={panelsCopy("close")} aria-label={panelsCopy("closePanel", { title })} className={headerButton} onClick={() => actions.close(id)}>
        <CloseIcon className="h-4 w-4" />
      </button>}
      {anchor &&
        createPortal(
          <div
            ref={menuRef}
            data-native-overlay=""
            role="menu"
            aria-label={panelsCopy("arrange", { title })}
            className={`fixed z-50 overflow-auto rounded-xl border border-[var(--border)] bg-[var(--panel-bg)] shadow-[0_8px_28px_rgba(0,0,0,0.12)] ${tabbed ? "w-52 p-1.5" : "w-[232px] p-2.5"}`}
            style={menuPosition(anchor, tabbed ? 208 : 232)}
            onPointerEnter={() => clearTimeout(closeTimer.current)}
            onPointerLeave={closeSoon}
          >
            <div className="px-1 pb-1.5 text-[13px] text-[var(--muted)]">{panelsCopy(tabbed ? "moveTo" : "move")}</div>
            <div className={tabbed ? "flex gap-1.5 px-1" : "mb-2.5 flex gap-1.5"}>
              {MOVES.map(({ edge, icon: Icon }) => (
                <button
                  key={edge}
                  type="button"
                  role="menuitem"
                  title={panelsCopy(edge)}
                  aria-label={panelsCopy(edge)}
                  aria-pressed={tabbed ? actions.edgeOf(id) === edge : undefined}
                  className={tabbed ? "flex size-8 items-center justify-center rounded-lg hover:bg-[var(--card-bg)] aria-pressed:bg-[var(--border)]" : actions.edgeOf(id) === edge ? menuButtonOn : menuButton}
                  disabled={!tabbed && actions.panelCount < 2}
                  onClick={() => run(() => actions.move(id, edge))}
                >
                  <Icon className="h-[18px] w-[18px]" />
                </button>
              ))}
            </div>
            {tabbed ? (
              <>
                <div className="mx-1 my-1 border-t border-[var(--border)]" />
                <button type="button" role="menuitem" className={actionRow} onClick={() => run(() => actions.fill(filled ? null : id))}>
                  {filled ? <ShrinkIcon className="size-4" /> : <ExpandIcon className="size-4" />}
                  {panelsCopy(filled ? "restore" : "expand")}
                </button>
              </>
            ) : (
              <FlexibleLayout id={id} actions={actions} run={run} />
            )}
            {actions.popOut && !STAYS_IN_MAIN_WINDOW.includes(id) && <OpenInNewWindow tabbed={tabbed} onClick={() => run(() => actions.popOut?.(id))} />}
          </div>,
          document.body,
        )}
    </>
  );
}

function FlexibleLayout({ id, actions, run }: { id: PanelId; actions: DockActions; run: (action: () => void) => void }) {
  const filled = actions.filled === id;
  return (
    <>
      <div className="px-1 pb-1.5 text-[13px] text-[var(--muted)]">{panelsCopy("layout")}</div>
      <div className="flex gap-1.5">
        <button
          type="button"
          role="menuitem"
          title={filled ? panelsCopy("restore") : panelsCopy("fill")}
          aria-label={filled ? panelsCopy("restore") : panelsCopy("fill")}
          className={filled ? menuButtonOn : menuButton}
          onClick={() => run(() => actions.fill(filled ? null : id))}
        >
          <LayoutFillIcon className="h-[18px] w-[18px]" />
        </button>
        <button
          type="button"
          role="menuitem"
          title={panelsCopy("beside")}
          aria-label={panelsCopy("beside")}
          className={menuButton}
          disabled={actions.panelCount < 2}
          onClick={() => run(() => actions.arrange("row"))}
        >
          <LayoutColumnsIcon className="h-[18px] w-[18px]" />
        </button>
        <button
          type="button"
          role="menuitem"
          title={panelsCopy("stacked")}
          aria-label={panelsCopy("stacked")}
          className={menuButton}
          disabled={actions.panelCount < 2}
          onClick={() => run(() => actions.arrange("col"))}
        >
          <LayoutRowsIcon className="h-[18px] w-[18px]" />
        </button>
      </div>
    </>
  );
}

function menuPosition(anchor: DOMRect, width: number) {
  const below = window.innerHeight - anchor.bottom - 14;
  const above = anchor.top - 14;
  return {
    left: Math.max(8, Math.min(window.innerWidth - width - 8, anchor.right - width)),
    maxWidth: "calc(100% - 16px)",
    ...(below < 180 && above > below
      ? { bottom: window.innerHeight - anchor.top + 6, maxHeight: above }
      : { top: anchor.bottom + 6, maxHeight: below }),
  };
}

const actionRow = "flex h-9 w-full items-center gap-2.5 rounded-lg px-2 text-left text-sm text-[var(--fg)] hover:bg-[var(--card-bg)]";

function OpenInNewWindow({ tabbed, onClick }: { tabbed: boolean; onClick: () => void }) {
  return (
    <>
      <div className={`mx-1 border-t border-[var(--border)] ${tabbed ? "my-1" : "my-2.5"}`} />
      <button
        type="button"
        role="menuitem"
        className={actionRow}
        onClick={onClick}
      >
        <NewWindowIcon className="h-[18px] w-[18px]" />
        {panelsCopy(tabbed ? "moveWindow" : "detach")}
      </button>
    </>
  );
}
