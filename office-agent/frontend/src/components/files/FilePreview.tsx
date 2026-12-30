import { filesCopy } from "../../lib/filesCopy";
import { formatNumber } from "../../lib/i18n";
import { lazy, Suspense, useContext, useEffect, useState } from "react";
import { useViewerContent, ViewerAdopted } from "../../lib/useOpenFile";
import { type FileKind, type FileRef, looksBinary, MAX_TEXT_BYTES, rawUrl, readsText, splitCsv } from "../../lib/workspaceFiles";
import { DocumentSkeleton } from "../Skeleton";

type MarkdownModule = typeof import("../Markdown");
// Held once loaded so a later file renders it directly: React.lazy suspends on every new mount,
// and React holds a revealed fallback for about 300 ms, which showed as a flash before the page.
let markdownModule: MarkdownModule | undefined;
const loadMarkdown = () => import("../Markdown").then((m) => (markdownModule = m));
const Markdown = lazy(() => loadMarkdown().then((m) => ({ default: m.Markdown })));
// CodeMirror and its languages load with the first file shown as code, not with the app.
const SpreadsheetPreview = lazy(() => import("../SpreadsheetPreview"));
const CodeView = lazy(() => import("./CodeView"));
const PresentationPreview = lazy(() => import("./PresentationPreview"));
const DocFileReading = lazy(() => import("../doc").then((m) => ({ default: m.DocFileReading })));
const WordPreview = lazy(() => import("./WordPreview"));

type Loaded = { text: string } | { error: "missing" | "readError" } | { tooBig: true } | { binary: true } | null;

async function loadText(url: string): Promise<Loaded> {
  const res = await fetch(url);
  if (res.status === 415) return { binary: true };
  if (!res.ok) return { error: res.status === 404 ? "missing" : "readError" };
  // Converted text can be longer than its file, which the server has already found short enough.
  if (!res.headers.has("X-Decoded-From") && Number(res.headers.get("content-length") ?? 0) > MAX_TEXT_BYTES) {
    void res.body?.cancel();
    return { tooBig: true };
  }
  const text = await res.text();
  return looksBinary(text) ? { binary: true } : { text };
}

const note = "flex h-full items-center justify-center px-6 text-center text-sm text-[var(--muted)]";
const loading = () => <DocumentSkeleton label={filesCopy("loading")} />;

type FrameProps = { frameRef?: React.Ref<HTMLIFrameElement> };

function PdfPreview({ threadId, path, title, url, frameRef }: FrameProps & { threadId: string; path?: string; title: string; url: string }) {
  const [pdf, setPdf] = useState<{ src: string; revision: string } | null>();
  useViewerContent(threadId, path, pdf, pdf?.revision);

  // Keep the iframe and composer on the same response until the tab is reopened.
  // Looking up the path on iframe load can already see a replacement file.
  useEffect(() => {
    const request = new AbortController();
    let src: string | undefined;
    async function load() {
      const response = await fetch(url, { signal: request.signal, cache: "no-store" });
      if (!response.ok) throw new Error("PDF unavailable");
      const bytes = await response.arrayBuffer();
      const hash = await crypto.subtle.digest("SHA-256", bytes);
      if (request.signal.aborted) return;
      const revision = Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, "0")).join("");
      src = URL.createObjectURL(new Blob([bytes], { type: "application/pdf" }));
      setPdf({ src, revision });
    }
    void load().catch(() => { if (!request.signal.aborted) setPdf(null); });
    return () => {
      request.abort();
      if (src) URL.revokeObjectURL(src);
    };
  }, [url]);

  if (pdf === undefined) return loading();
  if (!pdf) return <p role="alert" className={note}>{filesCopy("pdfError")}</p>;
  return <iframe ref={frameRef} title={title} src={pdf.src} className="h-full w-full border-0" />;
}

