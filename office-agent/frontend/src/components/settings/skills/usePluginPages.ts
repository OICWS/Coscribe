import { type MouseEvent, useLayoutEffect, useRef, useState } from "react";
import { sk } from "../../../lib/skillsCopy";
import { getPluginSources, getSkillPlugins } from "../../../lib/pluginRest";
import { useFetchOnActive } from "../../../lib/useFetchOnActive";
import type { PluginFilter } from "./helpers";

export type PluginScope = "custom" | "verified" | "community";
type Page = "settings" | "market" | "yours" | "popular";
interface Options {
  search: string;
  filter: PluginFilter;
  sorted: boolean;
  scope: PluginScope | null;
  included?: Partial<Record<"active" | "inactive", boolean>>;
}

type Location = Options & { page: Page };
type Position = { top: number; key: string; secondary: boolean };

function initial(page: Page, filter: PluginFilter): Location {
  return { page, filter, search: "", sorted: false, scope: null };
}

// Keep the catalog in the tab while a detail replaces the list. The rows
// must already exist when Back restores the scroll position.
export function useMarketplace(active: boolean) {
  const catalog = useFetchOnActive(active, getSkillPlugins, []);
  const sources = useFetchOnActive(active, getPluginSources, []);
  const refresh = () => { catalog.retry(); sources.retry(); };
  return { catalog, sources, refresh };
}

export type Marketplace = ReturnType<typeof useMarketplace>;

// A section has its own search. Going back must not apply that search or a
// marketplace trust filter to the parent list.
export function usePluginPages(filter: PluginFilter, fromChat: boolean) {
  const [path, setPath] = useState(() => [
    initial("settings", filter), ...(fromChat ? [initial("market", filter)] : []),
  ]);
  const positions = useRef(new Map<Page, Position>());
  const current = path.at(-1)!;
  const { page } = current;
  const change = (changes: Partial<Options>) => {
    positions.current.delete(page);
    setPath((prev) => [...prev.slice(0, -1), { ...prev.at(-1)!, ...changes }]);
  };
  const browse = () => setPath([{ ...current, scope: null }, initial("market", "all")]);
  const showAll = (section: "yours" | "popular") => setPath([...path, { ...current, page: section }]);
  const previous = () => {
    positions.current.delete(page);
    setPath(path.slice(0, -1));
  };
  const reveal = (target: "market" | "settings") => {
    positions.current.clear();
    setPath(target === "market" ? [path[0], initial("market", "all")] : [initial("settings", "all")]);
  };
  const section = current.scope === "community" ? "community" : "popular";
  const labels = { settings: "yourSkills", yours: "yourSkills", market: "discover", popular: section } as const;
  const returnLabel = sk(labels[page]);
  return { ...current, change, browse, showAll, previous, reveal, positions, returnLabel };
}

export type PluginPages = ReturnType<typeof usePluginPages>;

// Titles can collide, and a connector poll can reorder the list while its
// details are open. Restore focus by the same stable key used for the row.
export function useListPosition({ page, positions, filter, search, sorted, scope }: PluginPages) {
  const ref = useRef<HTMLDivElement>(null);
  const remember = (event: MouseEvent<HTMLDivElement>) => {
    const origin = event.target as Element;
    const key = origin.closest<HTMLElement>("[data-plugin-key]")?.dataset.pluginKey;
    if (!key) return;
    const panel = event.currentTarget.closest("[data-settings-scroll]");
    positions.current.set(page, { top: panel?.scrollTop ?? 0, key, secondary: !!origin.closest("[data-plugin-secondary]") });
  };
  useLayoutEffect(() => {
    const panel = ref.current?.closest("[data-settings-scroll]");
    const saved = positions.current.get(page);
    if (panel) panel.scrollTop = saved?.top ?? 0;
    if (saved && ref.current) restoreFocus(ref.current, saved);
    // Settings reuses its scrolling element across lists and details.
    return () => { if (panel) panel.scrollTop = 0; };
  }, [page, positions, filter, search, sorted, scope]);
  return { ref, onClickCapture: remember };
}

function restoreFocus(list: HTMLElement, saved: Position) {
  const targets = list.querySelectorAll<HTMLElement>("[data-plugin-key]");
  const target = [...targets].find((el) => el.dataset.pluginKey === saved.key);
  if (!target) return;
  // Quick add and Finish setup can disappear once the action succeeds.
  const secondary = saved.secondary ? target.querySelector<HTMLButtonElement>("[data-plugin-secondary]:enabled") : null;
  const primary = target.matches("button") ? target : target.querySelector("button");
  (secondary ?? primary)?.focus({ preventScroll: true });
}
