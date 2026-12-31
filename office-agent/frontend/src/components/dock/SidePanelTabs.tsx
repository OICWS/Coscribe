import { panelsCopy } from "../../lib/panelsCopy";
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { PANEL_IDS, PANEL_TITLES, type PanelId } from "../../lib/dockLayout";
import { useAppearance } from "../../lib/appearance";
import { useClickOutside } from "../../lib/useClickOutside";
import { DRAWS_TITLE_BAR } from "../../lib/titleBar";
import { useTabContextMenu } from "./TabContextMenu";
import { ShortcutsItem } from "./ToolbarMenu";
import { itemClass, menuClass } from "../menuStyle";
import { BookOpenIcon, BrowserIcon, CheckIcon, CloseIcon, FileTextIcon, FolderIcon, ListChecksIcon, MessagesIcon, PanelRightIcon, PlusIcon, SubAgentsIcon } from "../icons";
import type { SidePanel } from "./conversationPanels";
import { activityLabel, TaskCount, UnreadDot } from "./PanelActivity";
import { DockControls, type DockActions } from "./DockControls";


const button = "flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]";

function ToolIcon({ id, tabs }: { id: PanelId; tabs: SidePanel }) {
  const Icon = { memory: BookOpenIcon, browser: BrowserIcon, task: PanelRightIcon, viewer: FileTextIcon, files: FolderIcon, side: MessagesIcon, plan: ListChecksIcon, background: SubAgentsIcon }[id];
  return (
    <span className="relative shrink-0">
      <Icon className="size-4" strokeWidth={1.75} />
      {id === "side" && tabs.sideUnread && <UnreadDot />}
    </span>
  );
}

function Tools({ tabs, dismiss }: { tabs: SidePanel; dismiss: () => void }) {
  return (
    <div role="menu" aria-label={panelsCopy("tabPanels")} className="flex flex-col">
      {PANEL_IDS.filter((id) => id === "memory" ? tabs.memoryAvailable : id !== "viewer" || tabs.ids.includes(id)).map((id) => (
        <button key={id} type="button" role="menuitem" aria-description={activityLabel(id, tabs)} onClick={() => {
            dismiss();
            if (id === "background" && tabs.waiting) tabs.select(id, "review");
            else tabs.select(id);
          }}
          className={`${itemClass} min-h-[35px]`}>
          <ToolIcon id={id} tabs={tabs} />
          <span className="flex-1">{PANEL_TITLES[id]}</span>
          {id === "background" && <TaskCount waiting={tabs.waiting} running={tabs.running} />}
          {tabs.ids.includes(id) && <CheckIcon className="h-4 w-4 text-[var(--accent-ink)]" />}
        </button>
      ))}
      {!DRAWS_TITLE_BAR && <div role="separator" className="mx-2 my-1 border-t border-[var(--border)]" />}
      <ShortcutsItem onSelect={() => { dismiss(); tabs.showShortcuts(); }} />
    </div>
  );
}

