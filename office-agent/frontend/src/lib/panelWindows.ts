import type { DeliveryEvidence } from "./taskDeliverables";
/** A panel opened in a window of its own (office-agent-desktop's
 * main/panelWindows.ts). The main window owns the conversation and its
 * socket, so it sends each panel's data across, and the panel's window
 * sends back what the user does there. */

import type { CommentLink } from "./slideComments";
import type { FilePlace } from "./viewers";
import { useCallback, useEffect, useRef, useState } from "react";
import type { BrowserCapture } from "./browserCapture";
import type { ApprovalScope } from "../types/session";
import type { ScheduledRun, ScheduledTask } from "../types/settings";
import type { PanelId, Rect } from "./dockLayout";
import { PANEL_IDS, STAYS_IN_MAIN_WINDOW } from "./dockLayout";
import { isElectron } from "./electron";
import type { PlanComment } from "./planComments";
import type { PlanPanelAction } from "./planState";
import type { DraftStep } from "./planTaskDraft";
import type { ProgressItem } from "./workflowProgress";

import type { LiveDoc } from "./docDrafts";

export type PanelWindowState =
  | {
      panel: "task";
      delivery: DeliveryEvidence;
      threadId: string;
      title: string;
      task: ScheduledTask | null;
      run: ScheduledRun | null;
      workflowSteps: ProgressItem[] | null;
      refreshSignal: string;
      busy: boolean;
      canSaveAsWorkflow: boolean;
    }
  | { panel: "browser"; threadId: string }
  | { panel: "background"; threadId: string; refreshKey: number; focusTaskId: string | null }
  | { panel: "viewer"; threadId: string; path: string | null; refreshKey: string; draft?: LiveDoc; generated?: import("./draftPages").GeneratedDeck; at?: FilePlace }
  | {
      panel: "plan";
      threadId: string;
      tasks: ProgressItem[];
      plan: string | null;
      planId: string | null;
      busy: boolean;
      comments: PlanComment[];
      review: { planId: string; steps: DraftStep[] } | null;
    }
  | { panel: "files"; threadId: string; refreshKey: string }
  | { panel: "side"; threadId: string };

export type PanelWindowAction =
  | { type: "openTask"; task: ScheduledTask }
  | { type: "saveAsWorkflow" }
  | { type: "view"; path: string }
  | { type: "adopted"; threadId: string; path: string; fileRevision?: string; inline?: boolean }
  | { type: "preview"; threadId: string; path: string | null }
  | { type: "sendToChat"; capture: BrowserCapture }
  | { type: "sendComment"; text: string; link?: CommentLink }
  | PlanPanelAction
  | { type: "stopAgent" }
  | { type: "tasksCleared" }
  | { type: "approve"; id: string; approved: boolean; scope?: ApprovalScope };

/** The panel this page shows on its own, when it is a panel's window. */
export const PANEL_WINDOW: PanelId | null = (() => {
  const panel = new URLSearchParams(window.location.search).get("panelWindow");
  return PANEL_IDS.includes(panel as PanelId) && panel !== "memory" ? (panel as PanelId) : null;
})();

export function canOpenPanelWindows(): boolean {
  return isElectron() && typeof window.coscribeDesktop.openPanelWindow === "function";
}

async function openPanelWindow(request: {
  panel: PanelId;
  title: string;
  threadId: string;
  x: number;
  y: number;
  width: number;
  height: number;
}): Promise<void> {
  await window.coscribeDesktop.openPanelWindow?.(request);
}

export function focusPanelWindow(panel: PanelId): void {
  void window.coscribeDesktop?.focusPanelWindow?.(panel);
}

async function listPanelWindows(): Promise<PanelId[]> {
  if (!canOpenPanelWindows()) return [];
  const panels = (await window.coscribeDesktop.listPanelWindows?.()) ?? [];
  return panels.filter((p): p is PanelId => PANEL_IDS.includes(p as PanelId) && p !== "memory");
}

