import type { ReactNode } from "react";
import { cx } from "../../../lib/connectionsCopy";
import { sk } from "../../../lib/skillsCopy";
import type { BuiltinPlugin } from "../../../types/plugins";
import { ArrowRightIcon, ChevronRightIcon } from "../../icons";
import { ConnectorIcon } from "../ConnectorIcon";
import { checkedCatalogAddress } from "../connectors/helpers";
import { ConnectorMenu } from "../connectors/ConnectorMenu";
import { pendingConnectorAdds, pendingConnectorRemovals } from "../connectors/pending";
import { StatusCell } from "../connectors/StatusCell";
import type { ConnectorRow } from "../connectors/types";
import { entryKey, isBuiltin, skillTitle, type ListEntry } from "./helpers";
import { PluginRow } from "./PluginRow";
import { SkillRow } from "./SkillRow";
import { BuiltinIcon } from "./BuiltinView";

interface InstalledRow {
  title: string;
  group: "attention" | "active" | "inactive";
  included: boolean;
  element: ReactNode;
}

/** The marketplace shows a preview of this same list, including the same actions. */
export function YoursSections({ entries, builtins, connectors, allConnectors, onConnector, onBuiltin, onOpen, onToggle, onRemove,
  onReconnect, onRemoveConnector, expandDefault, expanded, onExpand, sorted, onShowAll }: {
  entries: ListEntry[];
  builtins: BuiltinPlugin[];
  connectors: ConnectorRow[];
  allConnectors: ConnectorRow[];
  onConnector: (name: string, catalog?: boolean) => void;
  onBuiltin: (id: BuiltinPlugin["id"]) => void;
  onOpen: (entry: ListEntry) => void;
  onToggle: (entry: ListEntry) => void;
  onRemove: (entry: ListEntry) => void;
  onRemoveConnector: (row: ConnectorRow) => void;
  onReconnect: (name: string) => void;
  expandDefault: boolean;
  expanded?: Partial<Record<"active" | "inactive", boolean>>;
  onExpand?: (group: "active" | "inactive", show: boolean) => void;
  sorted: boolean;
  onShowAll?: () => void;
}) {
  const rows: InstalledRow[] = [];
  for (const item of builtins) {
    const title = sk(item.id);
    rows.push({ title, group: "active", included: false, element:
      <PluginRow key={item.id} rowKey={item.id} title={title} icon={<BuiltinIcon id={item.id} />} badge={sk("included")}
        metadata={sk("webTools")} onOpen={() => onBuiltin(item.id)} /> });
  }
  for (const row of connectors) {
    const server = row.serverInfo!;
    const hosted = checkedCatalogAddress(row.catalogEntry, server) ? sk("officialConnector") : sk("customConnector");
    const host = server.server_url ? URL.parse(server.server_url)?.host : null;
    const removing = pendingConnectorRemovals.has(row.name);
    const pending = pendingConnectorAdds.has(row.name);
    rows.push({ title: row.title, group: server.connected ? "active" : "attention", included: false, element:
      <PluginRow key={`connector:${row.name}`} rowKey={`connector:${row.name}`} title={row.title} icon={<ConnectorIcon name={row.name} title={row.title} />}
        badge={server.server_url ? undefined : sk("origin_local")}
        metadata={[server.server_url ? hosted : sk("kind_mcp"), host].filter(Boolean).join(" · ")}
        attention={!server.connected && !pending && !removing && <StatusCell row={row} pending={false} />}
        status={removing ? <span role="status">{cx("removing")}</span> : pending && <StatusCell row={row} pending />}
        onOpen={() => onConnector(row.name)}
        actions={!pending && !removing && <ConnectorMenu onReconnect={() => onReconnect(row.name)}
          onRemove={() => onRemoveConnector(row)} connected={server.connected} label={row.title} />} /> });
  }
  for (const entry of entries) {
    const plugin = entry.kind === "plugin";
    // Search and type filters can hide a connected service without disconnecting it.
    const services = plugin ? entry.info.components?.filter((part) => part.kind === "connector" || part.kind === "mcp") ?? [] : [];
    const connected = (name?: string) => allConnectors.some((row) => row.name === name && row.serverInfo?.connected);
    const hasConnection = services.some((part) => connected(part.server));
    const active = hasConnection || (plugin ? entry.enabled : entry.skill.enabled);
    const pending = services.filter((part) => part.setup || part.catalog ||
      (part.server && allConnectors.some((row) => row.name === part.server && row.serverInfo && !row.serverInfo.connected)));
    const setup = () => {
      onOpen(entry);
      // A package with several services needs the user's choice. For just one
      // known service, keep the parent for Back but go straight to its page.
      const target = pending.length === 1 && (pending[0].server || pending[0].catalog);
      if (target && allConnectors.some((row) => row.name === target)) onConnector(target, !!pending[0].catalog);
    };
    rows.push({ title: plugin ? entry.info.name : skillTitle(entry.skill), group: active ? "active" : "inactive", included: isBuiltin(entry), element:
      <SkillRow key={entryKey(entry)} entry={entry} hasConnection={hasConnection} onOpen={() => onOpen(entry)}
        onSetup={pending.length ? setup : undefined}
        onToggle={() => onToggle(entry)} onRemove={() => onRemove(entry)} /> });
  }
  if (sorted) rows.sort((a, b) => a.title.localeCompare(b.title));
  if (!rows.length) return null;
  if (onShowAll) return <InstalledPreview rows={rows} onShowAll={onShowAll} />;
  return <>
    {(["attention", "active", "inactive"] as const).map((group) => {
      const section = rows.filter((row) => row.group === group);
      if (!section.length) return null;
      const included = section.filter((row) => row.included);
      const show = !onExpand || group === "attention" || (expanded?.[group] ?? expandDefault);
      return <section key={group}>
        <h3 className="mb-1 text-lg font-semibold @max-sm:text-base">{sk(group)}</h3>
        {section.filter((row) => !row.included).map((row) => row.element)}
        {!!included.length && group !== "attention" && <>
          <h4 className="mt-3 text-[15px] text-[var(--muted)] @max-sm:text-sm">
            {onExpand ? (
              <button type="button" aria-expanded={show} onClick={() => onExpand(group, !show)}
                aria-label={sk("included") + " · " + names(included)}
                className="flex max-w-full items-center gap-2 py-1 text-left hover:text-[var(--fg)]">
                <ChevronRightIcon className={`h-4 w-4 shrink-0 ${show ? "rotate-90" : ""}`} />
                <span className="[overflow-wrap:anywhere]">{show ? sk("included") : sk("includedNames", { names: names(included) })}</span>
              </button>
            ) : sk("included")}
          </h4>
          {show && included.map((row) => row.element)}
        </>}
      </section>;
    })}
  </>;
}

