import type { SaveStatus } from "./SettingsModal";
import { formatNumber, t } from "../../lib/i18n";
import { useEffect, useState } from "react";
import { getMemory, updateMemory } from "../../lib/rest";
import { SettingRow, fieldClass, secondaryButtonClass } from "./SettingRow";

/** They go into every conversation's instructions, so they are kept short. */
const LIMIT = 2000;

/** Direct editor for MEMORY.md's content, the preferences injected into
 * every conversation's instructions. Saved as you type, once typing
 * pauses, like the rest of Settings; the Settings window shows the result
 * in its own corner. Text already over the limit stays as it is until the
 * person shortens it: nothing over the limit is saved, and nothing is cut. */
export function GlobalInstructionsSection({ active, onStatus }: { active: boolean; onStatus: (status: SaveStatus) => void }) {
  const [content, setContent] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [loadError, setLoadError] = useState(false);
  const over = draft.length > LIMIT;

  useEffect(() => {
    if (!active || loaded) return;
    getMemory()
      .then((res) => setContent(res.content))
      .catch(() => setLoadError(true))
      .finally(() => setLoaded(true));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, loaded]);

  useEffect(() => {
    if (!editing || draft === content || draft.length > LIMIT) return;
    const timer = window.setTimeout(async () => {
      try {
        await updateMemory(draft);
        setContent(draft);
        onStatus({ text: "saved", error: false });
      } catch {
        onStatus({ text: "instructionsRetry", error: true });
      }
    }, 700);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editing, draft, content]);

  const startEditing = () => {
    setDraft(content);
    setEditing(true);
  };

  const stopEditing = () => {
    if (draft !== content && !over)
      void updateMemory(draft).then(
        () => {
          setContent(draft);
          onStatus({ text: "saved", error: false });
        },
        () => onStatus({ text: "instructionsError", error: true }),
      );
    setEditing(false);
  };
  // Closing an edit that is over the limit would drop it unsaved.
  const unsavable = over && draft !== content;

  return (
    <div className="flex flex-col">
      <SettingRow
        label={t("instructions")}
        description={t("globalInfo")}
        control={
          <button
            type="button"
            className={secondaryButtonClass}
            disabled={editing && unsavable}
            title={editing && unsavable ? t("limitTitle", { limit: formatNumber(LIMIT) }) : undefined}
            onClick={editing ? stopEditing : startEditing}
          >
            {t(editing ? "done" : "edit")}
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
            onChange={(e) => setDraft(e.target.value)}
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
      {loadError && <p className="pb-2 text-[13px] text-[var(--danger)]">{t("loadInstructions")}</p>}
    </div>
  );
}
