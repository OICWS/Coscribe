import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { SlideChangedError, getSlideParts, saveSlideSource, uploadSlidePicture, type SavedSlide, type SlidePart, type SlideParts } from "../../lib/slideEditing";
import { elementsOf, parseSection, saveObjects, STACK, writeSection } from "../../lib/slideSource";
import { slideCanvas } from "../../lib/slides";
import { slideWriter } from "./SlideRecovery";
import { withReadLayouts } from "./sectionDom";

type Groups = NonNullable<Awaited<ReturnType<typeof getSlideParts>>["groups"]>;
const hasStack = (doc: Document) => elementsOf(doc).some((el) => el.localName === STACK);

function readSection(read: Awaited<ReturnType<typeof getSlideParts>>) {
  const doc = parseSection(read.source);
  return { groups: read.groups, doc, underlay: read.underlay, parts: withReadLayouts(read.parts, doc), drawn: 0 };
}

function useSourceRevision(pageVersion: string, svgSize: string | null) {
  // A preview catching up after conversion must not trigger another read
  // or advance the version past a different author's save.
  const version = useRef(pageVersion);
  const canvas = useRef(svgSize === null ? undefined : slideCanvas(svgSize));
  return { version, canvas };
}

/** The slide's source as the editor holds it, read from the server and saved back one change
 * at a time, each save naming the version the last one left. */
export function useEditedSlide(
  threadId: string,
  path: string,
  index: number,
  refreshKey: string,
  pageVersion: string,
  svgSize: string | null,
  onSaved: (saved: SavedSlide) => void,
  onProblem: (message: string | null) => void,
) {
  const [loaded, setLoaded] = useState<{ groups: Groups | null; doc: Document; parts: SlideParts["parts"]; drawn: number; underlay?: string } | null>(null);
  const [reads, setReads] = useState(0);
  const { version, canvas } = useSourceRevision(pageVersion, svgSize);
  const acknowledged = useRef<string[]>([]);
  const writer = useMemo(() => slideWriter(threadId, path, onProblem), [threadId, path, onProblem]);
  const record = (text: string) => writer(version.current, { index, text });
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
        if (read.kind === "section") canvas.current = undefined;
        const slide = readSection(read);
        acknowledged.current = elementsOf(slide.doc).map((el) => el.id);
        setLoaded(slide);
      },
      (e: unknown) => live && requested === generation.current && onProblem(e instanceof Error ? e.message : String(e)),
    );
    return () => {
      live = false;
    };
  }, [threadId, path, index, refreshKey, reads, onProblem, version, canvas]);

  const accept = (saved: SavedSlide, readBack: boolean) => {
    version.current = saved.version;
    onProblem(saved.problems[0] ?? null);
    onSaved(saved);
    if (readBack) setReads(n => n + 1);
  };

  /** Applies `edit` to the section's elements, draws the slide again and saves. `redraw` reads
   * the slide from the server after, for pictures that must be drawn at a new size; `reorder`
   * keeps the parts in step with elements the edit added, took out or moved in the stack. */
  const change = (edit: (elements: Element[]) => void, redraw: boolean, reorder?: (parts: SlidePart[]) => SlidePart[]) => {
    if (!loaded || invalid.current) return;
    const revision = ++generation.current;
    const hadStack = hasStack(loaded.doc);
    const elements = elementsOf(loaded.doc);
    edit(elements);
    const ids = elementsOf(loaded.doc).map((el) => el.id);
    const source = writeSection(loaded.doc);
    const acknowledge = record(source);
    // Where a container puts what it holds is the server's layout: the slide is read again.
    const laidOut = hadStack || hasStack(loaded.doc);
    dirty.current ||= redraw || laidOut || !!loaded.groups;
    setLoaded({ ...loaded, groups: null, parts: reorder && !laidOut ? reorder(loaded.parts) : loaded.parts, drawn: loaded.drawn + 1 });
    queue.current = queue.current.then(async () => {
      if (invalid.current) return;
      await saveObjects(acknowledged, ids, (removed) =>
        saveSlideSource(threadId, path, index, source, version.current, removed),
      ).then(
        (saved) => {
          acknowledge();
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
  // A group edit uses a key from this exact read. Retire the section
  // immediately so a following edit cannot save it over the new drawing.
  const startIcon = () => {
    invalid.current = true;
    ++generation.current;
    setLoaded(null);
  };
  const iconFailed = (error: unknown) => {
    onProblem(error instanceof Error ? error.message : String(error));
    setReads(n => n + 1);
  };
  return { groups: loaded?.groups, startIcon, iconSaved: (saved: SavedSlide) => accept(saved, true), iconFailed, record, upload, underlay: loaded?.underlay, doc: loaded?.doc ?? null, parts: loaded?.parts ?? [], drawn: loaded?.drawn ?? 0, change };
}

function useBoundUpload(
  threadId: string, path: string, index: number, onProblem: (message: string | null) => void,
  generation: React.RefObject<number>, invalid: React.RefObject<boolean>,
  queue: React.RefObject<Promise<void>>, version: React.RefObject<string>,
) {
  const pending = useRef(new Set<AbortController>());
  useEffect(() => {
    const uploads = pending.current;
    return () => {
      if (uploads.size) onProblem("Picture not inserted. The slide was closed before the upload finished.");
      for (const controller of uploads) controller.abort();
      uploads.clear();
    };
  }, [onProblem]);

  return useCallback(async (file: File) => {
    const started = generation.current;
    const controller = new AbortController();
    pending.current.add(controller);
    const current = () => {
      if (!controller.signal.aborted && !invalid.current && started === generation.current) return true;
      if (!controller.signal.aborted) onProblem("Picture not inserted. The slide changed. Try again on the current slide.");
      return false;
    };
    try {
      // A paste may have just committed the typed text. Use only that save's acknowledgement.
      await queue.current;
      if (!current()) return null;
      const asset = await uploadSlidePicture(threadId, path, index, version.current, file, controller.signal);
      return current() ? { ...asset, current } : null;
    } catch (e) {
      if (!controller.signal.aborted) onProblem(e instanceof Error ? e.message : String(e));
      return null;
    } finally {
      pending.current.delete(controller);
    }
  }, [threadId, path, index, onProblem, generation, invalid, queue, version]);
}
