import { useState } from "react";
import { sk } from "../../../lib/skillsCopy";
import { cx } from "../../../lib/connectionsCopy";
import type { PluginComponent, SkillInfo } from "../../../types/plugins";
import { ChevronDownIcon, CodeIcon, LinkIcon, SkillIcon, SubAgentsIcon, TerminalIcon } from "../../icons";
import { CopyButton } from "../../CopyButton";
import { ConnectorIcon } from "../ConnectorIcon";
import { StatusCell } from "../connectors/StatusCell";
import type { ConnectorRow } from "../connectors/types";
import { skillTitle } from "./helpers";

const GROUPS = ["connector", "mcp", "skill", "command", "agent", "hook"] as const;
const icons = { connector: LinkIcon, mcp: TerminalIcon, skill: SkillIcon, command: CodeIcon, agent: SubAgentsIcon };

interface GroupProps {
  items?: PluginComponent[];
  paths?: string[];
  skills?: SkillInfo[];
  onSkill?: (skill: SkillInfo) => void;
  connectors?: ConnectorRow[];
  onDeclaration?: (item: PluginComponent) => void;
  onConnector?: (name: string) => void;
  onFile?: (path: string) => void;
}

function skillPart(skill: SkillInfo, parts: PluginComponent[]) {
  // The manifest can give two folders the same name. Never pick the first one.
  const matches = parts.filter((part) => part.name === skill.name);
  const part = matches.find(({ path }) => {
    if (!skill.package_id || !skill.source_id) return matches.length === 1 && !skill.conflict;
    return path && `${skill.package_id}/${path}` === `${skill.source_id}/SKILL.md`;
  });
  return { kind: "skill" as const, name: skillTitle(skill), description: skill.description, path: part?.path, skill };
}

export function ComponentGroups(props: GroupProps) {
  const [expanded, setExpanded] = useState<string[]>([]);
  return GROUPS.map((kind) => {
    const parts = props.items?.filter((part) => part.kind === kind) ?? [];
    const rows = kind === "skill" && props.skills?.length ? props.skills.map((s) => skillPart(s, parts)) : parts;
    if (!rows.length) return null;
    const unsupported = kind === "command" || kind === "agent" || kind === "hook";
    const all = expanded.includes(kind);
    return (
      <section key={kind} className="flex min-w-0 flex-col gap-3">
        <h3 className="flex flex-wrap items-center gap-2 font-medium">
          {sk(`group_${kind}`)}
          {unsupported && <span className="text-xs font-normal text-[var(--muted)]">{sk("notSupported")}</span>}
        </h3>
        {kind !== "hook" && <div className="@container rounded-xl bg-[var(--card-bg)]/65">
          {rows.slice(0, all ? rows.length : 5).map((item, index) => (
            <ComponentRow key={JSON.stringify([kind, item.path ?? index, item.name])} item={item} {...props} />
          ))}
        </div>}
        {rows.length > 5 && kind !== "hook" && <button type="button" aria-expanded={all} className="flex items-center gap-1.5 self-end text-sm hover:underline"
          onClick={() => setExpanded(all ? expanded.filter((v) => v !== kind) : [...expanded, kind])}>
          {all ? sk("showLess") : `${sk("showAll")} ${rows.length}`}
          <ChevronDownIcon className={`size-4 ${all ? "rotate-180" : ""}`} />
        </button>}
      </section>
    );
  });
}

