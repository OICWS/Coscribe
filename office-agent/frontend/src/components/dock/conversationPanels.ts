import { useCallback, useState } from "react";
import type { PanelId } from "../../lib/dockLayout";
import type { Toolbar } from "../../lib/toolbarItems";
import { useTaskDetailsPreference } from "./taskDetailsPreference";

interface Panels {
  order: PanelId[];
  recent: PanelId[];
  collapsed: boolean;
  picker: boolean;
}

const EMPTY: Panels = { order: [], recent: [], collapsed: false, picker: false };

// Task details can already be open by preference, before the first local click.
// Its first selection must leave it at the front of the strip.
function withTaskPreference(state: Panels, wanted: boolean): Panels {
  if (!wanted || state.order.includes("task")) return state;
  return { ...state, order: ["task", ...state.order] };
}

/** Tab order must stay fixed when the user visits a tab. Recency only decides
 * which one comes forward when the current tab closes or leaves the window. */
export function changePanel(state: Panels, id: PanelId, open: boolean, activate = true): Panels {
  const others = state.recent.filter((p) => p !== id);
  if (!open) return { ...state, order: state.order.filter((p) => p !== id), recent: others, picker: false };
  const order = state.order.includes(id) ? state.order : [...state.order, id];
  if (!activate) return { ...state, order };
  return { order, recent: [id, ...others], collapsed: false, picker: false };
}

export interface SidePanel {
  memoryAvailable?: boolean;
  toolbar: Toolbar;
  threadId: string;
  ids: PanelId[];
  active: PanelId | undefined;
  expanded: boolean;
  toggle: () => void;
  select: (id: PanelId, intent?: "review") => void;
  move: (id: PanelId, direction: -1 | 1) => void;
  running: number;
  waiting: number;
  sideUnread: boolean;
}

/** Swap visible neighbours. Detached tools keep their slots and a
 * remembered first tab can be active without a recent click. */
export function moveTab(state: Panels, ids: PanelId[], id: PanelId, direction: -1 | 1): Panels {
  const index = ids.indexOf(id);
  const next = ids[index + direction];
  if (index < 0 || !next) return state;
  const order = state.order.map((p) => p === id ? next : p === next ? id : p);
  const recent = state.recent.some((p) => ids.includes(p)) ? state.recent : [...state.recent, ids[0]];
  return { ...state, order, recent };
}

export function useConversationPanels(threadId: string, tabbed: boolean) {
  const [unreadThread, setUnreadThread] = useState<string | null>(null);
  const setSideUnread = useCallback((unread: boolean) => setUnreadThread(unread ? threadId : null), [threadId]);
  const [byThread, setByThread] = useState<Record<string, Panels>>({});
  const [taskPanelWanted, chooseTask] = useTaskDetailsPreference(threadId);
  const current = byThread[threadId] ?? EMPTY;
  const update = (thread: string, change: (prev: Panels) => Panels) =>
    setByThread((all) => ({ ...all, [thread]: change(all[thread] ?? EMPTY) }));
  const setPanelOpen = (id: PanelId, open: boolean, thread = threadId, activate = true) => {
    if (id === "task") chooseTask(open, !tabbed);
    update(thread, (prev) => changePanel(withTaskPreference(prev, id === "task" && taskPanelWanted), id, open, activate));
  };
  const sidePanel = (visible: PanelId[], select: SidePanel["select"], running: number, waiting: number, toolbar: Toolbar): SidePanel => {
    const ids = withTaskPreference(current, taskPanelWanted).order.filter((id) => visible.includes(id));
    const active = current.recent.find((id) => ids.includes(id)) ?? ids[0];
    const expanded = !current.collapsed && (ids.length > 0 || current.picker);
    const toggle = () => update(threadId, (prev) => ({ ...prev, collapsed: expanded, picker: !expanded && !active }));
    const sideUnread = unreadThread === threadId && ids.includes("side");
    const move: SidePanel["move"] = (id, direction) =>
      update(threadId, (prev) => moveTab(withTaskPreference(prev, taskPanelWanted), ids, id, direction));
    return { threadId, ids, active, expanded, toggle, select, move, running, waiting, toolbar, sideUnread };
  };
  return { openPanels: current.order, taskPanelWanted, setPanelOpen, sidePanel, setSideUnread };
}
