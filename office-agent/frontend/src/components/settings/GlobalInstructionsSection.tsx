import type { SaveStatus } from "./SettingsModal";
import { formatNumber, t } from "../../lib/i18n";
import { useEffect, useRef, useState } from "react";
import { getMemory, updateMemory } from "../../lib/rest";
import { SettingRow, fieldClass, secondaryButtonClass } from "./SettingRow";

/** They go into every conversation's instructions, so they are kept short. */
const LIMIT = 2000;

type EditorProps = { active: boolean; onStatus: (status: SaveStatus) => void };

// Settings unmounts when closed. A newly opened editor must read *after* the previous
// editor's confirmed writes, including a Done queued behind a slow autosave response.
let pendingWrite: Promise<string | null> | null = null;

function waitForWrites(write: Promise<string | null>) {
  pendingWrite = write;
  void write.then(() => { if (pendingWrite === write) pendingWrite = null; });
}

function useInstructionsEditor({ active, onStatus }: EditorProps) {
  const [confirmed, setConfirmed] = useState<string | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const target = useRef<string | null>(null);
  const latestDraft = useRef("");
  const writes = useRef<Promise<string | null>>(Promise.resolve(null));
  const timer = useRef<number | undefined>(undefined);
  const over = draft.length > LIMIT;

  useEffect(() => {
    if (!active || confirmed !== null) return;
    let current = true;
    const read = pendingWrite ? pendingWrite.then(() => current ? getMemory() : null) : getMemory();
    read.then((memory) => {
      if (!current || !memory) return;
      const { content } = memory;
      target.current = latestDraft.current = content;
      writes.current = Promise.resolve(content);
      setDraft(content);
      setConfirmed(content);
      setLoadError(false);
    }, () => { if (current) setLoadError(true); });
    return () => { current = false; };
  }, [active, attempt, confirmed]);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  // Autosave and Done share one writer. Keep only the latest queued value; a response
  // acknowledges its own text but never replaces text already changed in the editor.
  function save(value: string, done: boolean) {
    if (confirmed === null || value === target.current || value.length > LIMIT) return;
    target.current = value;
    writes.current = writes.current.then(async (previous) => {
      if (value !== target.current || value === previous) return previous;
      try {
        await updateMemory(value);
        setConfirmed(value);
        if (value === latestDraft.current) onStatus({ text: "saved", error: false });
        return value;
      } catch {
        if (value !== target.current) return null;
        target.current = null; // The same text may be retried.
        if (value === latestDraft.current)
          onStatus({ text: done ? "instructionsError" : "instructionsRetry", error: true });
        return null;
      }
    });
    waitForWrites(writes.current);
  }

  function edit(value: string) {
    latestDraft.current = value;
    setDraft(value);
    window.clearTimeout(timer.current);
    if (value.length <= LIMIT) timer.current = window.setTimeout(() => save(value, false), 700);
  }

  function toggle() {
    if (loadError) {
      setLoadError(false);
      setAttempt((n) => n + 1);
      return;
    }
    if (confirmed === null) return;
    if (editing) {
      window.clearTimeout(timer.current);
      save(draft, true);
    }
    setEditing(!editing);
  }
  // Existing over-limit instructions may be opened and closed unchanged.
  const unsavable = over && draft !== confirmed;

  return { draft, editing, edit, toggle, over, unsavable, loadError, loading: confirmed === null && !loadError };
}

/** Direct editor for MEMORY.md's content, the preferences injected into
 * every conversation's instructions. Saved as you type, once typing
 * pauses, like the rest of Settings; the Settings window shows the result
 * in its own corner. Text already over the limit stays as it is until the
 * person shortens it: nothing over the limit is saved, and nothing is cut. */
export function GlobalInstructionsSection(props: EditorProps) {
  const { draft, editing, edit, toggle, over, unsavable, loadError, loading } = useInstructionsEditor(props);
  return (
    <div className="flex flex-col">
      <SettingRow
        label={t("instructions")}
        description={t("globalInfo")}
        control={
          <button
            type="button"
            className={secondaryButtonClass}
            disabled={loading || (editing && unsavable)}
            title={editing && unsavable ? t("limitTitle", { limit: formatNumber(LIMIT) }) : undefined}
            onClick={toggle}
          >
            {t(loadError ? "retryInstructions" : editing ? "done" : "edit")}
          </button>
        }
      />
      {editing && (
        <div className="flex flex-col gap-2 pb-2">
          <textarea
            aria-label={t("instructions")}
            className={`${fieldClass} h-auto min-h-36 w-full resize-y py-2.5 leading-relaxed`}
            value={draft}
            placeholder={t("exampleInstructions")}
            onChange={(e) => edit(e.target.value)}
            autoFocus
          />
          <div aria-live="polite" className={`flex justify-end gap-3 text-[13px] tabular-nums ${over ? "text-[var(--danger)]" : "text-[var(--muted)]"}`}>
            {over && <span className="mr-auto">{t("limitMessage", { limit: formatNumber(LIMIT) })}</span>}
            <span>
              {formatNumber(draft.length)} / {formatNumber(LIMIT)}
            </span>
          </div>
        </div>
      )}
      {loadError && <p role="alert" className="pb-2 text-[13px] text-[var(--danger)]">{t("loadInstructions")}</p>}
    </div>
  );
}
