import { sk } from "../../../lib/skillsCopy";
import { cx } from "../../../lib/connectionsCopy";
import type { McpCatalogEntry, McpServerInfo } from "../../../types/settings";
import { CheckIcon, PlusIcon } from "../../icons";
import { ConnectorIcon } from "../ConnectorIcon";
import { addIconClass, MarketCard } from "../skills/MarketCard";
import { catalogNameConflict } from "./helpers";

export function DiscoverCard({ entry, info, needsSetup, pending, onOpen, onAdd }: {
  entry: McpCatalogEntry;
  info: McpServerInfo | null;
  needsSetup: boolean;
  pending: boolean;
  onOpen: () => void;
  onAdd: () => void;
}) {
  const title = entry.title ?? entry.name;
  const conflict = catalogNameConflict(entry, info);
  const setupBadge = needsSetup ? cx("needsSetup") : undefined;
  const action = info ? (
    <CheckIcon aria-label={cx("added")} className="pointer-events-none absolute right-3 top-6 size-4 text-[var(--muted)]" />
  ) : (
    <button type="button" data-plugin-secondary="" aria-label={cx("addNamed", { name: title })} disabled={pending} onClick={onAdd}
      className={`${addIconClass} hover:bg-[color-mix(in_srgb,var(--fg)_14%,var(--bg))] ${pending ? "running-wave-ring" : ""}`}>
      <PlusIcon className="h-4 w-4" />
    </button>
  );
  return (
    <MarketCard cardKey={`catalog:${entry.name}`} name={cx("open", { name: title })} title={title}
      icon={<ConnectorIcon name={entry.name} title={title} />} description={entry.description}
      metadata={[sk("connector"), entry.made_by && `${cx("by")} ${entry.made_by}`].filter(Boolean).join(" · ")}
      badge={conflict ? cx("nameInUse") : setupBadge}
      action={conflict ? null : action} onOpen={onOpen} />
  );
}
