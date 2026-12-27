import { useEffect, useRef, useState } from "react";
import { getTaskNotes, patchScheduledTask, saveTaskNotes } from "../lib/rest";
import { taskText } from "../lib/scheduleCopy";
import { useServerDraft } from "../lib/serverDraft";
import type { ScheduledTask, TaskNotesResult } from "../types/settings";
import { ToggleSwitch } from "./ToggleSwitch";

// Mirrors tools/bookkeeping/scheduled_tasks.py's MAX_NOTES_CHARS.
const MAX_NOTES_CHARS = 4000;

function notesOf(result: TaskNotesResult): string {
  if ("error" in result) throw new Error(result.error);
  return result.notes;
}

/** The task's memory across runs: shown to every run at its start and rewritten by the run itself,
 * but also the person's to read and correct. Saved when the box is left: it is a scratchpad, not a
 * form. */
export function TaskNotesSection({ task, onChanged }: { task: ScheduledTask; onChanged: () => void }) {
  const [focused, setFocused] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  // Read again after every run: the run itself rewrites the notes.
  const lastRunFinishedAt = task.runs[task.runs.length - 1]?.finished_at ?? null;
  const notes = useServerDraft(
    `task-notes:${task.trigger_id}`,
    {
      read: async () => notesOf(await getTaskNotes(task.trigger_id)),
      write: async (text) => notesOf(await saveTaskNotes(task.trigger_id, text)),
    },
    lastRunFinishedAt,
  );

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [notes.text]);

  const toggleNotes = async () => {
    await patchScheduledTask(task.trigger_id, { notes_enabled: !task.notes_enabled });
    onChanged();
  };

  return (
    <div>
      <div className="mb-1 flex items-center justify-between gap-3">
        <span className="text-sm text-[var(--muted)]">{taskText("notes")}</span>
        <label className="flex cursor-pointer items-center gap-2 text-xs text-[var(--muted)]">
          {taskText("rememberBetweenRuns")}
          <ToggleSwitch on={task.notes_enabled} onClick={toggleNotes} label={taskText("rememberBetweenRuns")} />
        </label>
      </div>
      <textarea
        ref={textareaRef}
        rows={2}
        value={notes.text}
        maxLength={MAX_NOTES_CHARS}
        disabled={!task.notes_enabled || !notes.ready}
        placeholder={task.notes_enabled ? taskText("eachRunWritesWhatTheNext") : taskText("runsStartWithoutNotes")}
        onFocus={() => setFocused(true)}
        onBlur={() => {
          setFocused(false);
          void notes.save();
        }}
        onChange={(e) => notes.edit(e.target.value)}
        className="-mx-2 block w-[calc(100%+1rem)] resize-none overflow-hidden rounded-md border border-transparent bg-transparent px-2 py-1.5 text-sm leading-relaxed outline-none transition-colors placeholder:text-[var(--muted)] hover:border-[var(--border)] focus:border-[var(--border-hover)] disabled:cursor-not-allowed disabled:opacity-50"
      />
      <div className="mt-1 min-h-4 text-xs text-[var(--muted)]" aria-live="polite">
        {notes.status === "saving" && taskText("saving")}
        {notes.status === "saved" && taskText("saved")}
        {notes.status === "idle" && focused && `${notes.text.length} / ${MAX_NOTES_CHARS}`}
        {(notes.status === "error" || notes.status === "unread") && (
          <span className="text-[var(--danger)]">
            {taskText(notes.status === "error" ? "notesNotSaved" : "notesNotLoaded")}{" "}
            <button type="button" className="underline" onClick={() => void (notes.status === "error" ? notes.save() : notes.retry())}>
              {taskText("tryAgain")}
            </button>
          </span>
        )}
      </div>
    </div>
  );
}
