import { useEffect, useRef } from "react";
import { startNewThread } from "../../lib/nav";

/** What the Getting started checklist asks the app for. It is mounted beside App (main.tsx), so
 * it reaches Settings and the message box through window events. */
export type GettingStartedRequest =
  | { kind: "settings"; category: "providers" | "workspace" | "connectors" }
  | { kind: "draft"; text: string };

const REQUEST_EVENT = "coscribe:getting-started";
const REFRESH_EVENT = "coscribe:getting-started-refresh";

export function requestFromApp(request: GettingStartedRequest): void {
  window.dispatchEvent(new CustomEvent(REQUEST_EVENT, { detail: request }));
}

/** Done steps can change in Settings; the checklist looks again when it closes. */
export function refreshGettingStarted(): void {
  window.dispatchEvent(new Event(REFRESH_EVENT));
}

let conversationModel: string | null = null;

/** The open conversation's model, which App knows and the checklist and tour do not; `null`
 * until the server said. */
export function reportConversationModel(model: string | null): void {
  if (conversationModel === model) return;
  conversationModel = model;
  refreshGettingStarted();
}

export function currentConversationModel(): string | null {
  return conversationModel;
}

export function onGettingStartedRefresh(handler: () => void): () => void {
  window.addEventListener(REFRESH_EVENT, handler);
  return () => window.removeEventListener(REFRESH_EVENT, handler);
}

/** App's side: opens a Settings page, or a new conversation with `text` in the message box. */
export function useGettingStartedRequests(
  openSettings: (category: "providers" | "workspace" | "connectors") => void,
  setDraft: (draft: { text: string }) => void,
): void {
  const latest = useRef({ openSettings, setDraft });
  latest.current = { openSettings, setDraft };
  useEffect(() => {
    const listener = (event: Event) => {
      const request = (event as CustomEvent<GettingStartedRequest>).detail;
      if (request.kind === "settings") latest.current.openSettings(request.category);
      else {
        startNewThread();
        latest.current.setDraft({ text: request.text });
      }
    };
    window.addEventListener(REQUEST_EVENT, listener);
    return () => window.removeEventListener(REQUEST_EVENT, listener);
  }, []);
}
