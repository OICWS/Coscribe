import { useEffect, useRef, type Dispatch, type SetStateAction } from "react";
import { pairPictures } from "../../lib/attachments";
import { chat } from "../../lib/chatCopy";
import type { ComposerDraft, SteerDraft } from "../../lib/steerNotes";
import type { ChatAction } from "../../state/reducer";
import type { WsServerEvent } from "../../types/wire";

type DraftSetter = Dispatch<SetStateAction<ComposerDraft | null>>;
type PendingSend = { draft: ComposerDraft; uncertain: boolean };

/** Reconciles submitted user rows with receipts and returns only unconfirmed sends as drafts. */
class SendRecovery {
  private readonly threads = new Map<string, Map<string, PendingSend>>();

  private readonly restore: DraftSetter;
  private readonly dispatch: Dispatch<ChatAction>;

  constructor(restore: DraftSetter, dispatch: Dispatch<ChatAction>) {
    this.restore = restore;
    this.dispatch = dispatch;
  }

  remember(thread: string, id: string, send: SteerDraft): void {
    const draft = { text: send.recoveryText ?? send.displayText, images: send.images, files: send.files };
    const pending = this.threads.get(thread) ?? new Map<string, PendingSend>();
    this.threads.set(thread, pending);
    pending.set(id, { draft, uncertain: false });
  }

  disconnected(thread: string): void {
    for (const entry of this.threads.get(thread)?.values() ?? []) entry.uncertain = true;
  }

  receive(thread: string, event: WsServerEvent, current: boolean): void {
    const pending = this.threads.get(thread);
    if (!pending) return;
    if (event.type === "message_saved") pending.delete(event.request_id);
    // Generic task completion may belong to a previous turn.
    if (event.type === "tasks_changed") {
      if (event.stopped_request_id) pending.delete(event.stopped_request_id);
      if (event.handled_request_id) pending.delete(event.handled_request_id);
    }
    if (event.type === "error" && event.unsent_request_id && current) {
      const entry = pending.get(event.unsent_request_id);
      if (entry) {
        pending.delete(event.unsent_request_id);
        this.returnDrafts([entry.draft]);
      }
      return;
    }
    if (event.type !== "history" || !current) return;
    // A withheld history, or any missing receipt metadata, proves nothing.
    const { saved_requests: saved, pending_requests: waiting } = event;
    if (!saved || !waiting) return;
    const recovered: ComposerDraft[] = [];
    for (const [id, entry] of pending) {
      if (saved.includes(id) || event.handled_requests?.includes(id)) pending.delete(id);
      else if (entry.uncertain && !waiting.includes(id)) {
        recovered.push(entry.draft);
        pending.delete(id);
      }
    }
    if (!recovered.length) return;
    this.returnDrafts(recovered);
    this.dispatch({ type: "local_error", message: chat("sendUnconfirmed") });
  }

  private returnDrafts(recovered: ComposerDraft[]): void {
    this.restore(previous => ({
      text: [...recovered.map(draft => draft.text), previous?.text ?? ""].filter(Boolean).join("\n\n"),
      files: [...recovered.flatMap(draft => draft.files ?? []), ...(previous?.files ?? [])],
      images: [...recovered.flatMap(draft => draft.images ?? []), ...(previous?.images ?? [])],
    }));
  }
}

export function useSendRecovery(restore: DraftSetter, dispatch: Dispatch<ChatAction>): SendRecovery {
  return useRef(new SendRecovery(restore, dispatch)).current;
}

type DraftImage = { name: string; dataUrl: string; path?: string };
type DraftFile = { name: string; path: string };

/** Merge returned chat drafts into the composer exactly once, preserving what is already typed. */
export function useRestoredDraft(
  draft: ComposerDraft | null, consumed: () => void,
  setText: Dispatch<SetStateAction<string>>,
  setImages: Dispatch<SetStateAction<DraftImage[]>>,
  setFiles: Dispatch<SetStateAction<DraftFile[]>>,
  applied: () => void,
): void {
  const last = useRef<ComposerDraft | null>(null);
  useEffect(() => {
    // StrictMode can run the effect twice before the parent clears the draft.
    if (last.current === draft) return;
    last.current = draft;
    if (!draft) return;
    setText(typed => typed.trim() ? `${draft.text.trimEnd()}\n\n${typed}` : draft.text);
    const { images, files } = pairPictures(draft.images ?? [], draft.files ?? []);
    if (images.length) setImages(previous => [...previous, ...images.map((image, i) => ({
      name: `Image ${previous.length + i + 1}`, ...image,
    }))]);
    if (files.length) setFiles(previous => [...previous, ...files.map(path => ({
      name: path.split(/[\\/]/).pop() ?? path, path,
    }))]);
    consumed();
    requestAnimationFrame(applied);
  }, [draft, consumed, setText, setImages, setFiles, applied]);
}
