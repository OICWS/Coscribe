import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { PANEL_IDS, PANEL_TITLES, STAYS_IN_MAIN_WINDOW, type PanelId } from "../../lib/dockLayout";
import { useClickOutside } from "../../lib/useClickOutside";
import { showArtifacts } from "../../lib/nav";
import { ArtifactsIcon } from "../artifacts";
import { useTabContextMenu } from "../TabContextMenu";
import { ToolbarOptions } from "./ToolbarMenu";
import { BrowserIcon, CheckIcon, CloseIcon, ExpandIcon, FileTextIcon, FolderIcon, LayoutRightIcon, ListChecksIcon, MessagesIcon, PanelRightIcon, PlusIcon, ShrinkIcon, SubAgentsIcon } from "../icons";
import type { SidePanel } from "./conversationPanels";
import { activityLabel, TaskCount, UnreadDot } from "./PanelActivity";
import type { DockActions } from "./DockControls";
import { NewWindowIcon } from "./windowIcons";

const button = "flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]";

function ToolIcon({ id, tabs }: { id: PanelId; tabs: SidePanel }) {
  const Icon = { browser: BrowserIcon, task: PanelRightIcon, viewer: FileTextIcon, files: FolderIcon, side: MessagesIcon, plan: ListChecksIcon, background: SubAgentsIcon }[id];
  return (
    <span className="relative shrink-0">
      <Icon className="h-4 w-4" />
      {id === "side" && tabs.sideUnread && <UnreadDot />}
    </span>
  );
}

function Tools({ tabs, dismiss }: { tabs: SidePanel; dismiss: () => void }) {
  return (
    <div role="menu" aria-label="Panels" className="flex flex-col gap-0.5">
      {PANEL_IDS.filter((id) => id !== "viewer" || tabs.ids.includes(id)).map((id) => (
        <button key={id} type="button" role="menuitem" aria-description={activityLabel(id, tabs)} onClick={() => { dismiss(); tabs.select(id); }}
          className="flex items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm hover:bg-[var(--card-bg)]">
          <ToolIcon id={id} tabs={tabs} />
          <span className="flex-1">{PANEL_TITLES[id]}</span>
          {id === "background" && <TaskCount waiting={tabs.waiting} running={tabs.running} />}
          {tabs.ids.includes(id) && <CheckIcon className="h-4 w-4 text-[var(--accent-ink)]" />}
        </button>
      ))}
      <div role="separator" className="my-1 border-t border-[var(--border)]" />
      <button type="button" role="menuitem" onClick={() => { dismiss(); showArtifacts(); }}
        className="flex items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm hover:bg-[var(--card-bg)]">
        <ArtifactsIcon className="h-4 w-4 shrink-0" />
        Artifacts
      </button>
      <ToolbarOptions toolbar={tabs.toolbar} dismiss={dismiss} />
    </div>
  );
}

function AddPanel({ tabs }: { tabs: SidePanel }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useClickOutside(root, () => setOpen(false), open);
  useEffect(() => {
    if (!open) return;
    const escape = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      setOpen(false);
      trigger.current?.focus();
    };
    window.addEventListener("keydown", escape, true);
    return () => window.removeEventListener("keydown", escape, true);
  }, [open]);
  return (
    <div ref={root} className="shrink-0">
      <button ref={trigger} type="button" className={button} aria-label="Open panel" title="Open panel"
        aria-expanded={open} aria-haspopup="menu" onClick={() => setOpen(!open)}>
        <PlusIcon className="h-4 w-4" />
      </button>
      {open && (
        <div data-native-overlay="" className="absolute right-2 top-full z-10 max-h-[calc(100dvh-8rem)] w-60 max-w-[calc(100%-1rem)] overflow-auto rounded-xl border border-[var(--border)] bg-[var(--panel-bg)] p-1 shadow-[var(--shadow)]">
          <Tools tabs={tabs} dismiss={() => setOpen(false)} />
        </div>
      )}
    </div>
  );
}

