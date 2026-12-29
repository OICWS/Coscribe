import { useLayoutEffect, useRef, useState } from "react";
import type { PanelId } from "../../lib/dockLayout";
import { showArtifacts } from "../../lib/nav";
import { CONVERSATION_ITEMS, type Toolbar, type ToolbarItem } from "../../lib/toolbarItems";
import { DRAWS_TITLE_BAR, TITLE_BAR_ICON } from "../../lib/titleBar";
import { ArtifactsIcon } from "../artifacts";
import { BrowserIcon, FolderIcon, LayoutRightIcon, ListChecksIcon, MessagesIcon, PanelRightIcon, SidebarIcon, SubAgentsIcon } from "../icons";
import type { SidePanel } from "./conversationPanels";
import { activityLabel, TaskCount, UnreadDot } from "./PanelActivity";
import { ToolbarDialog, ToolbarMenu, type ToolbarEntry } from "./ToolbarMenu";

const on = "bg-[var(--accent-soft)] text-[var(--accent-ink)]";

/** The web header only has the space left over by the side panel. */
function useCompactBar(tabbed: boolean) {
  const ref = useRef<HTMLButtonElement>(null);
  const [compact, setCompact] = useState(false);
  useLayoutEffect(() => {
    const header = ref.current?.parentElement;
    if (!tabbed || !header || DRAWS_TITLE_BAR) return;
    const measure = () => setCompact(header.clientWidth < 500);
    const observer = new ResizeObserver(measure);
    observer.observe(header);
    measure();
    return () => observer.disconnect();
  }, [tabbed]);
  return { ref, compact: tabbed && compact };
}

/** The bar's items, in the title bar beside Settings (desktop) or at the right end of the page's
 * header: the pinned ones as buttons, the others in the menu behind the arrow. A panel in a window
 * of its own counts as open; its switch brings that window to the front. The sidebar's own button
 * stays at the left end of the bar, and shows only while the sidebar is pinned. */
export function PanelToggles({
  tabs,
  open,
  onToggle,
  inConversation,
  onStartScreen,
  toolbar,
  sidebar,
  artifactsOpen,
  backgroundTitle,
  running,
  waiting,
}: {
  tabs?: SidePanel;
  open: (panel: PanelId) => boolean;
  onToggle: (panel: PanelId) => void;
  /** Panels belong to a conversation; elsewhere only the other items are offered. */
  inConversation: boolean;
  /** The empty New session page, before the first message. */
  onStartScreen: boolean;
  toolbar: Toolbar;
  sidebar: { open: boolean; toggle: () => void };
  artifactsOpen: boolean;
  backgroundTitle: string;
  running: number;
  waiting: number;
}) {
  const { pinned, onPinnedChange, editing, setEditing } = toolbar;
  const { ref, compact } = useCompactBar(Boolean(tabs));
  const task = open("task");
  const background = open("background");
  const entries: ToolbarEntry[] = [
    { id: "sidebar", label: "Sidebar", menuLabel: sidebar.open ? "Hide sidebar" : "Show sidebar", Icon: SidebarIcon, active: sidebar.open, onSelect: sidebar.toggle },
    { id: "artifacts", label: "Artifacts", Icon: ArtifactsIcon, active: artifactsOpen, onSelect: showArtifacts },
    { id: "task", label: "Task details", title: tabs ? "Task details" : task ? "Hide task details" : "Show task details", Icon: PanelRightIcon, active: task, onSelect: () => onToggle("task") },
    { id: "plan", label: "Plan", Icon: ListChecksIcon, active: open("plan"), onSelect: () => onToggle("plan") },
    { id: "files", label: "Files", Icon: FolderIcon, active: open("files"), onSelect: () => onToggle("files") },
    { id: "side", label: "Side chat", Icon: MessagesIcon, active: open("side"), onSelect: () => onToggle("side"), badge: tabs?.sideUnread && <UnreadDot /> },
    { id: "browser", label: "Browser", Icon: BrowserIcon, active: open("browser"), onSelect: () => onToggle("browser") },
    {
      id: "background",
      label: "Background tasks",
      title: backgroundTitle,
      menuLabel: backgroundTitle,
      Icon: SubAgentsIcon,
      active: background,
      onSelect: () => tabs && waiting ? tabs.select("background", "review") : onToggle("background"),
      badge: (waiting > 0 || running > 0) && <TaskCount waiting={waiting} running={running} />,
    },
  ];
  const offered = entries.filter((e) => inConversation || !CONVERSATION_ITEMS.includes(e.id));
  const shown = (id: ToolbarItem) => {
    if (tabs && id === "background" && waiting > 0) return !tabs.expanded || !tabs.ids.includes("background");
    if (tabs?.expanded && CONVERSATION_ITEMS.includes(id)) return false;
    if (tabs?.sideUnread && id === "side") return true;
    return !compact && pinned.includes(id);
  };
  const icon = DRAWS_TITLE_BAR ? TITLE_BAR_ICON : { className: "h-[18px] w-[18px]" };
  const off = DRAWS_TITLE_BAR
    ? "text-[var(--fg)] hover:bg-[var(--card-bg)]"
    : "text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]";
  return (
    <>
      {offered
        .filter((e) => e.id !== "sidebar" && shown(e.id))
        .map(({ id, label, title, Icon, active, onSelect, badge }) => (
          <button
            key={id}
            type="button"
            title={id === "side" && tabs?.sideUnread ? "Side chat · Unread reply" : title ?? label}
            aria-label={tabs ? label : undefined}
            aria-description={activityLabel(id, tabs)}
            aria-pressed={active}
            className={`relative flex h-8 w-8 shrink-0 items-center justify-center rounded-md ${active ? on : off}`}
            onClick={onSelect}
          >
            <Icon {...icon} />
            {badge && <span className={`absolute flex ${id === "side" ? "right-1.5 top-1.5" : "right-0 top-0"} ${tabs ? "" : "motion-safe:animate-pulse"}`}>{badge}</span>}
          </button>
        ))}
      {/* Tabbed conversations put these actions in the panel picker, even before the first tab. */}
      {!tabs && !onStartScreen && <ToolbarMenu entries={offered.filter((e) => !shown(e.id))} toolbar={toolbar} />}
      {tabs && (
        <button ref={ref} type="button" title={tabs.expanded ? "Hide side panel" : "Show side panel"}
          aria-expanded={tabs.expanded} onClick={tabs.toggle}
          className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-md ${tabs.expanded ? on : off}`}>
          <LayoutRightIcon {...icon} />
        </button>
      )}
      {editing && <ToolbarDialog entries={entries} pinned={pinned} onChange={onPinnedChange} onClose={() => setEditing(false)} tabbed={!!tabs} />}
    </>
  );
}
