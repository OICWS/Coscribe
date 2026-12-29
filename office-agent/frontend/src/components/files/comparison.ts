import { closeTab, openTab, sameRef, type FileRef, type Tabs } from "../../lib/workspaceFiles";

/** A split changes what is visible, not the order of the file tabs. A missing
 * second file leaves the first preview intact until a distinct file is picked. */
export type FileTabs = Tabs & { pair?: [FileRef, FileRef | null] };

export function toggleComparison({ open, active, pair }: FileTabs): FileTabs {
  if (!active || pair) return { open, active };
  const index = open.findIndex((tab) => sameRef(tab.ref, active));
  return {
    open, active,
    pair: index > 0 ? [open[index - 1].ref, active] : [active, open[1]?.ref ?? null],
  };
}

export function openFile(tabs: FileTabs, file: FileRef, keep = false): FileTabs {
  const { pair } = tabs;
  if (!pair) return openTab(tabs, file, keep);
  const [first, second] = pair;
  if (sameRef(first, file) || sameRef(second, file)) {
    const next = openTab(tabs, file, keep);
    return { ...next, pair: sameRef(first, file) ? [next.active, second] : [first, next.active] };
  }
  const replaceFirst = second && sameRef(first, tabs.active);
  // An ordinary preview click can replace an unpinned tab. Protect the
  // opposite pane, even when starting with just one temporary preview.
  const other = replaceFirst ? second : first;
  const protect = !keep && !tabs.open.some((tab) => sameRef(tab.ref, file) || (tab.kept && sameRef(tab.ref, other)));
  const next = openTab(protect ? openTab(tabs, other, true) : tabs, file, keep);
  return { ...next, pair: replaceFirst ? [next.active, second] : [first, next.active] };
}

export function closeFile(tabs: FileTabs, file: FileRef): FileTabs {
  const next = closeTab(tabs, file);
  const { pair } = tabs;
  if (!pair) return next;
  if (sameRef(pair[0], file)) return { ...next, active: pair[1] };
  if (sameRef(pair[1], file)) return { ...next, active: pair[0] };
  return { ...next, pair };
}
