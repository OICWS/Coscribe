import { sk } from "../../../lib/skillsCopy";
import type { SkillPlugin } from "../../../types/plugins";
import { CheckIcon, PlusIcon } from "../../icons";
import { hasConnector, isInstalled } from "./helpers";
import { SkillBadge } from "./badges";
import { addIconClass, MarketCard } from "./MarketCard";

export function PluginCard({ plugin, onOpen }: { plugin: SkillPlugin; onOpen: () => void }) {
  const supported = !plugin.status && (plugin.skills.length > 0 || hasConnector(plugin));
  const kinds = new Set(plugin.components?.filter((item) => item.kind !== "skill").map((item) => sk(`kind_${item.kind}`)));
  if (plugin.skills.length) kinds.add(sk("skills"));
  const unavailable = plugin.status === "pending" ? sk("unsupported_pending") : sk("notSupported");
  const summary = supported ? [...kinds].join(" + ") || sk("connector") : unavailable;
  const action = isInstalled(plugin) ? (
    <CheckIcon aria-label={sk("added")} className="pointer-events-none absolute right-3 top-6 size-4 text-[var(--muted)]" />
  ) : supported && (
    <span className={`${addIconClass} pointer-events-none`}><PlusIcon className="size-4" /></span>
  );
  return (
    <MarketCard cardKey={`package:${plugin.id}`} icon={<SkillBadge />} title={plugin.title} description={plugin.description}
      metadata={[summary, plugin.repo || plugin.author].filter(Boolean).join(" · ")}
      extra={<>
        {plugin.status && plugin.status !== "pending" && <span className="block text-sm text-[var(--muted)] [overflow-wrap:anywhere]">{sk(`unsupported_${plugin.status}`)}</span>}
        {plugin.update_available && <span className="text-xs text-[var(--accent)]">{sk("updateAvailable")}</span>}
      </>} action={action} onOpen={onOpen} />
  );
}
