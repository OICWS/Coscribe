import { useEffect, useMemo, useSyncExternalStore } from "react";

type Status = "loading" | "unread" | "idle" | "saving" | "saved" | "error";

interface DraftView {
  /** What the box shows: the person's text while they have changed it, else the stored one. */
  text: string;
  /** Null until the stored text was read once. */
  saved: string | null;
  /** A read is on its way, so the stored text may be about to change. */
  reading: boolean;
  status: Status;
  error: string | null;
}

interface Source {
  read: () => Promise<string>;
  /** Resolves to the text as stored. */
  write: (text: string) => Promise<string>;
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error));

/** One text the server keeps and a person edits. Three rules hold whatever order the answers come
 * in: a late answer never replaces what was typed, nothing is written before the stored text was
 * read, and a failed save keeps the text. */
class ServerDraft {
  private view: DraftView = { text: "", saved: null, reading: false, status: "loading", error: null };
  private readonly listeners = new Set<() => void>();
  private reads = 0;
  private writing = false;
  private wanted: string | null = null;
  /** How many pages show it now. */
  owners = 0;

  private source: Source;

  constructor(source: Source) {
    this.source = source;
  }

  get = (): DraftView => this.view;

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };

  private set(next: Partial<DraftView>) {
    this.view = { ...this.view, ...next };
    this.listeners.forEach((listener) => listener());
  }

  get dirty(): boolean {
    return this.view.saved !== null && this.view.text !== this.view.saved;
  }

  get busy(): boolean {
    return this.writing || this.dirty;
  }

  use(source: Source) {
    this.source = source;
  }

  read = async () => {
    // The write's own answer is newer than anything read while it is on its way.
    if (this.writing) return;
    const read = ++this.reads;
    this.set({ reading: true, ...(this.view.saved === null ? { status: "loading" as const, error: null } : {}) });
    try {
      const saved = await this.source.read();
      if (read !== this.reads) return;
      const text = this.dirty ? this.view.text : saved;
      this.set({ saved, text, reading: false, ...(this.view.saved === null ? { status: "idle" as const, error: null } : {}) });
    } catch (error) {
      if (read !== this.reads) return;
      this.set({ reading: false, ...(this.view.saved === null ? { status: "unread" as const, error: message(error) } : {}) });
    }
  };

  edit = (text: string) => {
    if (this.view.saved === null) return;
    this.set({ text, ...(this.writing ? {} : { status: "idle" as const, error: null }) });
  };

  revert = () => this.edit(this.view.saved ?? "");

  /** Resolves to whether the text in the box is stored. */
  save = async (): Promise<boolean> => {
    if (this.view.saved === null) return false;
    if (this.writing) {
      this.wanted = this.view.text;
      return false;
    }
    if (!this.dirty) return true;
    this.writing = true;
    this.reads += 1;
    for (;;) {
      const sent = this.view.text;
      this.wanted = null;
      this.set({ status: "saving", reading: false, error: null });
      try {
        const saved = await this.source.write(sent);
        this.set({ saved, text: this.view.text === sent ? saved : this.view.text });
      } catch (error) {
        this.writing = false;
        this.set({ status: "error", error: message(error) });
        return false;
      }
      if (this.wanted === null || this.wanted === sent) break;
    }
    this.writing = false;
    this.set({ status: this.dirty ? "idle" : "saved" });
    return !this.dirty;
  };
}

// A draft outlives the page that shows it while its text is not stored yet, so coming back shows
// it, not what the server still has.
const kept = new Map<string, ServerDraft>();

export function useServerDraft(key: string, source: Source, refresh?: unknown) {
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const draft = useMemo(() => kept.get(key) ?? new ServerDraft(source), [key]);
  draft.use(source);
  const view = useSyncExternalStore(draft.subscribe, draft.get);
  useEffect(() => {
    kept.set(key, draft);
    draft.owners += 1;
    return () => {
      draft.owners -= 1;
      // A page that shows it again takes over: that one lets go of it when it closes.
      const settled = () => {
        if (draft.owners > 0) return true;
        if (draft.busy) return false;
        if (kept.get(key) === draft) kept.delete(key);
        return true;
      };
      if (settled()) return;
      const stop = draft.subscribe(() => settled() && stop());
    };
  }, [key, draft]);
  useEffect(() => void draft.read(), [draft, refresh]);
  return { ...view, ready: view.saved !== null, edit: draft.edit, save: draft.save, revert: draft.revert, retry: draft.read };
}
