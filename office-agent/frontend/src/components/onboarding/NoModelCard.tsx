import { useEffect, useState, type ReactNode } from "react";
import { refreshGettingStarted, reportConversationModel, useGettingStartedRequests } from "./requests";
import { getConfig, getProviders } from "../../lib/rest";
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
  const [providerStatus, setProviderStatus] = useState({ any: false, defaultAvailable: false });
  // Once Settings restores the pending default, the server can take it on the next send.
  const missing = !conversationModel && !providerStatus.defaultAvailable;
  useGettingStartedRequests((page) => showSettings(page, null), setDraft);
  useEffect(() => reportConversationModel(conversationModel), [conversationModel]);
  useEffect(() => {
    if (settingsOpen) return;
    refreshGettingStarted();
    let current = true;
    Promise.all([getProviders(), getConfig()])
      .then(([providers, config]) => {
        if (!current) return;
        const provider = config.COSCRIBE_DEFAULT_MODEL?.split(":")[0];
        setProviderStatus({
          any: Object.keys(providers).length > 0,
          defaultAvailable: !!provider && Object.hasOwn(providers, provider),
        });
      })
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, [settingsOpen]);
  if (!missing) return { missing, card: null };
  const title = providerStatus.any ? "Choose a model to start" : "Add a model to start";
  const card = (
    <section
      aria-label={title}
      className="absolute bottom-full left-0 right-0 z-20 mb-2 flex items-center gap-3 rounded-[14px] border border-[var(--border)] bg-[var(--bg)] px-4 py-3 shadow-[var(--shadow)]"
    >
      <KeyIcon className="h-4 w-4 shrink-0 text-[var(--muted)]" />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium">{title}</p>
        <p className="text-xs text-[var(--muted)]">
          {providerStatus.any
            ? "Select an available model in the model menu, or restore your provider in Settings."
            : "Add or restore a provider in Settings. Its API key stays on this computer."}
        </p>
      </div>
      <button
        type="button"
        onClick={() => showSettings("providers", null)}
        className={`${primaryButtonClass} shrink-0`}
      >
        {providerStatus.any ? "Open Providers" : "Add a model"}
      </button>
    </section>
  );
  return { missing, card };
}
