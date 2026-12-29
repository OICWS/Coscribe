import { useState, type ReactNode } from "react";
import { cx } from "../../../lib/connectionsCopy";
import { sk } from "../../../lib/skillsCopy";
import type { BuiltinPlugin } from "../../../types/plugins";
import { ArrowRightIcon, ChevronRightIcon } from "../../icons";
import { ConnectorIcon } from "../ConnectorIcon";
import { ConnectorMenu } from "../connectors/ConnectorMenu";
import { pendingConnectorAdds, pendingConnectorRemovals } from "../connectors/pending";
import { StatusCell } from "../connectors/StatusCell";
import type { ConnectorRow } from "../connectors/types";
import { entryKey, isBuiltin, type ListEntry } from "./helpers";
import { PluginRow } from "./PluginRow";
import { SkillRow } from "./SkillRow";
import { BuiltinIcon } from "./BuiltinView";

interface InstalledRow {
  title: string;
  active: boolean;
  included: boolean;
  element: ReactNode;
}

/** The marketplace shows a preview of this same list, including the same actions. */
export function YoursSections({ entries, builtins, connectors, allConnectors, onConnector, onBuiltin, onOpen, onToggle, onRemove,
  onReconnect, onRemoveConnector, foldIncluded, sorted, onShowAll }: {
  entries: ListEntry[];
  builtins: BuiltinPlugin[];
  connectors: ConnectorRow[];
  allConnectors: ConnectorRow[];
  onConnector: (name: string) => void;
  onBuiltin: (id: BuiltinPlugin["id"]) => void;
  onOpen: (entry: ListEntry) => void;
  onToggle: (entry: ListEntry) => void;
  onRemove: (entry: ListEntry) => void;
  onRemoveConnector: (row: ConnectorRow) => void;
  onReconnect: (name: string) => void;
  foldIncluded: boolean;
  sorted: boolean;
  onShowAll?: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const rows: InstalledRow[] = [];
  for (const item of builtins) {
    const title = sk(item.id);
    rows.push({ title, active: true, included: false, element:
      <PluginRow key={item.id} title={title} icon={<BuiltinIcon id={item.id} />} badge={sk("included")}
        metadata={sk("webTools")} onOpen={() => onBuiltin(item.id)} /> });
  }
  for (const row of connectors) {
    const server = row.serverInfo!;
    const origin = row.catalogEntry ? sk("origin_official") : sk(server.server_url ? "origin_custom" : "origin_local");
    const host = server.server_url ? URL.parse(server.server_url)?.host : null;
    const removing = pendingConnectorRemovals.has(row.name);
    const pending = pendingConnectorAdds.has(row.name);
    rows.push({ title: row.title, active: server.connected, included: false, element:
      <PluginRow key={`connector:${row.name}`} title={row.title} icon={<ConnectorIcon name={row.name} title={row.title} />}
        metadata={[origin, sk(server.server_url ? "connector" : "kind_mcp"), host].filter(Boolean).join(" · ")}
        status={removing ? <span role="status">{cx("removing")}</span> : (!server.connected || pending) && <StatusCell row={row} pending={pending} />}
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
      if (target && allConnectors.some((row) => row.name === target)) onConnector(target);
    };
    rows.push({ title: plugin ? entry.info.name : entry.skill.name, active, included: isBuiltin(entry), element:
      <SkillRow key={entryKey(entry)} entry={entry} hasConnection={hasConnection} onOpen={() => onOpen(entry)}
        onSetup={pending.length ? setup : undefined}
        onToggle={() => onToggle(entry)} onRemove={() => onRemove(entry)} /> });
  }
  if (sorted) rows.sort((a, b) => a.title.localeCompare(b.title));
  if (!rows.length) return null;
  const visible = rows.filter((row) => !row.included || !foldIncluded || expanded);
  const included = rows.filter((row) => row.included);
  const render = (row: InstalledRow) => row.element;
  if (onShowAll) return <section>
    <header className="mb-2 flex items-center justify-between text-[15px]">
      <h3 className="font-semibold">{sk("yourSkills")}</h3>
      <button type="button" onClick={onShowAll} className="flex items-center gap-1 hover:underline">{sk("showAll")} <ArrowRightIcon className="h-4 w-4" /></button>
    </header>
    {[...rows.filter((row) => !row.included), ...included].slice(0, 4).map(render)}
  </section>;
  return <>
    {[true, false].map((active) => {
      const section = visible.filter((row) => row.active === active);
      const bundled = section.filter((row) => row.included);
      if (!section.length) return null;
      return <section key={String(active)}>
        <h3 className="mb-2 text-[16px] font-semibold">{sk(active ? "active" : "inactive")}</h3>
        {section.filter((row) => !row.included).map(render)}
        {!!bundled.length && <h4 className="mt-3 text-sm text-[var(--muted)]">{sk("included")}</h4>}
        {bundled.map(render)}
      </section>;
    })}
    {foldIncluded && !!included.length && <button type="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}
      className="flex w-fit items-center gap-2 text-left text-sm text-[var(--muted)] hover:text-[var(--fg)]">
      <ChevronRightIcon className={`h-4 w-4 shrink-0 ${expanded ? "rotate-90" : ""}`} />
      <span>{sk("included")} · {included.slice(0, 3).map((row) => row.title).join(", ")}
        {included.length > 3 && " " + sk("moreNames", { count: included.length - 3 })}</span>
    </button>}
  </>;
}
