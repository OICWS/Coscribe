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
export function DockControls({ id, title, actions }: { id: PanelId; title: string; actions: DockActions }) {
  const buttonRef = useRef<HTMLButtonElement>(null);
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

  useEffect(() => {
    setMenuOpen(id, anchor !== null);
  }, [anchor, id, setMenuOpen]);
  useEffect(() => () => setMenuOpen(id, false), [id, setMenuOpen]);
  useEffect(() => () => clearTimeout(closeTimer.current), []);
  useEffect(() => {
    if (!anchor) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeNow();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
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
        onClick={() => {
          closeNow();
          setQuiet(true);
          actions.fill(filled ? null : id);
        }}
      >
        {filled ? <ShrinkIcon className="h-4 w-4" /> : <ExpandIcon className="h-4 w-4" />}
      </button>
      <button type="button" title={panelsCopy("close")} aria-label={panelsCopy("closePanel", { title })} className={headerButton} onClick={() => actions.close(id)}>
        <CloseIcon className="h-4 w-4" />
      </button>
      {anchor &&
        createPortal(
          <div
            role="menu"
            aria-label={panelsCopy("arrange", { title })}
            className="fixed z-50 w-[232px] rounded-xl border border-[var(--border)] bg-[var(--bg)] p-2.5 shadow-[0_8px_28px_rgba(0,0,0,0.12)]"
            style={{
              top: anchor.bottom + 6,
              left: Math.max(8, Math.min(window.innerWidth - 240, anchor.right - 232)),
            }}
            onPointerEnter={() => clearTimeout(closeTimer.current)}
            onPointerLeave={closeSoon}
          >
            <div className="px-1 pb-1.5 text-[13px] text-[var(--muted)]">{panelsCopy("move")}</div>
            <div className="mb-2.5 flex gap-1.5">
              {MOVES.map(({ edge, icon: Icon }) => (
                <button
                  key={edge}
                  type="button"
                  role="menuitem"
                  title={panelsCopy(edge)}
                  aria-label={panelsCopy(edge)}
                  className={actions.edgeOf(id) === edge ? menuButtonOn : menuButton}
                  disabled={actions.panelCount < 2}
                  onClick={() => run(() => actions.move(id, edge))}
                >
                  <Icon className="h-[18px] w-[18px]" />
                </button>
              ))}
            </div>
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
            {actions.popOut && !STAYS_IN_MAIN_WINDOW.includes(id) && <OpenInNewWindow onClick={() => run(() => actions.popOut?.(id))} />}
          </div>,
          document.body,
        )}
    </>
  );
}

function OpenInNewWindow({ onClick }: { onClick: () => void }) {
  return (
    <>
      <div className="mx-1 my-2.5 border-t border-[var(--border)]" />
      <button
        type="button"
        role="menuitem"
        className="flex h-9 w-full items-center gap-2.5 rounded-lg px-2 text-left text-sm text-[var(--fg)] hover:bg-[var(--card-bg)]"
        onClick={onClick}
      >
        <NewWindowIcon className="h-[18px] w-[18px]" />
        {panelsCopy("detach")}
      </button>
    </>
  );
}
