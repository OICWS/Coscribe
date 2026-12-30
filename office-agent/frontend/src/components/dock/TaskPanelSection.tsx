import { panelsText } from "../../lib/taskPanelsCopy";
import { useId, useState, type ReactNode } from "react";
import { readStored, writeStored } from "../../lib/storage";
import { useDockPanel } from "./dockContext";
import { ChevronDownIcon } from "../icons";

const TITLES = { progress: "Progress", outputs: "Outputs", context: "Context" };
type SectionId = keyof typeof TITLES;
const COLLAPSED_KEY = "coscribe.taskPanel.collapsed";

function readCollapsed() {
  return new Set(readStored(COLLAPSED_KEY)?.split(",").filter(Boolean));
}

function summary(id: SectionId, count: number, done?: number) {
  if (id === "progress") return count ? `${done} of ${count} done` : "0 steps";
  const noun = id === "outputs" ? "file" : "item";
  return `${count} ${noun}${count === 1 ? "" : "s"}`;
}

export function TaskPanelSection({ id, count, done, children }: {
  id: SectionId;
  count?: number;
  done?: number;
  children: ReactNode;
}) {
  const { tabbed } = useDockPanel();
  const description = useId();
  const [flexibleOpen, setFlexibleOpen] = useState(() => !readCollapsed().has(id));
  // Only untouched sections follow the arrival of data. A manual choice in
  // this conversation should not rewrite the person's flexible layout.
  const [choice, choose] = useState<boolean>();
  const open = tabbed ? count !== undefined && (choice ?? count > 0) : flexibleOpen;
  const toggle = () => {
    if (tabbed) return choose(!open);
    const collapsed = readCollapsed();
    if (open) collapsed.add(id);
    else collapsed.delete(id);
    writeStored(COLLAPSED_KEY, [...collapsed].join(","));
    setFlexibleOpen(!open);
  };
  const label = panelsText(id);
  return (
    <section className={`border-t border-[var(--border)] px-4 ${tabbed ? "" : id === "context" ? "pb-4 pt-3" : "py-3"}`}>
      <button
        type="button"
        aria-expanded={open}
        aria-label={tabbed ? label : undefined}
        aria-describedby={tabbed && count !== undefined ? description : undefined}
        disabled={tabbed && count === undefined}
        onClick={toggle}
        className={`flex items-center gap-1.5 rounded text-sm font-medium ${tabbed ? "w-full py-2.5 text-left hover:text-[var(--accent-ink)]" : ""}`}
      >
        {label}
        {tabbed ? (
          <span id={description} className="ml-auto text-xs font-normal tabular-nums text-[var(--muted)]">
            {count !== undefined && summary(id, count, done)}
          </span>
        ) : id === "outputs" && !!count && <span className="text-xs font-normal tabular-nums text-[var(--muted)]">{count}</span>}
        <ChevronDownIcon className={`h-3.5 w-3.5 shrink-0 text-[var(--muted)] transition-transform motion-reduce:transition-none ${open ? "" : "-rotate-90"}`} />
      </button>
      {open && <div className={tabbed ? "pb-3" : "mt-3"}>{children}</div>}
    </section>
  );
}
