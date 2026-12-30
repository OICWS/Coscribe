import { formatNumber } from "../../lib/i18n";
import { panelsCopy } from "../../lib/panelsCopy";
import type { ToolbarItem } from "../../lib/toolbarItems";
import type { SidePanel } from "./conversationPanels";

type Activity = Pick<SidePanel, "running" | "waiting" | "sideUnread">;

export function activityLabel(id: ToolbarItem | "viewer", activity?: Activity) {
  if (id === "side" && activity?.sideUnread) return panelsCopy("tabUnreadReply");
  if (id !== "background" || !activity) return;
  if (activity.waiting) return panelsCopy("waitingCount", { count: formatNumber(activity.waiting) });
  if (activity.running) return panelsCopy("runningCount", { count: formatNumber(activity.running) });
}

/** An amber count always means decisions to make. Running tasks never inflate it. */
export function TaskCount({ waiting, running }: Pick<Activity, "waiting" | "running">) {
  if (!waiting && !running) return null;
  return (
    <span aria-hidden="true" className={`inline-flex h-4 min-w-4 items-center justify-center rounded-full px-1 text-[11px] font-medium tabular-nums leading-none ${
      waiting ? "bg-[var(--warning)] text-[var(--bg)]" : "bg-[var(--accent)] text-[var(--accent-fg)]"
    }`}>
      {formatNumber(waiting || running || 0)}
    </span>
  );
}

export function UnreadDot() {
  return <span aria-hidden="true" className="absolute -right-0.5 -top-0.5 size-2 rounded-full bg-[var(--accent)] ring-2 ring-[var(--panel-bg)]" />;
}
