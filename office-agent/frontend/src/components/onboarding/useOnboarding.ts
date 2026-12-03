import { useEffect } from "react";
import { refreshGettingStarted, reportConversationModel, useGettingStartedRequests } from "./requests";

type SettingsPage = "providers" | "workspace" | "connectors";

/** App's side of onboarding, which is mounted beside it: the tour and the checklist ask it to
 * open Settings or fill the message box, and learn from it whether the open conversation has a
 * model (`null` until the server said). Both look again each time Settings closes, where a
 * provider is added. */
export function useOnboarding(
  showSettings: (page: SettingsPage, start: null) => void,
  settingsOpen: boolean,
  setDraft: (draft: { text: string }) => void,
  conversationModel: string | null,
): void {
  useGettingStartedRequests((page) => showSettings(page, null), setDraft);
  useEffect(() => reportConversationModel(conversationModel), [conversationModel]);
  useEffect(() => {
    if (!settingsOpen) refreshGettingStarted();
  }, [settingsOpen]);
}