function AddPanel({ tabs }: { tabs: SidePanel }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const menu = popup.current;
    const anchor = root.current;
    const strip = anchor?.parentElement;
    if (!menu || !anchor || !strip) return;
    const align = () => {
      const { top, bottom } = strip.getBoundingClientRect();
      const below = window.innerHeight - bottom - 8;
      const flip = below < menu.scrollHeight && top - 8 > below;
      menu.style.left = Math.max(0, Math.min(anchor.offsetLeft, strip.clientWidth - menu.offsetWidth - 4)) + "px";
      menu.style.top = flip ? "auto" : "100%";
      menu.style.bottom = flip ? "100%" : "auto";
      menu.style.maxHeight = Math.max(0, flip ? top - 8 : below) + "px";
    };
    align();
    const observer = new ResizeObserver(align);
    observer.observe(strip);
    if (anchor.previousElementSibling) observer.observe(anchor.previousElementSibling);
    window.addEventListener("resize", align);
    return () => { observer.disconnect(); window.removeEventListener("resize", align); };
  }, [open]);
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
      <button ref={trigger} type="button" className={button} aria-label={panelsCopy("tabOpenPanel")} title={panelsCopy("tabOpenPanel")}
        aria-expanded={open} aria-haspopup="menu" onClick={() => setOpen(!open)}>
        <PlusIcon className="h-4 w-4" />
      </button>
      {open && (
        <div ref={popup} data-native-overlay="" className={`${menuClass} absolute z-10! w-52 max-w-[calc(100%-0.5rem)] overflow-auto`}>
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
  const { interfaceFont } = useAppearance();
  const order = ids.join(",");
  useLayoutEffect(() => {
    const row = list.current;
    if (!row?.parentElement) return;
    // Labels, badges and the layout button all affect what fits. Measure the
    // strip itself and observe its parent so hiding a label cannot cause a loop.
    const fit = () => {
      row.dataset.labels = "all";
      if (row.scrollWidth > row.clientWidth) row.dataset.labels = "active";
      if (row.scrollWidth > row.clientWidth) row.dataset.labels = "icons";
      row.querySelector('[aria-selected="true"]')?.parentElement?.scrollIntoView({ block: "nearest", inline: "nearest" });
    };
    const observer = new ResizeObserver(fit);
    observer.observe(row.parentElement);
    document.fonts?.addEventListener("loadingdone", fit);
    fit();
    return () => {
      observer.disconnect();
      document.fonts?.removeEventListener("loadingdone", fit);
    };
  }, [active, order, tabs.running, tabs.waiting, interfaceFont]);
  const navigate = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const next = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: ids.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    const target = (next + ids.length) % ids.length;
    tabs.select(ids[target]);
    list.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[target]?.focus();
  };
  return (
    <div ref={list} role="tablist" aria-label={panelsCopy("tabSidePanel")} className="group/tabs flex min-w-0 gap-0.5 overflow-x-auto py-1 @[36rem]:gap-1 [scrollbar-width:none]">
      {menu.popup}
      {ids.map((id, i) => {
        const current = active === id;
        const title = PANEL_TITLES[id];
        const activity = activityLabel(id, tabs);
        return (
          <div key={id} {...menu.trigger(id)} className={`flex h-[34px] shrink-0 items-center rounded-[9px] border ${current
            ? "border-[var(--border)] bg-[var(--field-bg)] text-[var(--fg)] shadow-[var(--tab-shadow)]"
            : "border-transparent text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)] data-[menu-open]:bg-[var(--card-bg)]"}`}>
            <button type="button" role="tab" aria-label={title} aria-description={activity} title={activity ? `${title} · ${activity}` : panelsCopy("tabSwitchToTitle", { title })} aria-selected={current} tabIndex={current ? 0 : -1}
              onClick={() => tabs.select(id)} onKeyDown={(event) => navigate(event, i)}
              className="flex h-[34px] min-w-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-1 text-sm leading-5 focus-visible:-outline-offset-2 @[20rem]:px-1.5 @[36rem]:gap-2 @[36rem]:px-2.5">
              <ToolIcon id={id} tabs={tabs} />
              <span className={current ? "group-data-[labels=icons]/tabs:hidden" : "hidden group-data-[labels=all]/tabs:inline"}>{title}</span>
              {id === "background" && !tabs.waiting && <TaskCount waiting={0} running={tabs.running} />}
            </button>
            {id === "background" && tabs.waiting > 0 && (
              <button type="button" aria-label={panelsCopy("tabReviewOldestRequest")} title={panelsCopy("tabReviewOldestRequest")}
                onClick={() => tabs.select(id, "review")}
                className="-ml-1 flex h-7 min-w-6 shrink-0 items-center justify-center rounded-md hover:bg-[var(--warning)]/10">
                <TaskCount waiting={tabs.waiting} running={tabs.running} />
              </button>
            )}
            {current && (
              <button type="button" aria-label={panelsCopy("closePanel", { title })} onClick={() => close(id)}
                className="mr-1 flex size-6 shrink-0 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]">
                <CloseIcon className="size-3.5" />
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
  if (!id) return <div className="m-auto w-64 max-w-full overflow-auto"><Tools tabs={tabs} dismiss={() => {}} /></div>;
  return (
    <div className="@container relative flex h-full shrink-0 items-center gap-1 px-1.5">
      <TabList tabs={tabs} close={actions.close} />
      <AddPanel tabs={tabs} />
      <div className="flex-1" />
      <DockControls tabbed id={id} title={PANEL_TITLES[id]} actions={actions} />
    </div>
  );
}
