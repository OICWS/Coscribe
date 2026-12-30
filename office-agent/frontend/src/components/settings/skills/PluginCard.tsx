import { sk } from "../../../lib/skillsCopy";
import type { SkillPlugin } from "../../../types/plugins";
import { CheckIcon, PlusIcon } from "../../icons";
import { hasConnector, isInstalled } from "./helpers";
import { SkillBadge } from "./badges";

export function PluginCard({ plugin, onOpen }: { plugin: SkillPlugin; onOpen: () => void }) {
  const supported = !plugin.status && (plugin.skills.length > 0 || hasConnector(plugin));
  const kinds = new Set(plugin.components?.map((item) => sk(`kind_${item.kind}`)));
  if (plugin.skills.length) kinds.add(sk("skills"));
  const summary = supported ? [...kinds].join(" + ") : sk("notSupported");
  return (
    <button type="button" className="group flex min-w-0 gap-3 border-b border-[var(--border)] py-4 text-left hover:rounded-lg hover:bg-[var(--card-bg)]"
      onClick={onOpen}>
      <SkillBadge />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[15px] font-medium">{plugin.title}</span>
        <span className="mt-0.5 block truncate text-sm text-[var(--muted)]">{plugin.description}</span>
        <span className={`mt-1 block text-[13px] text-[var(--muted)] ${plugin.status ? "[overflow-wrap:anywhere]" : "truncate"}`}>
          {plugin.status ? sk(`unsupported_${plugin.status}`) : summary} · {plugin.repo || plugin.author}
        </span>
        {plugin.update_available && <span className="text-xs text-[var(--accent)]">{sk("updateAvailable")}</span>}
      </span>
      {isInstalled(plugin) ? <CheckIcon className="h-4 w-4 shrink-0 text-[var(--muted)]" aria-label={sk("added")} />
        : supported && <PlusIcon className="h-5 w-5 shrink-0 opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100" />}
    </button>
  );
}