function names(rows: InstalledRow[]) {
  const titles = rows.slice(0, 3).map((row) => row.title);
  if (rows.length <= 1) return titles.join("");
  if (rows.length <= 3) return sk("lastName", { first: titles.slice(0, -1).join(sk("separator")), last: titles.at(-1)! });
  return sk("moreNames", { names: titles.join(sk("separator")), count: rows.length - 3 });
}

function InstalledPreview({ rows, onShowAll }: { rows: InstalledRow[]; onShowAll: () => void }) {
  // Leave the folded Included group out of the summary when the preview is full.
  const regular = rows.filter((row) => !row.included);
  const ordered = regular.length >= 4 ? regular : [...regular, ...rows.filter((row) => row.included)];
  const remaining = ordered.slice(4);
  return <section>
    <header className="mb-1 flex items-center justify-between gap-2">
      <h3 className="text-[17px] font-semibold @max-sm:text-base">{sk("yourSkills")}</h3>
      <button type="button" data-plugin-key="yours" onClick={onShowAll} className="flex shrink-0 items-center gap-1 hover:underline">
        {sk("showAll")} <ArrowRightIcon className="h-4 w-4" />
      </button>
    </header>
    {ordered.slice(0, 4).map((row) => row.element)}
    {!!remaining.length && <button type="button" data-plugin-key="remaining" onClick={onShowAll}
      className="ml-[54px] mt-4 text-left text-[15px] text-[var(--muted)] [overflow-wrap:anywhere] hover:underline @max-sm:ml-11 @max-sm:text-sm @max-[13rem]:ml-0">
      {names(remaining)}
    </button>}
  </section>;
}