/** One file as the panel shows it: drawn (`preview`) or as highlighted source. */
export function FilePreview({
  threadId,
  file,
  kind,
  path,
  source,
  wrap,
  refreshKey,
  fallback,
  frameRef,
}: FrameProps & {
  threadId: string;
  file: FileRef;
  kind: FileKind;
  path?: string;
  source: boolean;
  /** Long lines of source wrap instead of scrolling sideways. */
  wrap: boolean;
  refreshKey: string;
  /** What to offer for a file that has no preview here. */
  fallback: React.ReactNode;
}) {
  const adopt = useContext(ViewerAdopted);
  const ready = () => { if (path) adopt?.(threadId, path); };
  const url = rawUrl(threadId, file);
  const [loaded, setLoaded] = useState<Loaded>(null);
  useViewerContent(threadId, path, loaded && "text" in loaded ? loaded : undefined);
  const needsText = readsText(kind) && (source || kind !== "html" && kind !== "svg");

  useEffect(() => {
    if (!needsText) return;
    // The renderer's chunk loads beside the text, so the page appears once, already rendered.
    const renderer = kind === "markdown" && !source && !markdownModule ? loadMarkdown().catch(() => undefined) : undefined;
    let cancelled = false;
    // Excel saves a CSV in the system's own encoding, which only the server reads as the app does.
    void Promise.all([loadText(kind === "csv" ? `${url}?decoded=true` : url), renderer]).then(([text]) => text)
      .catch((): Loaded => ({ error: "readError" }))
      .then((result) => !cancelled && setLoaded(result));
    return () => {
      cancelled = true;
    };
  }, [url, needsText, refreshKey, kind, source]);

  // The key makes a changed file load again instead of keeping the browser's copy of the page.
  const fresh = `${url}${url.includes("?") ? "&" : "?"}v=${encodeURIComponent(refreshKey)}`;
  if (!source && (kind === "image" || kind === "svg")) {
    return (
      <div className="files-checker flex h-full items-center justify-center overflow-auto p-6">
        <img src={fresh} onLoad={ready} alt={file.path} className="max-h-full max-w-full object-contain" />
      </div>
    );
  }
  if (!source && kind === "html") {
    return <iframe ref={frameRef} title={file.path} src={fresh} onLoad={ready} sandbox="allow-same-origin" className="h-full w-full border-0 bg-white" />;
  }
  if (kind === "pptx" && path) return <Suspense fallback={loading()}>
    <PresentationPreview threadId={threadId} path={path} revision={refreshKey} />
  </Suspense>;
  if (kind === "xlsx" && path) return <Suspense fallback={loading()}>
    <SpreadsheetPreview threadId={threadId} path={path} refreshKey={refreshKey} />
  </Suspense>;
  if (kind === "pdf") return <PdfPreview frameRef={frameRef} key={url} threadId={threadId} path={path} title={file.path} url={url} />;
  if (kind === "docx" && path) return <Suspense fallback={loading()}><WordPreview key={path} threadId={threadId} path={path} /></Suspense>;
  if (!readsText(kind)) return <div className={note}>{fallback}</div>;
  if (!loaded) return loading();
  if ("error" in loaded) return <div className={note}>{filesCopy(loaded.error)}</div>;
  if ("tooBig" in loaded) return <div className={note}>{fallback}<br />{filesCopy("tooLarge")}</div>;
  if ("binary" in loaded) return <div className={note}>{fallback}</div>;
  if (!source && kind === "markdown") {
    const markdown = <div className="h-full overflow-auto px-8 py-6">
      {markdownModule ? <div className="plan-doc"><markdownModule.Markdown text={loaded.text} /></div> : <Suspense fallback={null}>
        <div className="plan-doc"><Markdown text={loaded.text} /></div>
      </Suspense>}
    </div>;
    return path && /^\uFEFF?[ \t]*---[ \t]*\r?\n/.test(loaded.text)
      ? <Suspense fallback={loading()}><DocFileReading threadId={threadId} path={path} revision={refreshKey} markdown={markdown} /></Suspense>
      : markdown;
  }
  if (!source && kind === "csv") return <CsvTable text={loaded.text} tabs={/\.tsv$/i.test(file.path)} />;
  return (
    <Suspense fallback={loading()}>
      <CodeView text={loaded.text} name={file.path} wrap={wrap} />
    </Suspense>
  );
}

function CsvTable({ text, tabs }: { text: string; tabs: boolean }) {
  const [head, ...rows] = splitCsv(text, tabs ? "\t" : ",");
  if (!head) return <div className={note}>{filesCopy("emptyFile")}</div>;
  const cell = "max-w-[320px] truncate border-b border-r border-[var(--border)] px-3 py-1.5";
  return (
    <div className="h-full overflow-auto">
      <table className="border-separate border-spacing-0 text-[13px]">
        <thead className="sticky top-0 bg-[var(--card-bg)]">
          <tr>{head.map((name, i) => <th key={i} className={`${cell} text-left font-medium`}>{name}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, r) => (
            <tr key={r}>{Array.from({ length: Math.max(head.length, row.length) }, (_, i) =>
              <td key={i} title={row[i]} className={cell}>{row[i] ?? ""}</td>)}</tr>
          ))}
        </tbody>
      </table>
      {rows.length >= 999 && <p className="px-3 py-2 text-xs text-[var(--muted)]">{filesCopy("firstRows", { limit: formatNumber(1000) })}</p>}
    </div>
  );
}
