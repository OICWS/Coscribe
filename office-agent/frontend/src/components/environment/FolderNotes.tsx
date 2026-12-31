import { useState } from "react";
import { primaryButton } from "../../lib/formStyles";
import { panelsText } from "../../lib/taskPanelsCopy";
import type { WorkspaceNotes } from "../../types/session";
import { ruleSentence } from "./folderRules";

function listed(names: string[]): string {
  return names.join(panelsText("separator"));
}

/** A waiting folder brings its unused skills too; one in use names only what it gives. */
function notesParts(notes: WorkspaceNotes): string[] {
  const skills = notes.skills.length + (notes.trusted ? 0 : notes.skills_left_out.length);
  return [
    notes.notes && panelsText("notes"),
    skills > 0 && panelsText("skill", { count: skills }),
    notes.settings && panelsText("settings"),
    notes.connectors.length > 0 && panelsText("connector", { count: notes.connectors.length }),
  ].filter((part): part is string => Boolean(part));
}

function notesSummary(notes: WorkspaceNotes): string {
  const parts = notesParts(notes);
  return parts.length > 1 ? panelsText("and", { v1: listed(parts.slice(0, -1)), v2: parts[parts.length - 1] }) : (parts[0] ?? panelsText("settings"));
}

interface DetailItem {
  key: string;
  text: string;
  title?: string;
  code: boolean;
}

function ruleItems(rules: string[]): DetailItem[] {
  return rules.map((rule) => {
    const sentence = ruleSentence(rule);
    return { key: rule, text: sentence ?? rule, title: sentence ? rule : undefined, code: sentence === null };
  });
}

/** What accepting would end and what it would let the folder do, in words, named before the person
 * says yes; the rule as written is on hover for whoever checks it. */
function NotesDetail({ notes }: { notes: WorkspaceNotes }) {
  const plain = (names: string[]) => names.map((name) => ({ key: name, text: name, code: false }));
  const groups: [string, DetailItem[]][] = [
    [panelsText("endingNeverRuns"), ruleItems(notes.rules_ending.deny)],
    [panelsText("endingAsksFirst"), ruleItems(notes.rules_ending.ask)],
    [panelsText("skills"), plain(notes.skills)],
    [panelsText("connectors"), plain(notes.connectors)],
    [panelsText("runsWithoutAsking"), ruleItems(notes.rules.allow)],
    [panelsText("alwaysAsksFirst"), ruleItems(notes.rules.ask)],
    [panelsText("neverRuns"), ruleItems(notes.rules.deny)],
    [
      panelsText("variablesForScripts"),
      Object.entries(notes.variables).map(([name, value]) => ({ key: name, text: name, title: value, code: true })),
    ],
  ];
  const shown = groups.filter(([, items]) => items.length > 0);
  if (shown.length === 0) return null;
  return (
    <dl className="mt-3 flex flex-col gap-2.5">
      {shown.map(([label, items]) => (
        <div key={label}>
          <dt className="mb-1 text-[11px] font-medium uppercase tracking-wider text-[var(--muted)]">{label}</dt>
          <dd className="flex flex-wrap gap-1">
            {items.map((item) => (
              <span
                key={item.key}
                title={item.title}
                className={`break-all rounded bg-[var(--card-bg)] px-1.5 py-0.5 ${item.code ? "font-mono text-[11.5px]" : "text-xs"}`}
              >
                {item.text}
              </span>
            ))}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** A folder's `.coscribe` notes and skills are instructions from whoever can write the folder, so
 * they wait for the person's "Use them" before a conversation reads them. `onAccept` gets the
 * revision on screen and answers false when the folder holds something else by now. */
export function FolderNotes({ notes, onAccept }: { notes: WorkspaceNotes; onAccept: (revision: string) => Promise<boolean> }) {
  const [state, setState] = useState<"idle" | "busy" | "failed" | "changed">("idle");
  const leftOut = notes.skills_left_out.length > 0 && (
    <p className="mt-1 text-xs text-[var(--muted)]">{panelsText("skillsLeftOut", { v1: listed(notes.skills_left_out) })}</p>
  );
  const title = notes.skills.length ? panelsText("skills83", { v1: listed(notes.skills) }) : undefined;
  if (notes.trusted) {
    return (
      <>
        {(!leftOut || notesParts(notes).length > 0) && (
          <p className="mt-1 text-xs text-[var(--muted)]" title={title}>
            {panelsText("usesFromCoscribe", { v1: notesSummary(notes) })}
          </p>
        )}
        {leftOut}
      </>
    );
  }
  const removed = notes.rules_changed && notesParts(notes).length === 0;
  const accept = () => {
    setState("busy");
    onAccept(notes.revision)
      .then((accepted) => setState(accepted ? "idle" : "changed"))
      .catch(() => setState("failed"));
  };
  return (
    <div className="mt-2 rounded-lg border border-[var(--border-hover)] bg-[var(--bg)] p-3 text-xs" title={title}>
      <p className="text-[13px] font-medium">
        {removed ? panelsText("folderSettingsRemoved") : panelsText("thisFolderBringsItsOwn", { v1: notesSummary(notes) })}
      </p>
      <p className="mt-0.5 text-[var(--muted)]">
        {panelsText(notes.rules_changed ? "folderRulesChanged" : "whoeverCanChangeTheFolderWrote")}
      </p>
      {state === "changed" && <p role="alert" className="mt-2 text-[var(--danger)]">{panelsText("folderChangedSinceShown")}</p>}
      <NotesDetail notes={notes} />
      {leftOut}
      <div className="mt-3 flex items-center gap-2">
        <button type="button" disabled={state === "busy"} className={primaryButton} onClick={accept}>
          {panelsText(notes.rules_changed ? "confirmRules" : "useThem")}
        </button>
        {state === "failed" && <span className="text-[var(--danger)]">{panelsText("couldnTSaveThat")}</span>}
      </div>
    </div>
  );
}