function sendPanelWindowState(state: PanelWindowState): void {
  window.coscribeDesktop?.sendPanelWindowState?.(state.panel, state);
}

function onPanelWindowAction(callback: (panel: PanelId, action: PanelWindowAction) => void): () => void {
  if (!canOpenPanelWindows()) return () => {};
  return (
    window.coscribeDesktop.onPanelWindowAction?.((payload) => {
      const { panel, action } = payload as { panel: PanelId; action: PanelWindowAction };
      callback(panel, action);
    }) ?? (() => {})
  );
}

/** `dock`: closed by "Return to the main window", else by its close button. */
function onPanelWindowClosed(callback: (panel: PanelId, dock: boolean) => void): () => void {
  if (!canOpenPanelWindows()) return () => {};
  return (
    window.coscribeDesktop.onPanelWindowClosed?.((payload) => {
      const { panel, dock } = payload as { panel: PanelId; dock: boolean };
      callback(panel, dock);
    }) ?? (() => {})
  );
}

export function onPanelWindowState(callback: (state: PanelWindowState) => void): () => void {
  return window.coscribeDesktop?.onPanelWindowState?.((payload) => callback(payload as PanelWindowState)) ?? (() => {});
}

export function sendPanelWindowAction(action: PanelWindowAction): void {
  window.coscribeDesktop?.sendPanelWindowAction?.(action);
}

export function dockPanelWindow(): void {
  window.coscribeDesktop?.dockPanelWindow?.();
}

export async function setPanelWindowPinned(pinned: boolean): Promise<boolean> {
  return (await window.coscribeDesktop?.setPanelWindowPinned?.(pinned)) ?? false;
}

export function setTitleBarHeight(height: number): void {
  window.coscribeDesktop?.setTitleBarHeight?.(height);
}

/** The main window's side: which panels are in windows of their own, and
 * keeping each one's data current there. `states` is what each panel
 * would show now; the handlers' latest versions are used. */
export function usePanelWindows({
  states,
  titles,
  threadId,
  onAction,
  onClosed,
}: {
  states: Record<Exclude<PanelId, "memory">, PanelWindowState>;
  titles: Record<PanelId, string>;
  threadId: string;
  onAction: (action: PanelWindowAction) => void;
  onClosed: (panel: PanelId, dock: boolean) => void;
}) {
  const [poppedOut, setPoppedOut] = useState<PanelId[]>([]);
  const handlers = useRef({ onAction, onClosed });
  handlers.current = { onAction, onClosed };
  const sent = useRef(new Map<PanelId, string>());

  useEffect(() => {
    void listPanelWindows().then((panels) => setPoppedOut((current) => [...new Set([...current, ...panels])]));
    const stopAction = onPanelWindowAction((_panel, action) => handlers.current.onAction(action));
    const stopClosed = onPanelWindowClosed((panel, dock) => {
      sent.current.delete(panel);
      setPoppedOut((current) => current.filter((p) => p !== panel));
      handlers.current.onClosed(panel, dock);
    });
    return () => {
      stopAction();
      stopClosed();
    };
  }, []);

  useEffect(() => {
    for (const panel of poppedOut) {
      if (panel === "memory") continue;
      const json = JSON.stringify(states[panel]);
      if (sent.current.get(panel) === json) continue;
      sent.current.set(panel, json);
      sendPanelWindowState(states[panel]);
    }
  });

  const popOut = useCallback(
    (panel: PanelId, rect: Rect) => {
      if (STAYS_IN_MAIN_WINDOW.includes(panel)) return;
      sent.current.delete(panel);
      setPoppedOut((current) => (current.includes(panel) ? current : [...current, panel]));
      void openPanelWindow({
        panel,
        title: titles[panel],
        threadId,
        x: window.screenX + rect.x,
        y: window.screenY + rect.y,
        width: rect.w,
        height: rect.h,
      });
    },
    [titles, threadId],
  );

  return { poppedOut, popOut };
}
