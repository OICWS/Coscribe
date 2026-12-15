import type { Editor } from "@tiptap/core";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { saveDoc, type DocEdit } from "../../lib/docFile";
import type { Loaded } from "../../lib/docModel";

export type DraftEdit = DocEdit & { afterText?: string };
export interface RecoveryDraft {
  id: string;
  sequence: number;
  version: string;
  edits: DraftEdit[];
}

function endpoint(thread: string) {
  return `/api/threads/${encodeURIComponent(thread)}/doc/drafts`;
}

// Only bridge requests still in flight across panel closure. Durable storage belongs
// to the app, since Electron uses a different origin on the next launch.
const pending = new Map<string, { key: string; draft: RecoveryDraft }>();

async function store(thread: string, path: string, draft: RecoveryDraft) {
  const body = JSON.stringify({ path, ...draft });
  const result = await fetch(endpoint(thread), {
    method: "PUT", headers: { "Content-Type": "application/json" }, body,
    keepalive: new Blob([body]).size < 60_000,
  });
  if (!result.ok) throw new Error("Could not keep a private copy. Keep this document open and copy your changes.");
  return (await result.json() as { accepted: boolean }).accepted;
}

function upsert(list: RecoveryDraft[], item: RecoveryDraft) {
  const previous = list.find((d) => d.id === item.id);
  if (previous && previous.sequence > item.sequence) return list;
  const rest = list.filter((d) => d.id !== item.id);
  return item.edits.length ? [item, ...rest] : rest;
}

export function useDocRecovery(thread: string, path: string, editor: Editor | null, onReload: () => void) {
  const key = JSON.stringify([thread, path]);
  const [offers, setOffers] = useState<RecoveryDraft[]>([]);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const mounted = useRef(false);
  const id = useMemo(() => crypto.randomUUID(), []);
  const current = useRef<RecoveryDraft | null>(null);

  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    const local = [...pending.values()].filter((entry) => entry.key === key);
    void fetch(`${endpoint(thread)}?path=${encodeURIComponent(path)}`, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error();
        let found = await response.json() as RecoveryDraft[];
        if (controller.signal.aborted) return;
        for (const { draft } of local) found = upsert(found, draft);
        setOffers((shown) => shown.reduce(upsert, found.filter((d) => d.id !== id)));
      })
      .catch(() => { if (!controller.signal.aborted) setProblem("Could not check for recovery drafts. Reopen this document to try again."); });
    return () => { mounted.current = false; controller.abort(); };
  }, [thread, path, key, id]);

  const record = useCallback((version: string, edits: DocEdit[], loaded: Map<number, Loaded>) => {
    const draft: RecoveryDraft = {
      id, version, sequence: (current.current?.sequence ?? 0) + 1,
      edits: edits.map((edit) => edit.op === "insert" ? { ...edit, afterText: loaded.get(edit.after)?.text ?? "" } : edit),
    };
    current.current = draft;
    pending.set(id, { key, draft });
    void store(thread, path, draft).then(() => {
      if (current.current !== draft) return;
      pending.delete(id);
      if (mounted.current) setProblem("");
    }, (error: Error) => {
      if (current.current === draft && mounted.current) setProblem(error.message);
    });
  }, [id, key, thread, path]);

  const show = useCallback(() => {
    const draft = current.current;
    if (draft) setOffers((shown) => upsert(shown, draft));
  }, []);

  const finish = async (draft: RecoveryDraft, apply: boolean) => {
    if (busy || !editor || editor.isDestroyed) return;
    setBusy(true);
    if (apply) editor.setEditable(false, false);
    try {
      if (apply) {
        // Only an explicit choice saves. Even then the file must match this draft's base.
        await saveDoc(thread, path, draft.version, draft.edits.map((edit) =>
          edit.op === "insert" ? { op: edit.op, after: edit.after, text: edit.text } : edit));
      }
      const clear = { ...draft, edits: [] };
      if (!await store(thread, path, clear)) throw new Error("The draft has changed. Reopen the document to review it.");
      if (pending.get(draft.id)?.draft.sequence === draft.sequence) pending.delete(draft.id);
      if (!mounted.current) return;
      setOffers((shown) => upsert(shown, clear));
      setProblem("");
      if (apply) onReload();
    } catch (error) {
      if (mounted.current) setProblem(error instanceof Error ? error.message : String(error));
    } finally {
      if (mounted.current && apply && !editor.isDestroyed) editor.setEditable(true, false);
      if (mounted.current) setBusy(false);
    }
  };

  return { offers, busy, problem, record, show, finish, mounted };
}
