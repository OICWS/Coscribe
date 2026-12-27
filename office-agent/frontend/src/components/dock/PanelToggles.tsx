import { panelsCopy } from "../../lib/panelsCopy";
import { formatNumber } from "../../lib/i18n";
import { useState } from "react";
import type { PanelId } from "../../lib/dockLayout";
import { showArtifacts } from "../../lib/nav";
import { CONVERSATION_ITEMS, type ToolbarItem } from "../../lib/toolbarItems";
import { DRAWS_TITLE_BAR, TITLE_BAR_ICON } from "../../lib/titleBar";
import { ArtifactsIcon } from "../artifacts";
import { BookOpenIcon, BrowserIcon, FolderIcon, ListChecksIcon, PanelRightIcon, SidebarIcon, SubAgentsIcon } from "../icons";
import { MessagesIcon } from "../SideChatPanel";
import { ToolbarDialog, ToolbarMenu, type ToolbarEntry } from "./ToolbarMenu";

const on = "bg-[var(--accent-soft)] text-[var(--accent-ink)]";

/** The bar's items, in the title bar beside Settings (desktop) or at the right end of the page's
 * header: the pinned ones as buttons, the others in the menu behind the arrow. A panel in a window
 * of its own counts as open; its switch brings that window to the front. The sidebar's own button
 * stays at the left end of the bar, and shows only while the sidebar is pinned. */
export function PanelToggles({
  open,
  onToggle,
  inConversation,
  inWorkspace = false,
  onStartScreen,
  pinned,
  onPinnedChange,
  sidebar,
  artifactsOpen,
  backgroundTitle,
  running,
  waiting,
}: {
  open: (panel: PanelId) => boolean;
  onToggle: (panel: PanelId) => void;
  /** Panels belong to a conversation; elsewhere only the other items are offered. */
  inConversation: boolean;
  inWorkspace?: boolean;
  /** The empty New session page, before the first message. */
  onStartScreen: boolean;
  pinned: readonly ToolbarItem[];
  onPinnedChange: (pinned: ToolbarItem[]) => void;
  sidebar: { open: boolean; toggle: () => void };
  artifactsOpen: boolean;
  backgroundTitle: string;
  running: number;
  waiting: number;
}) {
  const [editing, setEditing] = useState(false);
  const task = open("task");
  const background = open("background");
  const entries: ToolbarEntry[] = [
    { id: "sidebar", label: panelsCopy("sidebar"), menuLabel: sidebar.open ? panelsCopy("hideSidebar") : panelsCopy("showSidebar"), Icon: SidebarIcon, active: sidebar.open, onSelect: sidebar.toggle },
    { id: "artifacts", label: panelsCopy("artifacts"), Icon: ArtifactsIcon, active: artifactsOpen, onSelect: showArtifacts },
    { id: "task", label: panelsCopy("task"), title: task ? panelsCopy("hideTask") : panelsCopy("showTask"), Icon: PanelRightIcon, active: task, onSelect: () => onToggle("task") },
    { id: "plan", label: panelsCopy("plan"), Icon: ListChecksIcon, active: open("plan"), onSelect: () => onToggle("plan") },
    { id: "files", label: panelsCopy("files"), Icon: FolderIcon, active: open("files"), onSelect: () => onToggle("files") },
    { id: "memory", label: panelsCopy("memory"), Icon: BookOpenIcon, active: open("memory"), onSelect: () => onToggle("memory") },
    { id: "side", label: panelsCopy("side"), Icon: MessagesIcon, active: open("side"), onSelect: () => onToggle("side") },
    { id: "browser", label: panelsCopy("browser"), Icon: BrowserIcon, active: open("browser"), onSelect: () => onToggle("browser") },
    {
      id: "background",
      label: backgroundTitle,
      Icon: SubAgentsIcon,
      active: background,
      onSelect: () => onToggle("background"),
      badge: running > 0 && (
        <span
          aria-label={panelsCopy(waiting > 0 ? "waiting" : "running", {
            running: formatNumber(running), waiting: formatNumber(waiting),
          })}
          className={`flex h-4 min-w-4 items-center justify-center rounded-full px-1 text-[10px] font-medium leading-none ${
            waiting > 0 ? "bg-[var(--warning)] text-[var(--bg)]" : "bg-[var(--accent)] text-[var(--accent-fg)]"
          }`}
        >
          {formatNumber(running)}
        </span>
      ),
    },
  ];
  const offered = entries.filter((e) => e.id === "memory" ? inWorkspace : inConversation || !CONVERSATION_ITEMS.includes(e.id));
  const icon = DRAWS_TITLE_BAR ? TITLE_BAR_ICON : { className: "h-[18px] w-[18px]" };
  const off = DRAWS_TITLE_BAR
    ? "text-[var(--fg)] hover:bg-[var(--card-bg)]"
    : "text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]";
  return (
    <>
      {offered
        .filter((e) => e.id !== "sidebar" && pinned.includes(e.id))
        .map(({ id, label, title, Icon, active, onSelect, badge }) => (
          <button
            key={id}
            type="button"
            title={title ?? label}
            aria-pressed={active}
            className={`relative flex h-8 w-8 shrink-0 items-center justify-center rounded-md ${active ? on : off}`}
            onClick={onSelect}
          >
            <Icon {...icon} />
            {badge && <span className="absolute -right-0.5 -top-0.5 motion-safe:animate-pulse">{badge}</span>}
          </button>
        ))}
      {/* On the start page the menu would hold only Artifacts, which the sidebar links to as well,
       * and Edit toolbar, whose items are mostly a conversation's panels. Other pages keep it so
       * the toolbar can still be edited from there. */}
      {(!onStartScreen || (inWorkspace && !pinned.includes("memory"))) && <ToolbarMenu entries={offered.filter((e) => !pinned.includes(e.id))} onEdit={() => setEditing(true)} />}
      {editing && <ToolbarDialog entries={entries} pinned={pinned} onChange={onPinnedChange} onClose={() => setEditing(false)} />}
    </>
  );
}
