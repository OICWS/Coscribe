import { useEffect, useState } from "react";
import { editNative } from "../../lib/nativeSlides";
import { elementsOf, parseSection, removedObjects } from "../../lib/slideSource";
import { getSlideParts, saveSlideSource, type SlideSave } from "../../lib/slideEditing";
import { observedDeck, saveBlob, type SlideDeck } from "../../lib/slides";
import { copy } from "./copy";

type Edit = { index: number; text: string; target?: number };
interface Draft {
  id: string;
  sequence: number;
  version: string;
  fingerprint?: string;
  edits: Edit[];
}

const endpoint = (thread: string) => `/api/threads/${encodeURIComponent(thread)}/slides/drafts`;
// Bridge an in-flight PUT across panel closure. The app owns durable storage across origins.
const pending = new Map<string, { thread: string; path: string; draft: Draft }>();

async function store(thread: string, path: string, draft: Draft) {
  const body = JSON.stringify({ path, ...draft });
  const result = await fetch(endpoint(thread), {
    method: "PUT", headers: { "Content-Type": "application/json" }, body,
    keepalive: new Blob([body]).size < 60_000,
  });
  if (!result.ok) throw new Error(copy("draftNotKept"));
  const accepted = (await result.json() as { accepted: boolean }).accepted;
  if (pending.get(draft.id)?.draft.sequence === draft.sequence) pending.delete(draft.id);
  return accepted;
}

/** One draft per slide or native object in this editor. A late save can only clear its own edit. */
export function slideWriter(thread: string, path: string, report: (message: string) => void) {
  // Pin the read the editor opened with. Later saves can advance its full version.
  const original = observedDeck(thread, path);
  const observed = (version: string, { index, target }: Edit) => {
    const pageOf = (deck?: SlideDeck) => target === undefined ? deck?.slides[index] : deck?.native;
    const deck = pageOf(original)?.version === version ? original : observedDeck(thread, path);
    if (pageOf(deck)?.version !== version) return undefined;
    return target === undefined ? deck?.slides[index]?.draftFingerprint : deck?.native?.slides[index]?.draftFingerprint;
  };
  const ids = new Map<string, string>();
  let sequence = 0;
  const latest = new Map<string, number>();
  return (version: string, edit: Edit) => {
    const key = `${edit.index}:${edit.target ?? "section"}`;
    const id = ids.get(key) ?? crypto.randomUUID();
    ids.set(key, id);
    const draft = { id, version, fingerprint: observed(version, edit), sequence: ++sequence, edits: [edit] };
    pending.set(id, { thread, path, draft });
    latest.set(id, draft.sequence);
    let committed = false;
    const warn = () => {
      if (!committed && latest.get(id) === draft.sequence) {
        report(copy("draftNotKept"));
      }
    };
    void store(thread, path, draft).then(accepted => { if (!accepted) warn(); }, warn);
    return () => {
      committed = true;
      void store(thread, path, { ...draft, edits: [] }).catch(() => {
        if (latest.get(id) === draft.sequence) report(copy("draftNotCleared"));
      });
    };
  };
}

function applyVersion(deck: SlideDeck, draft: Draft) {
  const { index, target } = draft.edits[0];
  const native = deck.native?.slides[index];
  const page = deck.slides[index];
  if (deck.changed || deck.draftReadOnly || !page) return null;
  if (target === undefined) {
    if (deck.readOnly) return null;
  } else if (!native?.objects.some((item) => item.id === target && item.actions.includes("text"))) return null;
  const version = target === undefined ? page.version : deck.native?.version;
  // An external picture can change even when the page version stays the same.
  const fingerprint = target === undefined ? page.draftFingerprint : native?.draftFingerprint;
  if (draft.fingerprint) return draft.fingerprint === fingerprint ? version : null;
  return draft.version === version ? version : null;
}

export function SlideRecovery({ thread, path, deck, clearNotice, refresh }: {
  thread: string; path: string; deck: SlideDeck;
  clearNotice: () => void;
  refresh: (index: number, result: SlideSave) => void;
}) {
  const [offers, setOffers] = useState<Draft[]>([]);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const local = [...pending.values()].filter((item) => item.thread === thread && item.path === path);
    void fetch(`${endpoint(thread)}?path=${encodeURIComponent(path)}`, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error();
        const saved = await response.json() as Draft[];
        if (controller.signal.aborted) return;
        const latest = new Map(saved.map((item) => [item.id, item]));
        for (const { draft } of local) {
          if ((latest.get(draft.id)?.sequence ?? -1) < draft.sequence) latest.set(draft.id, draft);
        }
        setOffers([...latest.values()]);
      })
      .catch(() => { if (!controller.signal.aborted) setProblem(copy("draftsNotRead")); });
    return () => controller.abort();
  }, [thread, path]);

  const draft = offers[0];
  if (!draft) return problem ? <p role="alert" className="p-2 text-xs">{problem}</p> : null;
  const { index, text, target } = draft.edits[0];
  const current = applyVersion(deck, draft);
  const finish = async (apply: boolean) => {
    if (busy) return;
    setBusy(true);
    try {
      if (apply) {
        if (!current) return;
        clearNotice();
        let result: SlideSave;
        if (target === undefined) {
          const base = await getSlideParts(thread, path, index, current);
          const ids = elementsOf(parseSection(base.source)).map((el) => el.id);
          result = await saveSlideSource(thread, path, index, text, current, removedObjects(ids, parseSection(text)));
        } else result = await editNative(thread, path, current, deck.native!.slides[index].id, { action: "text", target, value: text });
        refresh(index, result);
      }
      if (!await store(thread, path, { ...draft, edits: [] })) throw new Error(copy("draftChanged"));
      setOffers((list) => list.slice(1));
      setProblem("");
    } catch (error) {
      setProblem(error instanceof Error ? error.message : copy("draftNotUpdated"));
    } finally { setBusy(false); }
  };
  const button = "rounded-md border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1.5 font-medium hover:bg-[var(--hover)]";
  return (
    <section aria-label={copy("slideRecovery")} className="mx-3 my-2 flex flex-wrap items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--card-bg)] px-4 py-3 text-xs text-[var(--fg)]">
      <div className="min-w-40 flex-1">
        <h3 className="mb-1 text-sm font-semibold">{copy("draftOnSlide", { slide: index + 1 })}</h3>
        <p>{copy(current ? "draftCanApply" : "draftOutdated")}</p>
        {problem && <p role="alert">{problem}</p>}
      </div>
      <button className={button} disabled={busy} onClick={() => saveBlob(new Blob([text], { type: "text/plain" }), `slide-${index + 1}-draft.txt`)}>{copy("downloadDraftContent")}</button>
      <button className={button} disabled={busy} onClick={() => void finish(false)}>{copy("discardDraft")}</button>
      {current && <button className="rounded-md bg-[var(--fg)] px-3 py-1.5 font-medium text-[var(--bg)]" disabled={busy} onClick={() => void finish(true)}>{copy("applyDraft")}</button>}
    </section>
  );
}
