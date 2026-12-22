import { filesCopy } from "../../lib/filesCopy";
import { formatNumber } from "../../lib/i18n";
import { useViewerContent } from "../../lib/useOpenFile";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type RefObject } from "react";
import { GlobalWorkerOptions, TextLayer, type PDFDocumentProxy, type PDFPageProxy } from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import "pdfjs-dist/web/pdf_viewer.css";
import type { FilePlace } from "../../lib/viewers";
import { ChevronDownIcon } from "../icons";
import { SlideMenu } from "../slides";
import { findOnPage, needles, type PageRun } from "./wordFind";
import { useWordPreview } from "./useWordPreview";

GlobalWorkerOptions.workerSrc = workerUrl;

const pointsToPixels = 96 / 72;
const ZOOMS = ["fit", "75", "100", "125", "150", "200"];
const zoomLabel = (zoom: string) => (zoom === "fit" ? filesCopy("fit") : `${zoom}%`);
const control = "h-7 rounded-md bg-transparent px-2 text-sm hover:bg-[var(--card-bg)] disabled:opacity-40";

function WordPage({ pdf, number, zoom, fitWidth }: { pdf: PDFDocumentProxy; number: number; zoom: string; fitWidth: number }) {
  const surface = useRef<HTMLDivElement>(null);
  const [nearby, setNearby] = useState(false);
  const [loaded, setPage] = useState<{ pdf: PDFDocumentProxy; page: PDFPageProxy }>();
  const page = loaded?.pdf === pdf ? loaded.page : null;
  const [failed, setFailed] = useState(false);
  const scale = zoom === "fit"
    ? Math.min(fitWidth / (page?.getViewport({ scale: 1 }).width ?? 595), 2.5)
    : Number(zoom) * pointsToPixels / 100;

  useEffect(() => {
    const element = surface.current;
    if (!element) return;
    const observer = new IntersectionObserver(([entry]) => setNearby(entry.isIntersecting), { rootMargin: "300px" });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!nearby || page) return;
    let cancelled = false;
    void pdf.getPage(number)
      .then((next) => { if (!cancelled) setPage({ pdf, page: next }); })
      .catch(() => { if (!cancelled) setFailed(true); });
    return () => { cancelled = true; };
  }, [pdf, number, nearby, page]);

  useEffect(() => {
    const element = surface.current;
    if (!page || !nearby || !element) return;
    const viewport = page.getViewport({ scale });
    const canvas = document.createElement("canvas");
    const density = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.ceil(viewport.width * density);
    canvas.height = Math.ceil(viewport.height * density);
    canvas.style.width = "100%";
    canvas.style.height = "100%";
    canvas.setAttribute("aria-hidden", "true");
    const text = document.createElement("div");
    text.className = "textLayer";
    element.replaceChildren(canvas, text);
    const drawing = page.render({ canvas, viewport, transform: [density, 0, 0, density, 0, 0] });
    const layer = new TextLayer({ textContentSource: page.streamTextContent(), container: text, viewport });
    let cancelled = false;
    void Promise.all([drawing.promise, layer.render()]).catch(() => {
      if (!cancelled) setFailed(true);
    });
    return () => {
      cancelled = true;
      drawing.cancel();
      layer.cancel();
      canvas.remove();
      text.remove();
    };
  }, [page, scale, nearby]);

  const viewport = page?.getViewport({ scale });
  return (
    <section aria-label={filesCopy("page", { number: formatNumber(number) })} data-word-page={number} className="relative shrink-0 bg-white shadow-sm ring-1 ring-black/10">
      <div
        ref={surface}
        className="relative"
        style={{
          width: viewport?.width ?? 595 * scale,
          height: viewport?.height ?? 842 * scale,
          "--total-scale-factor": scale * (viewport?.userUnit ?? 1),
        } as CSSProperties}
      />
      {failed && <p role="alert" className="absolute inset-x-0 top-0 bg-white p-4 text-black">{filesCopy("pageError")}</p>}
    </section>
  );
}

async function pageRuns(pdf: PDFDocumentProxy, number: number): Promise<{ runs: PageRun[]; shape: number }> {
  const page = await pdf.getPage(number);
  const { width, height } = page.getViewport({ scale: 1 });
  const content = await page.getTextContent();
  const runs = content.items.flatMap((item) => ("str" in item ? [{ text: item.str, top: 1 - item.transform[5] / height }] : []));
  return { runs, shape: height / width };
}

/** The first page holding `text`, how far down it the text starts (a share of its height), and
 * the page's height to its width: a page not drawn yet stands in at A4's. */
async function findText(pdf: PDFDocumentProxy, text: string): Promise<{ page: number; top: number; shape: number } | null> {
  const pages: { runs: PageRun[]; shape: number }[] = [];
  for (const needle of needles(text)) {
    for (let number = 1; number <= pdf.numPages; number += 1) {
      pages[number] ??= await pageRuns(pdf, number);
      const top = findOnPage(pages[number].runs, needle);
      if (top !== null) return { page: number, top, shape: pages[number].shape };
    }
  }
  return null;
}

/** Scrolls to the place asked for, once per place: a preview laid out again after an edit keeps
 * where the reader is. A place given as text (a Word match) is found in the rendered pages, since
 * a paragraph's number says nothing about the page it lands on. */
