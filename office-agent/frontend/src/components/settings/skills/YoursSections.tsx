import type { ReactNode } from "react";
import { sk } from "../../../lib/skillsCopy";
import type { BuiltinPlugin } from "../../../types/plugins";
import { ConnectorIcon } from "../ConnectorIcon";
import { pendingConnectorAdds } from "../connectors/pending";
import { StatusCell } from "../connectors/StatusCell";
import type { ConnectorRow } from "../connectors/types";
import { entryKey, isBuiltin, type ListEntry } from "./helpers";
import { CountBadge } from "./badges";
import { PluginRow } from "./PluginRow";
import { SkillRow } from "./SkillRow";
import { BuiltinIcon } from "./BuiltinView";

function Section({ title, count, children }: { title: string; count: number; children: ReactNode }) {
  if (!count) return null;
  return (
    <section>
      <h3 className="mb-1 flex items-center gap-2 text-[15px] font-semibold">
        {title} <CountBadge count={count} />
      </h3>
      {children}
    </section>
  );
}

export function YoursSections({ entries, builtins, connectors, onConnector, onBuiltin, onOpen, onToggle, onRemove }: {
  entries: ListEntry[];
  builtins: BuiltinPlugin[];
  connectors: ConnectorRow[];
  onConnector: (name: string) => void;
  onBuiltin: (id: BuiltinPlugin["id"]) => void;
  onOpen: (entry: ListEntry) => void;
  onToggle: (entry: ListEntry) => void;
  onRemove: (entry: ListEntry) => void;
}) {
  const skillRow = (entry: ListEntry) => <SkillRow key={entryKey(entry)} entry={entry} onOpen={() => onOpen(entry)}
    onToggle={() => onToggle(entry)} onRemove={() => onRemove(entry)} />;
  const installed = entries.filter((entry) => !isBuiltin(entry));
  const bundled = entries.filter(isBuiltin);
  return (
    <>
      <Section title={sk("toolsGroup")} count={builtins.length + connectors.length}>
        {builtins.map((item) => (
          <PluginRow key={item.id} title={sk(item.id)} icon={<BuiltinIcon id={item.id} />}
            metadata={[sk("origin_builtin"), sk(item.id === "browser" ? "webTools" : "labTools")].join(" · ")}
            status={item.enabled ? sk("on") : sk("off")} onOpen={() => onBuiltin(item.id)} />
        ))}
        {connectors.map((row) => {
          const server = row.serverInfo!;
          const origin = row.catalogEntry ? sk("origin_official") : sk(server.server_url ? "origin_custom" : "origin_local");
          const host = server.server_url ? URL.parse(server.server_url)?.host : sk("kind_mcp");
          return (
            <PluginRow key={`connector:${row.name}`} title={row.title} icon={<ConnectorIcon name={row.name} title={row.title} />}
              metadata={[origin, sk("connector"), host].filter(Boolean).join(" · ")}
              status={<StatusCell row={row} pending={pendingConnectorAdds.has(row.name)} />} onOpen={() => onConnector(row.name)} />
          );
        })}
      </Section>
      <Section title={sk("installed")} count={installed.length}>{installed.map(skillRow)}</Section>
      <Section title={sk("builtins")} count={bundled.length}>{bundled.map(skillRow)}</Section>
    </>
  );
}
