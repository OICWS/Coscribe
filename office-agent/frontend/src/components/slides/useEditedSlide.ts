import { useEffect, useRef, useState } from "react";
import { SlideChangedError, getSlideParts, saveSlideSource, type SavedSlide, type SlidePart, type SlideParts } from "../../lib/slideEditing";
import { elementsOf, parseSection, saveObjects, STACK, writeSection } from "../../lib/slideSource";
import { slideCanvas } from "../../lib/slides";
import { useSlideDraft } from "./useSlideDraft";
import { useBoundUpload } from "./useBoundUpload";
import type { Saves } from "./useTypingWindow";
import { withReadLayouts } from "./sectionDom";
export type Groups = NonNullable<Awaited<ReturnType<typeof getSlideParts>>["groups"]>;

const hasStack = (doc: Document) => elementsOf(doc).some((el) => el.localName === STACK);


function iconFailure(onProblem: (message: string) => void, retry: () => void) {
  return (error: unknown) => {
    onProblem(error instanceof Error ? error.message : String(error));
    retry();
  };
}

type DraftProof = Pick<SlideParts, "draftFingerprint" | "draftPictures">;
function acceptedProof(read: DraftProof, saved: SavedSlide): DraftProof {
  return read.draftPictures && read.draftPictures === saved.draftPictures
    ? { draftFingerprint: saved.draftFingerprint, draftPictures: read.draftPictures }
    : {};
}

type Loaded = { groups: Groups | null; doc: Document; parts: SlideParts["parts"]; drawn: number; underlay?: string };
/** The slide's source as the editor holds it, read from the server and saved back one change
 * at a time, each save naming the version the last one left. */
export function useEditedSlide(
  threadId: string, path: string, index: number, refreshKey: string,
  pageVersion: string, svgSize: string | null,
  onSaved: (saved: SavedSlide) => void, onProblem: (message: string | null) => void, saves: Saves,
) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [reads, setReads] = useState(0);
  // Preview catch-up does not advance the editor's version or re-read a converted page.
  const version = useRef(pageVersion);
  const proof = useRef<DraftProof>({});
  const canvas = useRef(svgSize === null ? undefined : slideCanvas(svgSize));
  const acknowledged = useRef<string[]>([]);
  const draft = useSlideDraft(threadId, path, index, onProblem);
  const record = (text: string) => draft.typed(version.current, text, proof.current.draftFingerprint);
  const queue = useRef<Promise<void>>(Promise.resolve());
  const generation = useRef(0);
  const dirty = useRef(false);
  const invalid = useRef(false);
  useEffect(() => {
    let live = true;
    const requested = generation.current;
    getSlideParts(threadId, path, index, version.current, canvas.current).then(
      (read) => {
        if (!live || requested !== generation.current) return;
        invalid.current = false;
        dirty.current = false;
        version.current = read.version;
        proof.current = { draftFingerprint: read.draftFingerprint, draftPictures: read.draftPictures };
        if (read.kind === "section") canvas.current = undefined;
        const doc = parseSection(read.source);
        acknowledged.current = elementsOf(doc).map((el) => el.id);
        setLoaded({ groups: read.groups, doc, underlay: read.underlay, parts: withReadLayouts(read.parts, doc), drawn: 0 });
      },
      (e: unknown) => live && requested === generation.current && onProblem(e instanceof Error ? e.message : String(e)),
    );
    return () => {
      live = false;
    };
  }, [threadId, path, index, refreshKey, reads, onProblem]);

  const accept = (saved: SavedSlide, readBack: boolean) => {
    // A position save keeps the original drawing. Never bind it to different image bytes.
    proof.current = acceptedProof(proof.current, saved);
    version.current = saved.version;
    onProblem(saved.problems[0] ?? null);
    onSaved(saved);
    if (readBack) setReads(n => n + 1);
  };

  /** Applies `edit` to the section's elements, draws the slide again and saves. `redraw` reads
   * the slide from the server after, for pictures that must be drawn at a new size; `reorder`
   * keeps the parts in step with elements the edit added, took out or moved in the stack;
   * `everyPart` says it does so for what containers hold too. */
  const change = (edit: (elements: Element[]) => void, redraw: boolean, reorder?: (parts: SlidePart[]) => SlidePart[], everyPart = false) => {
    if (!loaded || invalid.current) return;
    const revision = ++generation.current;
    const made = ++saves.current.made;
    const hadStack = hasStack(loaded.doc);
    edit(elementsOf(loaded.doc));
    const ids = elementsOf(loaded.doc).map((el) => el.id);
    const source = writeSection(loaded.doc);
    const acknowledge = draft.changed(version.current, source, proof.current.draftFingerprint);
    // Where a container puts what it holds is the server's layout: the slide is read again.
    const laidOut = hadStack || hasStack(loaded.doc);
    dirty.current ||= redraw || laidOut || !!loaded.groups;
    setLoaded({ ...loaded, groups: null, parts: reorder && (everyPart || !laidOut) ? reorder(loaded.parts) : loaded.parts, drawn: loaded.drawn + 1 });
    queue.current = queue.current.then(async () => {
      if (invalid.current) return;
      await saveObjects(acknowledged, ids, (removed) =>
        saveSlideSource(threadId, path, index, source, version.current, removed),
      ).then(
        (saved) => {
          acknowledge();
          saves.current.saved = made;
          // Keep the layout request outstanding until a read actually installs it.
          accept(saved, dirty.current && revision === generation.current);
        },
        (e: unknown) => {
          onProblem(e instanceof Error ? e.message : String(e));
          if (e instanceof SlideChangedError) {
            invalid.current = true;
            ++generation.current;
            setReads((n) => n + 1);
          }
        },
      );
    });
  };
  const upload = useBoundUpload(threadId, path, index, onProblem, generation, invalid, queue, version);
  const startIcon = () => {
    if (!loaded?.groups || invalid.current || saves.current.made !== saves.current.saved) return false;
    invalid.current = true;
    ++generation.current;
    setLoaded(null);
    return true;
  };
  const iconFailed = iconFailure(onProblem, () => setReads(n => n + 1));
  return { startIcon, iconSaved: (saved: SavedSlide) => accept(saved, true), iconFailed, groups: loaded?.groups, record, unchanged: draft.unchanged, upload, underlay: loaded?.underlay,
    doc: loaded?.doc ?? null, parts: loaded?.parts ?? [], drawn: loaded?.drawn ?? 0, change };
}
