import { useEffect, useState } from "react";
import { useServerDraft } from "../../lib/serverDraft";
import {
  archiveIndex, deleteFile, memoryFile, memoryView, MemoryConflict, NoSafeEntries, noteName, saveFile, savePreferences,
  type MemoryView, type NoteFile,
} from "./workspaceNotes";
import type { NoteDraft } from "./MemoryPages";

type ErrorKey = "unavailable" | "readFailed" | "writeFailed" | "changed" | "noEntries";
type GoalDraft = Pick<MemoryView, "goal" | "revision">;

function useMemoryView(thread: string, initialFile?: string) {
  const [view, setView] = useState<MemoryView | null>(null);
  const [file, setFile] = useState<NoteFile | null>(null);
  const [error, setError] = useState<ErrorKey | null>(null);
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    async function load() {
      const list = await memoryView(thread);
      if (!active) return;
      setView(list);
      if (!initialFile) return;
      setBusy(true);
      try {
        const selected = await memoryFile(thread, list.workspace, initialFile);
        if (active) setFile(selected);
      } catch {
        if (active) setError("readFailed");
      } finally {
        if (active) setBusy(false);
      }
    }
    load().catch(() => { if (active) setError("unavailable"); });
    return () => { active = false; };
  }, [thread, initialFile, attempt]);

  async function run(task: (current: MemoryView) => Promise<void>, failure: ErrorKey) {
    if (!view || busy) return false;
    setBusy(true);
    setError(null);
    try {
      await task(view);
      return true;
    } catch (reason) {
      setError(reason instanceof MemoryConflict ? "changed" : reason instanceof NoSafeEntries ? "noEntries" : failure);
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { view, file, error, busy, run, setView, setFile, setError,
    retry: () => { setError(null); setAttempt(attempt + 1); } };
}

// The server supplies the list and the opened file separately. Keep only pending edits here,
// including their original revisions: a later read must never authorize overwriting newer bytes.
function usePendingEdit<T>(key: string, write: (value: T) => Promise<boolean>) {
  const draft = useServerDraft(key, {
    read: async () => "",
    write: async text => {
      if (!await write(JSON.parse(text))) throw new Error("writeFailed");
      return "";
    },
  });
  return {
    value: draft.text ? JSON.parse(draft.text) as T : null,
    edit: (value: T) => draft.edit(JSON.stringify(value)),
    busy: !draft.ready || draft.status === "saving",
    save: draft.save,
    discard: draft.revert,
  };
}

export function useWorkspaceMemory(thread: string, initialFile?: string) {
  const { view, file, busy, error, run, setView, setFile, setError, retry } = useMemoryView(thread, initialFile);
  const [unedited, setUnedited] = useState<NoteDraft | null>(null);
  const goalEdit = usePendingEdit<GoalDraft>(`memory-goal:${view?.workspace}`, next =>
    run(async current => {
      try {
        setView(await savePreferences(thread, { ...current, revision: next.revision }, next.goal, current.auto));
      } catch (reason) {
        // Show what is stored now beside the text that was refused. The draft keeps its old
        // revision, so nothing is saved over the other change until the person says so.
        const latest = reason instanceof MemoryConflict && await memoryView(thread).catch(() => null);
        if (latest && latest.workspace === current.workspace) setView(latest);
        throw reason;
      }
    }, "writeFailed"));
  const noteEdit = usePendingEdit<NoteDraft>(`memory-note:${view?.workspace}`, publish);
  const goal = goalEdit.value?.goal ?? view?.goal ?? "";
  const goalConflict = !!view && !!goalEdit.value && goal !== view.goal && goalEdit.value.revision !== view.revision;
  const draft = noteEdit.value ?? unedited;

  function setGoal(text: string) {
    if (!view) return;
    if (text === view.goal) goalEdit.discard();
    else goalEdit.edit({ goal: text, revision: goalEdit.value?.revision ?? view.revision });
  }
  /** After the person has seen the stored goal: their text may now replace it. */
  function keepGoal() {
    if (!view) return;
    setError(null);
    goalEdit.edit({ goal, revision: view.revision });
  }
  function dropGoal() {
    setError(null);
    goalEdit.discard();
  }
  function save(auto: boolean) {
    if (goalEdit.value && goal !== view?.goal) return goalEdit.save();
    goalEdit.discard();
    return run(async current => {
      setView(await savePreferences(thread, current, goal, auto));
    }, "writeFailed");
  }
  function open(name: string) {
    return run(async current => setFile(await memoryFile(thread, current.workspace, name)), "readFailed");
  }
  function back() {
    setError(null);
    if (draft) {
      setUnedited(null);
      noteEdit.discard();
    } else setFile(null);
  }
  function edit(next: NoteDraft) {
    setError(null);
    const clean = next.revision === null ? !next.file && !next.text
      : next.revision === file?.revision && next.file === file.file && next.text === file.text;
    setUnedited(clean ? next : null);
    if (clean) noteEdit.discard();
    else noteEdit.edit(next);
  }
  function publish(next: NoteDraft) {
    return run(async current => {
      const name = next.revision === null ? noteName(next.file) : next.file;
      const saved = await saveFile(thread, current.workspace, name, next.text, next.revision);
      setFile(saved);
      setUnedited(null);
      await refresh(current);
    }, "writeFailed");
  }
  function write(next: NoteDraft) {
    return noteEdit.value ? noteEdit.save() : publish(next);
  }
  async function refresh(current: MemoryView) {
    // Refreshing the list must not change the revision used to save a pending goal.
    const fresh = await memoryView(thread).catch(() => null);
    if (fresh?.workspace === current.workspace) setView({ ...current, files: fresh.files });
    else setError("readFailed");
  }
  function remove(note: NoteFile) {
    return run(async current => {
      await deleteFile(thread, current.workspace, note);
      setFile(null);
      setView({ ...current, files: current.files.filter(row => row.file !== note.file) });
    }, "writeFailed");
  }
  function archive() {
    if (!file?.trusted || file.file !== "MEMORY.md") return;
    return run(async current => {
      setFile(await archiveIndex(thread, current.workspace, file.revision));
      await refresh(current);
    }, "writeFailed");
  }
  function discard() {
    goalEdit.discard();
    noteEdit.discard();
  }
  return { view, file, draft, goal, dirty: !!noteEdit.value,
    busy: busy || (!!view && (goalEdit.busy || noteEdit.busy)),
    error, goalConflict, setGoal, keepGoal, dropGoal, write, save, open, back, edit, remove, archive, retry, discard };
}
