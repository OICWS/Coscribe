import { copy } from "./copy";
import { useEffect, useRef, useState } from "react";
import { styleChanges, treeRows, type ElementChange, type InspectedElement, type InspectedNode } from "../../lib/boardInspector";
import { CloseIcon, RedoIcon, UndoIcon } from "../icons";
import { useDockPanel } from "../dock";
import { ElementProperties } from "./ElementProperties";

type Tab = "properties" | "code";

const OWN = "style attribute";

/** The element's own style, typed as CSS: written into its style attribute when the field is left
 * or Ctrl+Enter is pressed. A rule of a style sheet can style many elements, so it only reads. */
function OwnStyle({ element, onEdit }: { element: InspectedElement; onEdit: (change: ElementChange) => void }) {
  const own = element.rules.find((rule) => rule.selector === OWN)?.declarations ?? [];
  const text = own.map(([name, value]) => `${name}: ${value};`).join("\n");
  const [draft, setDraft] = useState(text);
  const commit = () => {
    const style = styleChanges(own, draft);
    if (Object.keys(style).length) onEdit({ style });
  };
  return (
    <div>
      <div className="text-[var(--muted)]">{copy("thisElement")}</div>
      <textarea
        aria-label={copy("thisElementsStyle")}
        value={draft}
        placeholder="color: var(--brand);"
        rows={Math.max(3, own.length + 1)}
        spellCheck={false}
        className="mt-1 w-full resize-y rounded-md border border-[var(--border)] bg-transparent px-2 py-1.5 font-mono text-[12px] focus:border-[var(--accent)] focus:outline-none"
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) e.currentTarget.blur();
          if (e.key === "Escape") setDraft(text);
        }}
      />
    </div>
  );
}