function TabList({ tabs, close }: { tabs: SidePanel; close: DockActions["close"] }) {
  const list = useRef<HTMLDivElement>(null);
  const { active, ids } = tabs;
  const menu = useTabContextMenu({ ids, onClose: (closing) => closing.forEach(close), onMove: tabs.move });
  const activeIndex = active ? ids.indexOf(active) : -1;
  const names = ids.length <= 2 ? "@[25rem]:inline" : ids.length === 3 ? "@[30rem]:inline" : "@[40rem]:inline";
  useLayoutEffect(() => {
    const row = list.current;
    if (!row) return;
    const reveal = () => row.querySelector('[aria-selected="true"]')?.parentElement?.scrollIntoView({ block: "nearest", inline: "nearest" });
    const observer = new ResizeObserver(reveal);
    observer.observe(row);
    reveal();
    return () => observer.disconnect();
  }, [active, activeIndex, ids.length]);
  const navigate = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const next = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: ids.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    const target = (next + ids.length) % ids.length;
    tabs.select(ids[target]);
    list.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[target]?.focus();
  };
  return (
    <div ref={list} role="tablist" aria-label="Side panel" className="flex min-w-0 gap-1 overflow-x-auto [scrollbar-width:none]">
      {menu.popup}
      {ids.map((id, i) => {
        const current = active === id;
        const title = PANEL_TITLES[id];
        const activity = activityLabel(id, tabs);
        return (
          <div key={id} {...menu.trigger(id)} className={`flex min-w-fit items-center rounded-lg border ${current ? "border-[var(--border)] bg-[var(--field-bg)] text-[var(--fg)] shadow-sm" : "border-transparent text-[var(--muted)] hover:bg-[var(--card-bg)] data-[menu-open]:bg-[var(--card-bg)]"}`}>
            <button type="button" role="tab" aria-label={title} aria-description={activity} title={activity ? `${title} · ${activity}` : `Switch to ${title}`} aria-selected={current} tabIndex={current ? 0 : -1}
              onClick={() => tabs.select(id)} onKeyDown={(event) => navigate(event, i)}
              className="flex h-7 items-center gap-1.5 whitespace-nowrap rounded-md px-1.5 text-[13px] focus-visible:-outline-offset-2">
              <ToolIcon id={id} tabs={tabs} />
              <span className={current ? "max-w-[20cqw] truncate font-medium @[24rem]:max-w-none" : `hidden ${names}`}>{title}</span>
              {id === "background" && !tabs.waiting && <TaskCount waiting={0} running={tabs.running} />}
            </button>
            {id === "background" && tabs.waiting > 0 && (
              <button type="button" aria-label="Review oldest request" title="Review oldest request"
                onClick={() => tabs.select(id, "review")}
                className="-ml-1 flex h-7 min-w-6 items-center justify-center rounded-md hover:bg-[var(--warning)]/10">
                <TaskCount waiting={tabs.waiting} running={tabs.running} />
              </button>
            )}
            {current && (
              <button type="button" aria-label={`Close ${title}`} onClick={() => close(id)}
                className="mr-1 rounded p-1 text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]">
                <CloseIcon className="h-3 w-3" />
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function SidePanelTabs({ tabs, actions }: { tabs: SidePanel; actions: DockActions }) {
  const id = tabs.active;
  const Expand = actions.filled ? ShrinkIcon : ExpandIcon;
  return (
    <>
      <div className="@container relative flex h-11 shrink-0 items-center gap-1 px-1.5">
        <TabList tabs={tabs} close={actions.close} />
        {id && <AddPanel tabs={tabs} />}
        <div className="flex-1" />
        {id && actions.popOut && !STAYS_IN_MAIN_WINDOW.includes(id) && (
          <button type="button" title="Open in new window" className={button} onClick={() => actions.popOut?.(id)}>
            <NewWindowIcon className="h-4 w-4" />
          </button>
        )}
        {id && (
          <button type="button" title={`${actions.filled ? "Restore" : "Expand"} ${PANEL_TITLES[id]}`}
            className={button} onClick={() => actions.fill(actions.filled ? null : id)}>
            <Expand className="h-4 w-4" />
          </button>
        )}
        <button type="button" title="Collapse side panel" className={button} onClick={tabs.toggle}>
          <LayoutRightIcon className="h-4 w-4" />
        </button>
      </div>
      {!id && <div className="m-auto w-60 max-w-full overflow-auto"><Tools tabs={tabs} dismiss={() => {}} /></div>}
    </>
  );
}
