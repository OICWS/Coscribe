import { resultsText } from "../../lib/resultsCopy";
import { useState } from "react";
import { inputClass } from "../../lib/formStyles";
import { getTaskOverview, setTaskOverview } from "../../lib/rest";
import { useServerDraft } from "../../lib/serverDraft";

/** The one sentence a task's simple view opens with. The server writes it once per saved version
 * (so the first look at a new version waits a moment) and keeps one the person wrote. */
export function TaskOverviewLine({ triggerId, version }: { triggerId: string; version: number }) {
  const overview = useServerDraft(
    `task-overview:${triggerId}`,
    {
      read: async () => (await getTaskOverview(triggerId)).text ?? "",
      write: async (text) => (await setTaskOverview(triggerId, text)).text ?? "",
    },
    version,
  );
  // Opens on a text that did not reach the server the last time this page was shown.
  const [editing, setEditing] = useState(overview.saved !== null && overview.text !== overview.saved);
  const saving = overview.status === "saving";

  if (editing)
    return (
      <form
        className="flex items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void overview.save().then((stored) => stored && setEditing(false));
        }}
      >
        <input
          aria-label={resultsText("whatThisTaskDoes")}
          autoFocus
          maxLength={300}
          className={`${inputClass} min-w-0 flex-1`}
          value={overview.text}
          placeholder={resultsText("emptyCoscribeWritesOne")}
          onChange={(e) => overview.edit(e.target.value)}
        />
        {overview.status === "error" && (
          <span role="alert" className="text-[13px] text-[var(--danger)]">
            {resultsText("descriptionNotSaved")}
          </span>
        )}
        <button type="submit" disabled={saving} className="text-[13px] font-medium hover:underline disabled:opacity-50">
          {saving ? resultsText("saving") : resultsText("save")}
        </button>
        <button
          type="button"
          disabled={saving}
          className="text-[13px] text-[var(--muted)] hover:underline disabled:opacity-50"
          onClick={() => {
            overview.revert();
            setEditing(false);
          }}
        >
          {resultsText("cancel")}
        </button>
      </form>
    );
  if (overview.status === "unread")
    return (
      <p className="text-[15px] text-[var(--muted)]" data-testid="task-overview">
        {resultsText("descriptionNotLoaded")}{" "}
        <button type="button" className="text-[13px] hover:text-[var(--fg)] hover:underline" onClick={() => void overview.retry()}>
          {resultsText("tryAgain")}
        </button>
      </p>
    );
  if (!overview.ready || overview.reading)
    return (
      <p className="animate-pulse text-[15px] text-[var(--muted)]" data-testid="task-overview">
        {resultsText("describingWhatThisTaskDoes")}
      </p>
    );
  return (
    <p className="text-[15px] leading-relaxed" data-testid="task-overview">
      {overview.text || <span className="text-[var(--muted)]">{resultsText("noDescriptionYet")}</span>}{" "}
      <button
        type="button"
        aria-label={resultsText("editWhatTheTaskSaysIt")}
        className="text-[13px] text-[var(--muted)] hover:text-[var(--fg)] hover:underline"
        onClick={() => setEditing(true)}
      >
        {overview.text ? resultsText("change") : resultsText("writeOne")}
      </button>
    </p>
  );
}