function useOpenAt(pdf: PDFDocumentProxy | undefined, scroll: RefObject<HTMLDivElement | null>, at: FilePlace | undefined, setActive: (page: number) => void) {
  const asked = at?.page || at?.text ? `${at.page ?? 0}:${at.asked ?? 0}` : "";
  const text = at?.text;
  const opened = useRef("");
  useLayoutEffect(() => {
    const root = scroll.current;
    if (!pdf || !root || !asked || opened.current === asked) return;
    opened.current = asked;
    let live = true;
    const go = (wanted: number, top = 0, shape = 0) => {
      const number = Math.min(wanted, pdf.numPages);
      const page = root.querySelector<HTMLElement>(`[data-word-page="${number}"]`);
      if (!live || !page) return;
      const above = top ? 48 : 0;
      root.scrollTop += page.getBoundingClientRect().top - root.getBoundingClientRect().top + top * page.offsetWidth * shape - above;
      setActive(number);
    };
    const wanted = Number(asked.split(":")[0]);
    if (wanted) go(wanted);
    else if (text) void findText(pdf, text).then((found) => found && go(found.page, found.top, found.shape)).catch(() => undefined);
    return () => { live = false; };
  }, [pdf, asked, text, scroll, setActive]);
}

export default function WordPreview({ threadId, path, at }: { threadId: string; path: string; at?: FilePlace }) {
  const [zoom, setZoom] = useState("fit");
  const [active, setActive] = useState(1);
  const [width, setWidth] = useState(640);
  const [zoomMenu, setZoomMenu] = useState<DOMRect | null>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const restore = useRef<{ page: number; offset: number }>(null);
  const query = new URLSearchParams({ path, thread_id: threadId });
  const keepPosition = () => {
    const root = scroll.current;
    const page = root?.querySelector<HTMLElement>(`[data-word-page="${active}"]`);
    if (root && page) restore.current = { page: active, offset: root.getBoundingClientRect().top - page.getBoundingClientRect().top };
  };
  const { pdf, fileRevision, error, hasTrackedChanges, retry } = useWordPreview(query, keepPosition);
  useViewerContent(threadId, path, pdf, fileRevision);
  const pages = pdf?.numPages ?? 0;
  const fitWidth = Math.max(width - 48, 100);

  useEffect(() => {
    const element = scroll.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useLayoutEffect(() => {
    const root = scroll.current;
    const saved = restore.current;
    if (!pdf || !root || !saved) return;
    const number = Math.min(saved.page, pdf.numPages);
    const page = root.querySelector<HTMLElement>(`[data-word-page="${number}"]`);
    if (page) root.scrollTop += page.getBoundingClientRect().top - root.getBoundingClientRect().top + saved.offset;
    restore.current = null;
    setActive(number);
  }, [pdf]);

  useOpenAt(pdf, scroll, at, setActive);

  const pageAtTop = () => {
    const root = scroll.current;
    if (!root) return;
    const page = root.scrollTop > 0 && root.scrollHeight - root.scrollTop <= root.clientHeight + 2
      ? root.querySelector<HTMLElement>(`[data-word-page="${pages}"]`)
      : Array.from(root.querySelectorAll<HTMLElement>("[data-word-page]"))
        .find((element) => element.getBoundingClientRect().bottom > root.getBoundingClientRect().top + 32);
    if (page) setActive(Number(page.dataset.wordPage));
  };
  const current = Math.min(active, pages);
  return (
    <div className="relative flex h-full min-h-0 flex-col">
      {hasTrackedChanges && <p className="shrink-0 px-4 py-2 text-sm text-[var(--muted)]">
        {filesCopy("changes")}
      </p>}
      <div ref={scroll} onScroll={pageAtTop} className="min-h-0 flex-1 overflow-auto bg-[var(--card-bg)]">
        {!pdf && !error && <p role="status" className="p-6 text-center text-sm text-[var(--muted)]">{filesCopy("wordLoading")}</p>}
        {error && <div role="alert" className="flex items-center justify-center gap-3 p-4 text-sm text-[var(--muted)]">
          <span>{error}</span><button type="button" className={`${control} border border-[var(--border)]`} onClick={retry}>{filesCopy("retry")}</button>
        </div>}
        {pdf && (
          <div className="flex w-max min-w-full flex-col items-center gap-5 p-6" key={pdf.fingerprints.join(":")}>
            {Array.from({ length: pages }, (_, i) => <WordPage key={i} pdf={pdf} number={i + 1} zoom={zoom} fitWidth={fitWidth} />)}
          </div>
        )}
      </div>
      {/* Pages turn by scrolling; the controls float over the page instead of taking a row. Opening
          the file in Word is in the menu under its name in the panel's header. */}
      <div className="absolute bottom-4 left-1/2 flex -translate-x-1/2 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg)] p-1 text-sm shadow-[0_2px_10px_rgba(0,0,0,0.08)]">
        {pages > 0 && <span aria-live="polite" className="px-2 tabular-nums text-[var(--muted)]">
          <span aria-hidden="true">{formatNumber(current)} / {formatNumber(pages)}</span><span className="sr-only">{filesCopy("pagePosition", { number: formatNumber(current), total: formatNumber(pages) })}</span>
        </span>}
        <button type="button" aria-haspopup="menu" aria-expanded={!!zoomMenu} aria-label={filesCopy("zoomLabel", { zoom: zoomLabel(zoom) })}
          className={`${control} flex items-center gap-1.5 tabular-nums`}
          onClick={(event) => setZoomMenu(event.currentTarget.getBoundingClientRect())}>
          {zoomLabel(zoom)}<ChevronDownIcon className="h-3.5 w-3.5 text-[var(--muted)]" />
        </button>
      </div>
      {zoomMenu && <SlideMenu anchor={zoomMenu} label={filesCopy("zoom")} width={160} align="left" above onClose={() => setZoomMenu(null)}
        entries={ZOOMS.map((level) => ({ label: zoomLabel(level), checked: level === zoom, onSelect: () => setZoom(level) }))} />}
    </div>
  );
}