function ComponentRow({ item, paths, onSkill, connectors, onConnector, onDeclaration, onFile }: GroupProps & {
  item: PluginComponent & { skill?: SkillInfo };
}) {
  const [open, setOpen] = useState(false);
  const { kind, path, skill } = item;
  if (kind === "hook") return null;
  const Icon = icons[kind];
  const service = kind === "connector" || kind === "mcp";
  const row = service && item.server ? connectors?.find((r) => r.serverInfo && r.name === item.server) : undefined;
  const catalog = service && item.catalog ? connectors?.find((r) => r.name === item.catalog)?.catalogEntry : null;
  let manage: (() => void) | undefined;
  if (row && onConnector) manage = () => onConnector(row.name);
  else if (service && onDeclaration) manage = () => onDeclaration(item);
  const name = kind === "command" && !item.name.startsWith("/") ? "/" + item.name : item.name;
  const toggle = () => setOpen(!open);
  const arrow = <ChevronDownIcon className={`size-4 shrink-0 text-[var(--muted)] ${open ? "" : "-rotate-90"}`} />;
  const columns = "grid min-w-0 flex-1 gap-x-3 text-left @sm:grid-cols-[minmax(0,30%)_minmax(0,1fr)]";
  return (
    <div className="relative text-sm after:absolute after:inset-x-4 after:bottom-0 after:border-b after:border-[var(--border)] last:after:hidden @sm:after:left-11">
      <div className="flex items-center rounded-lg hover:bg-[var(--card-bg)]">
        <button type="button" className="flex min-w-0 flex-1 items-center gap-2.5 rounded-lg p-3 @sm:px-4 @max-[14rem]:flex-wrap @max-[14rem]:gap-1 @max-[14rem]:p-2"
          aria-expanded={manage ? undefined : open} onClick={manage ?? toggle}>
          <span className={columns + (manage ? " @max-[14rem]:basis-full" : "")}>
            <span className={`font-medium ${open ? "" : "truncate @max-[14rem]:whitespace-normal"}`}>{name}</span>
            {item.description && <span className={`text-[var(--muted)] ${open ? "" : "truncate"}`}>{item.description}</span>}
          </span>
          {skill && !skill.enabled && <span className="text-xs text-[var(--muted)]">{sk("off")}</span>}
          {manage && !row && <span className="max-w-[40%] text-left text-xs text-[var(--muted)] @max-[14rem]:max-w-full">{sk("notConfigured")}</span>}
          {row && <StatusCell row={row} pending={false} />}
          {!manage && arrow}
          <span aria-hidden="true" className="order-first shrink-0 self-start text-[var(--muted)] @max-[14rem]:hidden">
            {catalog ? <ConnectorIcon name={catalog.name} title={catalog.title ?? catalog.name} /> : <Icon className="size-4" />}
          </span>
        </button>
        {manage && <button type="button" className="rounded-lg p-3 hover:bg-[var(--border)]" aria-expanded={open}
          aria-label={sk("detailsFor", { name })} onClick={toggle}>{arrow}</button>}
      </div>
      {open && <div className="flex flex-col gap-2 px-3 pb-3 @sm:pl-11 @sm:pr-10">
        {service && <ServiceSummary row={row} catalog={catalog} columns={columns} />}
        {item.model && <div className={columns}><span className="text-[var(--muted)]">{sk("model")}</span>{item.model}</div>}
        {path && <div className={columns}>
          <span className="text-[var(--muted)]">{sk("file")}</span>
          {onFile && (!paths || paths.includes(path)) ? <button type="button" className="w-fit text-left text-[var(--accent)] underline underline-offset-2" onClick={() => onFile(path)}>{path}</button> : path}
        </div>}
        {!path && !service && !item.model && !skill && <p className="text-[var(--muted)]">{sk("noComponentFile")}</p>}
        {skill && onSkill && <button type="button" className="w-fit text-left text-[var(--accent)] hover:underline" onClick={() => onSkill(skill)}>{sk("open", { name })}</button>}
      </div>}
    </div>
  );
}

function ServiceSummary({ row, catalog, columns }: {
  row?: ConnectorRow;
  catalog?: ConnectorRow["catalogEntry"];
  columns: string;
}) {
  const [all, setAll] = useState(false);
  const live = row?.serverInfo;
  // Only the server can associate a declaration with a configured connection.
  // A catalog match carries public metadata, never a namesake's live tools.
  const tools = live?.connected ? live.tools?.map((tool) => tool.name) : catalog?.tools;
  const host = live?.server_url ? URL.parse(live.server_url) : null;
  const address = catalog?.server_url ?? (host && /^https?:$/.test(host.protocol) ? host.origin : undefined);
  return <>
    {address && <div className={columns}>
      <span className="text-[var(--muted)]">{catalog ? cx("address") : sk("serviceOrigin")}</span>
      <span className="flex min-w-0 items-start gap-1.5">
        <span className="min-w-0 select-text">{address}</span>
        <CopyButton key={address} title={sk("copyAddress")} getText={() => address}
          className="shrink-0 rounded p-1 text-[var(--muted)] hover:bg-[var(--border)] hover:text-[var(--fg)]" />
      </span>
    </div>}
    {!!tools?.length && <div className={columns}>
      <span className="text-[var(--muted)]">{cx("tools")}</span>
      <div>
        {(all ? tools : tools.slice(0, 5)).join(", ")}
        {tools.length > 5 && <button type="button" aria-expanded={all} className="mt-1 block font-medium hover:underline"
          onClick={() => setAll(!all)}>{all ? cx("less") : cx("all", { name: String(tools.length) })}</button>}
        {!live?.connected && catalog && <p className="mt-1 text-xs text-[var(--muted)]">{cx(catalog.tools_from === "service" ? "last" : "docs")}</p>}
      </div>
    </div>}
    {(catalog ?? live)?.auth === "oauth" && <div className={columns}>
      <span className="text-[var(--muted)]">{cx("login")}</span>{cx(live?.connected ? "connected" : "required")}
    </div>}
    {!live && !catalog && <p className="text-[var(--muted)]">{sk("declaration")}</p>}
  </>;
}
