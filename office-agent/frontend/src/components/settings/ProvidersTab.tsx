import { pc } from "../../lib/providersCopy";
import { useState } from "react";
import { addProvider, getProviders, getProvidersCatalog, removeProvider } from "../../lib/rest";
import { useFetchOnActive } from "../../lib/useFetchOnActive";
import type { ProviderCatalogEntry, ProvidersResponse } from "../../types/settings";
import { ConfirmDialog } from "../ConfirmDialog";
import { FetchRetry } from "./FetchRetry";
import { DiscoverGrid } from "./providers/DiscoverGrid";
import { ProviderPage, type ProviderForm, type ProviderStatus } from "./providers/ProviderPage";
import { PaidSearchSection } from "./providers/PaidSearchSection";
import { ProvidersHeader, type ProvidersView } from "./providers/ProvidersHeader";
import { YoursList, type ProviderRow } from "./providers/YoursList";
import { findEntry, formProblem, providerConnection } from "./providers/catalog";

const EMPTY: { catalog: ProviderCatalogEntry[]; configured: ProvidersResponse } = { catalog: [], configured: {} };

const loadProviders = () =>
  Promise.all([getProvidersCatalog(), getProviders()]).then(([catalog, configured]) => ({ catalog, configured }));

/** The open page: a provider by its name, or the form for a new custom one. */
type Opened = { name: string; savedForm?: ProviderForm } | "custom" | null;

/** Settings > Providers: the providers added (Yours), the ones Coscribe knows
 * (Discover), and a provider's own page with its key and models. */
export function ProvidersTab({ active }: { active: boolean }) {
  const { data, status: loadStatus, error: loadError, retry: refresh } = useFetchOnActive(active, loadProviders, EMPTY);
  const { catalog, configured } = data;
  const [chosenView, setView] = useState<ProvidersView | null>(null);
  const [opened, setOpened] = useState<Opened>(null);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<ProviderStatus>(null);
  const [removeTarget, setRemoveTarget] = useState<string | null>(null);

  const view = chosenView ?? (Object.keys(configured).length > 0 ? "yours" : "discover");
  const configuredName = (name: string) => Object.keys(configured).find((n) => n.toLowerCase() === name.toLowerCase());
  const open = (next: Opened) => {
    setStatus(null);
    setOpened(next);
  };

  const save = async (form: ProviderForm): Promise<boolean> => {
    const saved = configuredName(form.name.trim());
    const problem = formProblem(form, catalog, Boolean(saved && configured[saved].masked_key));
    if (problem) {
      setStatus({ text: problem, error: true });
      return false;
    }
    const name = form.name.trim();
    try {
      const result = await addProvider(providerConnection(form), form.models, form.defaultModel);
      const rejected = Object.values(result.rejected);
      if (rejected.length > 0) {
        setStatus({ text: pc("rejected", { name: rejected[0] }), error: true });
        return false;
      }
      setStatus({ text: result.restart_required ? pc("restart") : pc("saved"), error: false });
    } catch (err) {
      setStatus({ text: err instanceof Error ? err.message : pc("notSaved"), error: true });
      return false;
    }
    setOpened({ name, savedForm: { ...form, name, apiKey: "" } });
    refresh();
    return true;
  };

  const confirmRemove = async () => {
    if (!removeTarget) return;
    const name = removeTarget;
    setRemoveTarget(null);
    try {
      await removeProvider(name);
      setOpened(null);
    } catch (err) {
      setStatus({ text: err instanceof Error ? err.message : pc("failed", { name }), error: true });
    }
    refresh();
  };

  const removeDialog = removeTarget && (
    <ConfirmDialog
      title={pc("confirm")}
      description={pc("removeHint", { name: removeTarget })}
      cancelLabel={pc("cancel")}
      confirmLabel={pc("remove")}
      onCancel={() => setRemoveTarget(null)}
      onConfirm={confirmRemove}
    />
  );

  if (opened) {
    const name = opened === "custom" ? null : opened.name;
    const entry = name ? findEntry(catalog, name) : null;
    const added = name ? configuredName(name) : undefined;
    return (
      <>
        <ProviderPage
          key={name ?? "custom"}
          entry={entry}
          name={entry ? null : name}
          info={added ? configured[added] : null}
          savedForm={opened === "custom" ? undefined : opened.savedForm}
          status={status}
          onBack={() => open(null)}
          onSave={save}
          onRemove={() => added && setRemoveTarget(added)}
        />
        {removeDialog}
      </>
    );
  }

  const q = search.trim().toLowerCase();
  const matches = (text: string) => !q || text.toLowerCase().includes(q);
  const rows: ProviderRow[] = Object.entries(configured).map(([name, info]) => {
    const entry = findEntry(catalog, name);
    return { name, title: entry?.title ?? name, entry, info };
  });
  return (
    <div className="flex flex-col gap-5">
      <PaidSearchSection />
      <ProvidersHeader view={view} onView={setView} search={search} onSearch={setSearch} onAddCustom={() => open("custom")} />
      <FetchRetry status={loadStatus} error={loadError} onRetry={refresh} />
      {loadStatus === "success" && view === "yours" && (
        <YoursList
          rows={rows.filter((r) => matches(`${r.title} ${r.name} ${r.info.models.map((m) => m.id).join(" ")}`))}
          searching={q !== ""}
          onOpen={(n) => open({ name: n })}
          onDiscover={() => setView("discover")}
        />
      )}
      {loadStatus === "success" && view === "discover" && (
        <DiscoverGrid
          entries={catalog.filter((e) => matches(`${e.title} ${e.name} ${e.description}`))}
          added={(e) => configuredName(e.name) !== undefined}
          search={search}
          onOpen={(n) => open({ name: n })}
        />
      )}
      {removeDialog}
    </div>
  );
}
