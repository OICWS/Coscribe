import { useState } from "react";
import { cx } from "../../../lib/connectionsCopy";
import type { ConnectorTool, ConnectorToolPolicy } from "../../../types/settings";
import { BanIcon, CheckCircleIcon, ChevronDownIcon, HandIcon, SearchIcon } from "../../icons";
import { SelectMenu } from "../../SelectMenu";
import { fieldClass } from "../SettingRow";
import { ToolInputs } from "./ToolInputs";

type Policies = Record<string, ConnectorToolPolicy>;
type GroupProps = {
  server: string;
  tools: ConnectorTool[];
  pending: boolean;
  update: (policies: Policies) => void;
};

function PolicyMenu({ name, tools, pending, update }: Omit<GroupProps, "server"> & { name: string }) {
  const shared = tools.every((t) => t.policy === tools[0].policy) ? tools[0].policy : "mixed";
  const icons = { allow: CheckCircleIcon, ask: HandIcon, block: BanIcon };
  return (
    <SelectMenu<ConnectorToolPolicy | "mixed">
      ariaLabel={cx("permission", { name })}
      disabled={pending}
      value={shared}
      variant="plain"
      placeholder={cx("mixed")}
      options={(["allow", "ask", "block"] as const).map((value) => {
        const Icon = icons[value];
        return { value, label: <span className="flex items-center gap-2"><Icon className="h-4 w-4" />{cx(value)}</span> };
      })}
      onChange={(value) => {
        if (value !== "mixed") update(Object.fromEntries(tools.map((t) => [t.name, value])));
      }}
    />
  );
}

function ToolRow({ server, tool, pending, update }: Omit<GroupProps, "tools"> & { tool: ConnectorTool }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <div className="flex flex-wrap items-center justify-end gap-x-1 py-2">
        <button
          type="button"
          aria-expanded={open}
          aria-label={tool.title}
          className="grid w-full min-w-0 items-start gap-1 py-1 text-left text-sm @md:flex-1 @md:grid-cols-[minmax(0,45%)_minmax(0,1fr)] @md:gap-4"
          onClick={() => setOpen(!open)}
        >
          <span className={open ? "[overflow-wrap:anywhere]" : "truncate"}>{tool.title}</span>
          {!open && tool.description !== tool.title && (
            <span className="line-clamp-2 text-[var(--muted)] [overflow-wrap:anywhere]">{tool.description}</span>
          )}
        </button>
        <PolicyMenu name={tool.title} tools={[tool]} pending={pending} update={update} />
        <button
          type="button"
          aria-label={tool.name}
          aria-expanded={open}
          className="rounded-md p-1 text-[var(--muted)] hover:text-[var(--fg)]"
          onClick={() => setOpen(!open)}
        >
          <ChevronDownIcon className={`h-4 w-4 ${open ? "rotate-180" : ""}`} />
        </button>
      </div>
      {open && <ToolInputs server={server} name={tool.name} />}
    </div>
  );
}

function ToolGroup({ title, filtered, ...props }: GroupProps & { title: string; filtered: boolean }) {
  const [open, setOpen] = useState(true);
  const { tools, server, update, pending } = props;
  if (!tools.length) return null;
  const scope = filtered ? cx("applies", { count: tools.length }) : "";
  return (
    <section>
      <div className="flex flex-wrap items-center justify-end gap-2 py-2">
        <button type="button" aria-expanded={open} className="mr-auto flex items-center gap-2 text-left text-[15px] font-medium" onClick={() => setOpen(!open)}>
          {title} <span className="text-sm text-[var(--muted)]">{tools.length}</span>
          <ChevronDownIcon className={`h-4 w-4 text-[var(--muted)] ${open ? "" : "-rotate-90"}`} />
        </button>
        {scope && <span className="text-xs text-[var(--muted)]">{scope}</span>}
        <PolicyMenu name={scope ? `${title} · ${scope}` : title} tools={tools} pending={pending} update={update} />
      </div>
      {open && (
        <div className="divide-y divide-[var(--border)] rounded-2xl bg-[var(--card-bg)] px-4">
          {tools.map((tool) => <ToolRow key={tool.name} server={server} tool={tool} pending={pending} update={update} />)}
        </div>
      )}
    </section>
  );
}

export function ToolPolicies({ server, tools, onChange }: Pick<GroupProps, "tools" | "server"> & { onChange: (policies: Policies) => Promise<void> }) {
  const [query, setQuery] = useState("");
  const [saving, setSaving] = useState<"pending" | "failed" | null>(null);
  const filter = query.trim().toLowerCase();
  const matches = tools.filter((t) => [t.name, t.title, t.description].some((s) => s.toLowerCase().includes(filter)));
  const update = async (policies: Policies) => {
    setSaving("pending");
    try {
      await onChange(policies);
      setSaving(null);
    } catch {
      setSaving("failed");
    }
  };
  const props = { server, filtered: !!filter, pending: saving === "pending", update };
  return (
    <section className="@container flex min-w-0 flex-col gap-3">
      <div>
        <h3 className="text-[15px] font-semibold">{cx("permissions")}</h3>
        <p className="mt-1 text-sm text-[var(--muted)]">{cx("permissionHint")}</p>
      </div>
      <label className="relative">
        <SearchIcon className="absolute left-3 top-2.5 h-4 w-4 text-[var(--muted)]" />
        <input type="search" className={`${fieldClass} w-full pl-9`} aria-label={cx("searchTools")} placeholder={cx("searchTools")} value={query} onChange={(e) => setQuery(e.target.value)} />
      </label>
      {saving === "failed" && <p role="alert" className="text-sm text-[var(--danger)]">{cx("permissionFailed")}</p>}
      {!matches.length && <p className="text-sm text-[var(--muted)]">{cx("noTools")}</p>}
      <ToolGroup {...props} title={cx("read")} tools={matches.filter((t) => t.read_only)} />
      <ToolGroup {...props} title={cx("write")} tools={matches.filter((t) => !t.read_only)} />
    </section>
  );
}
