import { useEffect, useState, type ReactNode } from "react";
import { refreshGettingStarted, reportConversationModel, useGettingStartedRequests } from "./requests";
import { getProviders } from "../../lib/rest";
import { KeyIcon } from "../icons";
import { primaryButtonClass } from "../settings";

type SettingsPage = "providers" | "workspace" | "connectors";

/** Whether no provider is added yet, and the card above the message box that says so: Coscribe
 * opens without one, and nothing can answer until one is. Asked again each time Settings closes,
 * where one is added; the Getting started checklist looks again then too, and its requests land
 * here. */
export function useNoModelCard(
  showSettings: (page: SettingsPage, start: null) => void,
  settingsOpen: boolean,
  setDraft: (draft: { text: string }) => void,
  conversationModel: string,
): { missing: boolean; card: ReactNode } {
  const [noProviders, setNoProviders] = useState(false);
  // A key the process environment supplies gives the conversation a model without listing a
  // provider, so an empty list alone does not mean nothing can answer.
  const missing = noProviders && !conversationModel;
  useGettingStartedRequests((page) => showSettings(page, null), setDraft);
  useEffect(() => reportConversationModel(conversationModel), [conversationModel]);
  useEffect(() => {
    if (settingsOpen) return;
    refreshGettingStarted();
    let current = true;
    getProviders()
      .then((providers) => current && setNoProviders(Object.keys(providers).length === 0))
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, [settingsOpen]);
  if (!missing) return { missing, card: null };
  const card = (
    <section
      aria-label="Add a model"
      className="absolute bottom-full left-0 right-0 z-20 mb-2 flex items-center gap-3 rounded-[14px] border border-[var(--border)] bg-[var(--bg)] px-4 py-3 shadow-[var(--shadow)]"
    >
      <KeyIcon className="h-4 w-4 shrink-0 text-[var(--muted)]" />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium">Add a model to start</p>
        <p className="text-xs text-[var(--muted)]">Pick a provider and paste its API key. It stays on this computer.</p>
      </div>
      <button
        type="button"
        onClick={() => showSettings("providers", null)}
        className={`${primaryButtonClass} shrink-0`}
      >
        Add a model
      </button>
    </section>
  );
  return { missing, card };
}
