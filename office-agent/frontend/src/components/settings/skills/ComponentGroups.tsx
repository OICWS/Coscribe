import { useState } from "react";
import { sk } from "../../../lib/skillsCopy";
import type { PluginComponent, SkillInfo } from "../../../types/plugins";
import { ChevronDownIcon } from "../../icons";
import { StatusCell } from "../connectors/StatusCell";
import type { ConnectorRow } from "../connectors/types";
import { CountBadge } from "./badges";
import { skillTitle } from "./helpers";

const GROUPS = ["connector", "mcp", "skill", "agent", "command", "hook"] as const;

export function ComponentGroups({ items, skills, onSkill, connectors, onConnector, onDeclaration, onFile }: {
  items?: PluginComponent[];
  skills?: SkillInfo[];
  onSkill?: (skill: SkillInfo) => void;
  connectors?: ConnectorRow[];
  onDeclaration?: (item: PluginComponent) => void;
  onConnector?: (name: string) => void;
  onFile?: (path: string) => void;
}) {
  const [expanded, setExpanded] = useState<string[]>([]);
  return GROUPS.map((kind) => {
    const parts = items?.filter((part) => part.kind === kind) ?? [];
    const rows = kind === "skill" && skills?.length ? skills : parts;
    if (!rows.length) return null;
    const service = kind === "connector" || kind === "mcp";
    const unsupported = !service && kind !== "skill";
    const all = expanded.includes(kind);
    return (
      <section key={kind} className="flex flex-col gap-2">
        <h3 className="flex flex-wrap items-center gap-2 text-sm font-semibold">
          {sk(`group_${kind}`)} {kind !== "hook" && <CountBadge count={rows.length} />}
          {unsupported && <span className="text-xs font-normal text-[var(--muted)]">{sk("notSupported")}</span>}
        </h3>
        {kind !== "hook" && <div className="divide-y divide-[var(--border)] rounded-xl bg-[var(--card-bg)]/60">
          {rows.slice(0, all ? rows.length : 5).map((item, index) => {
            const key = `${item.name}:${index}`;
            const skill = "enabled" in item ? item : null;
            const part = "kind" in item ? item : null;
            const row = part?.server && connectors?.find((r) => r.serverInfo && r.name === part.server);
            const open = skill && onSkill ? () => onSkill(skill)
              : row && onConnector ? () => onConnector(row.name)
              : service && part && onDeclaration ? () => onDeclaration(part)
              : null;
            const content = (
              <>
                <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">
                  <span className="font-medium">{skill ? skillTitle(skill) : item.name}</span>
                  {item.description && <span className="mt-1 block text-[13px] text-[var(--muted)]">{item.description}</span>}
                </span>
                {skill && !skill.enabled && <span className="text-xs text-[var(--muted)]">{sk("off")}</span>}
                {service && !row && onDeclaration && <span className="text-xs text-[var(--muted)]">{sk("notConfigured")}</span>}
                {row && <StatusCell row={row} pending={false} />}
                <ChevronDownIcon className={`h-4 w-4 shrink-0 text-[var(--muted)] ${open ? "-rotate-90" : "group-open:rotate-180"}`} />
              </>
            );
            const style = "flex w-full cursor-pointer items-center gap-2 rounded-lg p-3 text-left text-sm hover:bg-[var(--card-bg)]";
            if (open) return <button key={key} className={style} type="button" onClick={open}>{content}</button>;
            return <details key={key} className="group">
              <summary className={style}>{content}</summary>
              <div className="flex flex-col gap-2 px-3 pb-3 text-sm text-[var(--muted)]">
                {service && <p>{sk("connectorSetup")}</p>}
                {part?.model && <p>{sk("model")} · {part.model}</p>}
                {part?.path && (onFile
                  ? <button type="button" className="text-left text-[var(--accent)] underline" onClick={() => onFile(part.path!)}>{part.path}</button>
                  : <p>{sk("file")} · {part.path}</p>)}
              </div>
            </details>;
          })}
        </div>}
        {rows.length > 5 && kind !== "hook" && <button type="button" aria-expanded={all} className="self-end text-sm"
          onClick={() => setExpanded(all ? expanded.filter((v) => v !== kind) : [...expanded, kind])}>
          {all ? sk("showLess") : sk("showAll")} {rows.length}
        </button>}
      </section>
    );
  });
}