function Code({ element, onEdit }: { element: InspectedElement; onEdit: (change: ElementChange) => void }) {
  const sheets = element.rules.filter((rule) => rule.selector !== OWN);
  return (
    // Keyed by the element and its own style, so the field shows the page again after a save.
    <div key={`${element.path}|${JSON.stringify(element.rules.find((rule) => rule.selector === OWN))}`} className="space-y-3 px-3 py-2 font-mono text-[12px] leading-relaxed">
      <OwnStyle element={element} onEdit={onEdit} />
      {sheets.length === 0 && <p className="font-sans text-[13px] text-[var(--muted)]">{copy("noStyleRuleMatchesThisElement")}</p>}
      {sheets.map((rule, i) => (
        <div key={i}>
          <div className="text-[var(--muted)]">{rule.selector}</div>
          {rule.declarations.map(([name, value]) => (
            <div key={name} className="pl-3">
              {name}: {value};
            </div>
          ))}
        </div>
      ))}
      {element.inherited.map((group) => (
        <div key={group.from}>
          <div className="font-sans text-[13px] text-[var(--muted)]">{copy("inheritedFrom", { tag: group.from })}</div>
          {group.props.map(([name, value]) => (
            <div key={name} className="pl-3">
              {name}: {value};
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

function Tree({ tree, selected, onSelect }: { tree: InspectedNode; selected: string | null; onSelect: (path: string) => void }) {
  const list = useRef<HTMLDivElement>(null);
  // A block body: scrollIntoView returns a promise in newer browsers, and React would call it as the cleanup.
  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [selected]);
  return (
    <div ref={list} role="tree" aria-label={copy("elements")} className="max-h-[40%] shrink-0 overflow-auto border-b border-[var(--border)] py-1">
      {treeRows(tree).map(({ node, depth }) => (
        <button
          key={node.path}
          type="button"
          role="treeitem"
          aria-selected={node.path === selected}
          className={`flex w-full items-center gap-1.5 py-1 pr-2 text-left text-[13px] ${node.path === selected ? "bg-[var(--card-bg)] font-medium" : "hover:bg-[var(--card-bg)]"}`}
          style={{ paddingLeft: 10 + depth * 14 }}
          onClick={() => onSelect(node.path)}
        >
          <span className="shrink-0">{node.path === "" ? copy("page") : node.kind}</span>
          {node.text && <span className="min-w-0 truncate text-[var(--muted)]">“{node.text}”</span>}
        </button>
      ))}
    </div>
  );
}

// Ctrl+Z (and Ctrl+Shift+Z or Ctrl+Y) in a field undoes typing there; elsewhere it steps through
// the panel's edits to the page.
function useStepKeys(canUndo: boolean, onUndo: () => void, canRedo: boolean, onRedo: () => void) {
  const { hidden } = useDockPanel();
  useEffect(() => {
    if (hidden || (!canUndo && !canRedo)) return;
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      if (e.target instanceof HTMLElement && e.target.closest("input, textarea, [contenteditable]")) return;
      const key = e.key.toLowerCase();
      const redo = key === "y" || (key === "z" && e.shiftKey);
      if (redo ? !canRedo : key !== "z" || !canUndo) return;
      e.preventDefault();
      if (redo) onRedo();
      else onUndo();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [hidden, canUndo, onUndo, canRedo, onRedo]);
}

function StepButton({ label, title, enabled, onClick, icon: Icon }: { label: string; title: string; enabled: boolean; onClick: () => void; icon: typeof UndoIcon }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={title}
      disabled={!enabled}
      className="rounded-md p-1 text-[var(--muted)] hover:bg-[var(--card-bg)] disabled:opacity-40 disabled:hover:bg-transparent"
      onClick={onClick}
    >
      <Icon className="h-4 w-4" />
    </button>
  );
}

/** Beside the canvas: the selected artboard's elements as a tree, and for the element picked
 * there or on the board, what it measures and the style that makes it so, which the Properties tab
 * also edits. */
export function BoardInspector({
  boardTitle,
  tree,
  element,
  problem,
  onSelect,
  onEdit,
  canUndo,
  onUndo,
  canRedo,
  onRedo,
  onClose,
}: {
  boardTitle: string | null;
  tree: InspectedNode | null;
  element: InspectedElement | null;
  problem: string | null;
  onSelect: (path: string) => void;
  onEdit: (change: ElementChange) => void;
  canUndo: boolean;
  onUndo: () => void;
  canRedo: boolean;
  onRedo: () => void;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<Tab>("properties");
  useStepKeys(canUndo, onUndo, canRedo, onRedo);
  const tabButton = (id: Tab, label: string) => (
    <button
      type="button"
      role="tab"
      aria-selected={tab === id}
      className={`h-7 rounded-md px-2.5 text-[13px] ${tab === id ? "bg-[var(--card-bg)] font-medium" : "text-[var(--muted)] hover:text-[var(--text)]"}`}
      onClick={() => setTab(id)}
    >
      {label}
    </button>
  );
  return (
    <aside aria-label={copy("properties")} className="flex w-80 shrink-0 flex-col border-l border-[var(--border)] bg-[var(--panel-bg)]">
      <div className="flex h-11 shrink-0 items-center gap-1 border-b border-[var(--border)] px-2" role="tablist">
        {tabButton("properties", copy("properties"))}
        {tabButton("code", copy("code"))}
        <div className="flex-1" />
        <StepButton label={copy("undo")} title={copy("undoTheLastEditCtrlZ")} enabled={canUndo} onClick={onUndo} icon={UndoIcon} />
        <StepButton label={copy("redo")} title={copy("redoCtrlShiftZ")} enabled={canRedo} onClick={onRedo} icon={RedoIcon} />
        <button type="button" aria-label={copy("closeProperties")} className="rounded-md p-1 text-[var(--muted)] hover:bg-[var(--card-bg)]" onClick={onClose}>
          <CloseIcon className="h-4 w-4" />
        </button>
      </div>
      {!boardTitle ? (
        <p className="p-3 text-[13px] text-[var(--muted)]">{copy("selectAnArtboardToSeeItsElements")}</p>
      ) : (
        <>
          {tree ? <Tree tree={tree} selected={element?.path ?? null} onSelect={onSelect} /> : <p className="p-3 text-[13px] text-[var(--muted)]">{copy("reading")} {boardTitle}…</p>}
          <div className="min-h-0 flex-1 overflow-auto">
            {!element ? (
              <p className="p-3 text-[13px] text-[var(--muted)]">{copy("clickAnElementOnTheArtboardOr")}</p>
            ) : (
              <>
                <div className="truncate px-3 pt-2 font-mono text-[12px] text-[var(--muted)]">
                  &lt;{element.label}&gt;{element.text && <span className="font-sans"> “{element.text}”</span>}
                </div>
                {tab === "properties" ? <ElementProperties element={element} problem={problem} onEdit={onEdit} /> : <Code element={element} onEdit={onEdit} />}
              </>
            )}
          </div>
        </>
      )}
    </aside>
  );
}
