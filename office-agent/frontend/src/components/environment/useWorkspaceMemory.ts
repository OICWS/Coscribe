import { useEffect, useState } from "react";
import {
  archiveIndex, deleteFile, memoryFile, memoryView, MemoryConflict, NoSafeEntries, saveFile, savePreferences,
  type MemoryView, type NoteFile,
} from "../../lib/workspaceNotes";
import type { NoteDraft } from "./MemoryPages";

type ErrorKey = "unavailable" | "readFailed" | "writeFailed" | "changed" | "noEntries";

export function useWorkspaceMemory(thread: string, initialFile?: string) {
  const [view, setView] = useState<MemoryView | null>(null);
  const [goal, setGoal] = useState("");
  const [file, setFile] = useState<NoteFile | null>(null);
  const [draft, setDraft] = useState<NoteDraft | null>(null);
  const [error, setError] = useState<ErrorKey | null>(null);
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    async function load() {
      const list = await memoryView(thread);
      if (!active) return;
      setView(list);
      setGoal(list.goal);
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
    if (!view || busy) return;
    setBusy(true);
    setError(null);
    try {
      await task(view);
    } catch (reason) {
      setError(reason instanceof MemoryConflict ? "changed" : reason instanceof NoSafeEntries ? "noEntries" : failure);
    } finally {
      setBusy(false);
    }
  }

  function save(auto: boolean) {
    return run(async current => {
      const updated = await savePreferences(thread, current, goal, auto);
      setView(updated);
      setGoal(updated.goal);
    }, "writeFailed");
  }
  function open(name: string) {
    return run(async current => setFile(await memoryFile(thread, current.workspace, name)), "readFailed");
  }
  function back() {
    setError(null);
    if (draft) setDraft(null);
    else setFile(null);
  }
  function edit(next: NoteDraft) {
    setError(null);
    setDraft(next);
  }
  function write(next: NoteDraft) {
    return run(async current => {
      const saved = await saveFile(thread, current.workspace, next.file, next.text, next.revision);
      setFile(saved);
      setDraft(null);
      await refresh(current);
    }, "writeFailed");
  }
  async function refresh(current: MemoryView) {
    // A listing failure after a successful commit is not a failed write. Keep the
    // exact preferences revision while a goal draft still depends on it.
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
  const dirty = Boolean(draft && (draft.revision == null ? draft.file || draft.text : draft.text !== file?.text));
  return { view, file, draft, goal, dirty, busy, error, setGoal, write, save, open, back, edit, remove, archive,
    retry: () => { setError(null); setAttempt(attempt + 1); } };
}
