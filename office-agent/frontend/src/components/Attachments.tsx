import { chat } from "../lib/chatCopy";
import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AnnotateEntry } from "./ImageAnnotator";
import { ChevronDownIcon, CloseIcon } from "./icons";

import { type AttachmentView } from "../lib/attachments";
import { copyImage } from "../lib/copyImage";
import { DIALOG_INSET_CLASS } from "../lib/titleBar";

const SpreadsheetPreview = lazy(() => import("./SpreadsheetPreview"));
const WordPreview = lazy(() => import("./files").then((m) => m.loadWordPreview()));
// Loaded with the menu: the artifacts feature reaches the panels, which a message bubble does not need.
const PanelFileMenu = lazy(() => import("./artifacts").then((m) => ({ default: m.PanelFileMenu })));

/** `look` tells one opening from the next: the page keeps a picture it already drew for the same
 * address, and the file may have been edited since. */
function pdfPageUrl(path: string, threadId: string, page: number, width: number, look?: number): string {
  const query = new URLSearchParams({ path, page: String(page), width: String(width) });
  if (look) query.set("look", String(look));
  if (threadId) query.set("thread_id", threadId);
  return `/api/attachment/pdf/page?${query}`;
}

function extensionLabel(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot + 1).toUpperCase() : "FILE";
}

function thumbnailSrc(view: AttachmentView, threadId: string): string | null {
  if (view.kind === "image") return view.src;
  if (view.kind === "pdf") return pdfPageUrl(view.path, threadId, 1, 360);
  return null;
}

interface MenuAt {
  x: number;
  y: number;
}

const MENU_ITEM = "flex w-full items-center justify-between gap-8 px-5 py-2 text-left text-[15px] hover:bg-[var(--card-bg)]";

/** Right-click menu of an image or a PDF's page. Other files have none. */
function ImageMenu({ at, src, onClose, inline }: { inline?: boolean; at: MenuAt; src: string; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (event: Event) => {
      if (event instanceof MouseEvent && ref.current?.contains(event.target as Node)) return;
      onClose();
    };
    const key = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("mousedown", close);
    window.addEventListener("blur", close);
    window.addEventListener("keydown", key);
    window.addEventListener("scroll", close, true);
    return () => {
      window.removeEventListener("mousedown", close);
      window.removeEventListener("blur", close);
      window.removeEventListener("keydown", key);
      window.removeEventListener("scroll", close, true);
    };
  }, [onClose]);

  const hasSelection = (window.getSelection()?.toString() ?? "") !== "";
  const address = src.startsWith("data:") ? null : new URL(src, window.location.href).href;
  const run = (work: () => void | Promise<void>) => () => {
    onClose();
    void Promise.resolve(work()).catch(() => {});
  };
  const content = (
    <div
      ref={ref}
      role="menu"
      className="fixed z-[60] min-w-[17rem] rounded-2xl border border-[var(--border)] bg-[var(--panel-bg)] py-2 shadow-[var(--shadow)]"
      style={{ left: Math.min(at.x, window.innerWidth - 280), top: Math.min(at.y, window.innerHeight - 220) }}
      onClick={(e) => e.stopPropagation()}
      onContextMenu={(e) => e.preventDefault()}
    >
      <button type="button" role="menuitem" className={MENU_ITEM} onClick={run(() => copyImage(src))}>
        {chat("copyImage")}
      </button>
      {address && (
        <button type="button" role="menuitem" className={MENU_ITEM} onClick={run(() => navigator.clipboard.writeText(address))}>
          {chat("copyAddress")}
        </button>
      )}
      <div className="my-2 border-t border-[var(--border)]" />
      <button
        type="button"
        role="menuitem"
        disabled={!hasSelection}
        className={`${MENU_ITEM} disabled:text-[var(--muted)] disabled:hover:bg-transparent`}
        onClick={run(() => navigator.clipboard.writeText(window.getSelection()?.toString() ?? ""))}
      >
        {chat("copy")} <span className="text-[var(--muted)]">Ctrl+C</span>
      </button>
      <div className="my-2 border-t border-[var(--border)]" />
      <button type="button" role="menuitem" className={MENU_ITEM} onClick={run(() => {
          document.execCommand("selectAll");
        })}>
        {chat("selectAll")} <span className="text-[var(--muted)]">Ctrl+A</span>
      </button>
    </div>
  );
  return inline ? content : createPortal(content, document.body);
}

/** One attached file in a row of them: a picture for an image or a PDF's
 * first page, a name and a type for anything else. Click shows it; the × on
 * hover removes it. */
export function AttachmentCard({
  view,
  threadId,
  onOpen,
  onRemove,
}: {
  view: AttachmentView;
  threadId: string;
  onOpen: () => void;
  onRemove?: () => void;
}) {
  const [menu, setMenu] = useState<MenuAt | null>(null);
  const thumbnail = thumbnailSrc(view, threadId);
  return (
    <div className="group relative h-[132px] w-[132px] shrink-0">
      <button
        type="button"
        title={view.name}
        aria-label={chat("open", { file: view.name })}
        className="relative block h-full w-full overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--bg)] text-left hover:border-[var(--muted)]"
        onClick={onOpen}
        onContextMenu={(e) => {
          e.preventDefault();
          if (thumbnail) setMenu({ x: e.clientX, y: e.clientY });
        }}
      >
        {thumbnail ? (
          <img src={thumbnail} alt={view.name} className="h-full w-full object-cover object-top" draggable={false} />
        ) : (
          <span className="line-clamp-3 break-all px-3.5 pt-3 text-[15px] leading-snug">{view.name}</span>
        )}
        {view.kind !== "image" && (
          <span
            className={`absolute bottom-2.5 left-2.5 rounded-md px-2 py-0.5 text-xs font-medium ${
              view.kind === "pdf"
                ? "border border-[var(--border)] bg-[var(--bg)]/90 text-[var(--fg)]"
                : "bg-[var(--card-bg)] text-[var(--muted)]"
            }`}
          >
            {view.kind === "pdf" ? "PDF" : extensionLabel(view.name)}
          </span>
        )}
      </button>
      {onRemove && (
        <button
          type="button"
          aria-label={chat("remove", { file: view.name })}
          className="absolute right-1.5 top-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-black/60 text-xs text-white opacity-0 hover:bg-black/80 group-hover:opacity-100 focus-visible:opacity-100"
          onClick={onRemove}
        >
          ×
        </button>
      )}
      {menu && thumbnail && <ImageMenu at={menu} src={thumbnail} onClose={() => setMenu(null)} />}
    </div>
  );
}

const attachmentFrame = (kind: AttachmentView["kind"]) =>
  kind === "xlsx" ? "h-full w-full max-w-6xl" : kind === "docx" ? "h-full w-full max-w-5xl" : kind === "file" ? "min-h-[26rem] w-full max-w-[40rem]" : "w-full max-w-[34rem]";

/** The file's name; a Word document's "Open in Word" is in the menu under it, as in the viewer panel. */
function AttachmentTitle({ view, threadId }: { view: AttachmentView; threadId: string }) {
  const [fileMenu, setFileMenu] = useState<DOMRect | null>(null);
  if (view.kind !== "docx") return <h2 className="min-w-0 break-words text-2xl font-semibold leading-tight">{view.name}</h2>;
  return (
    <h2 className="min-w-0 text-2xl font-semibold leading-tight">
      <button type="button" aria-haspopup="menu" aria-expanded={!!fileMenu}
        className="-mx-1.5 flex min-w-0 items-center gap-1.5 rounded-lg px-1.5 text-left hover:bg-[var(--card-bg)]"
        onClick={(event) => setFileMenu(event.currentTarget.getBoundingClientRect())}>
        <span className="break-words">{view.name}</span>
        <ChevronDownIcon className="h-5 w-5 shrink-0 text-[var(--muted)]" />
      </button>
      {fileMenu && (
        <Suspense fallback={null}><PanelFileMenu anchor={fileMenu} threadId={threadId} path={view.path} onClose={() => setFileMenu(null)} /></Suspense>
      )}
    </h2>
  );
}

function usePdfPages(view: AttachmentView, threadId: string, initialPage?: number) {
  const [pages, setPages] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (view.kind !== "pdf") return;
    let cancelled = false;
    const query = new URLSearchParams({ path: view.path });
    if (threadId) query.set("thread_id", threadId);
    fetch(`/api/attachment/pdf?${query}`)
      .then((res) => res.json() as Promise<{ pages?: number; error?: string }>)
      .then((data) => {
        if (cancelled) return;
        if (initialPage !== undefined && (!Number.isInteger(initialPage) || initialPage < 1 || initialPage > (data.pages ?? 0))) {
          setError(data.error ?? chat("unavailablePage"));
        } else if (data.pages) setPages(data.pages);
        else setError(data.error ?? chat("noPdf"));
      })
      .catch(() => !cancelled && setError(chat("noPdf")));
    return () => {
      cancelled = true;
    };
  }, [view, threadId, initialPage]);

  // Keep the preview bounded even for a match beyond the first fifty pages.
  const start = Math.max(1, Math.min((initialPage ?? 1) - 24, (pages ?? 0) - 49));
  const failed = () => {
    setPages(null);
    setError(chat("loadPage"));
  };
  return { pages, start, error, failed };
}

function PdfModal({ children, className, ...props }: React.ComponentPropsWithoutRef<"dialog">) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    // Let the browser make the background inert and restore the opener before unmount.
    dialog.showModal();
    return () => dialog.close();
  }, []);

  const cycleFocus = (event: React.KeyboardEvent<HTMLDialogElement>) => {
    if (event.key !== "Tab") return;
    const stops = event.currentTarget.querySelectorAll<HTMLElement>("button:enabled, [tabindex='0']");
    const first = stops[0];
    const last = stops[stops.length - 1];
    if (document.activeElement === (event.shiftKey ? first : last)) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus({ preventScroll: true });
    }
  };

  return (
    <dialog
      {...props}
      ref={ref}
      className={`${className} m-0 h-full w-full max-h-none max-w-none border-0 text-inherit backdrop:bg-transparent`}
      onKeyDown={cycleFocus}
    >
      {children}
    </dialog>
  );
}

/** A file shown on its own: the picture or the pages when it has them, and a
 * plain line when it can't be shown here. */
export function AttachmentDialog({
  view,
  threadId,
  onClose,
  onAnnotated,
  initialPage,
}: {
  initialPage?: number;
  view: AttachmentView;
  threadId: string;
  onClose: () => void;
  /** Given where a picture about to be sent can be drawn on: the marked copy is handed here. */
  onAnnotated?: (dataUrl: string) => void;
}) {
  const { pages, start, error, failed } = usePdfPages(view, threadId, initialPage);
  const [look] = useState(() => Date.now());
  const [menu, setMenu] = useState<{ at: MenuAt; src: string } | null>(null);

  const pdf = view.kind === "pdf";
  const Frame = pdf ? PdfModal : "div";
  useEffect(() => {
    if (pdf) return;
    const key = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [onClose, pdf]);

  const showable = view.kind !== "file";
  const imageProps = (src: string, alt: string) => ({
    src,
    alt,
    draggable: false,
    onContextMenu: (e: React.MouseEvent) => {
      e.preventDefault();
      setMenu({ at: { x: e.clientX, y: e.clientY }, src });
    },
  });

  return createPortal(
    <Frame
      className={`fixed inset-0 z-50 flex items-center justify-center bg-black/40 ${DIALOG_INSET_CLASS}`}
      aria-label={pdf ? view.name : undefined}
      onClick={onClose}
      onCancel={pdf ? onClose : undefined}
    >
      <div
        role={pdf ? undefined : "dialog"}
        aria-label={pdf ? undefined : view.name}
        className={`flex max-h-full flex-col overflow-hidden rounded-3xl bg-[var(--panel-bg)] shadow-[var(--shadow)] ${attachmentFrame(view.kind)}`}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4 px-7 pb-3 pt-6">
          <AttachmentTitle view={view} threadId={threadId} />
          {view.kind === "image" && onAnnotated && <AnnotateEntry src={view.src} onSaved={(dataUrl) => { onAnnotated(dataUrl); onClose(); }} />}
          <button
            type="button"
            aria-label={chat("close")}
            autoFocus={!pdf}
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[var(--border)] hover:bg-[var(--card-bg)]"
            onClick={onClose}
          >
            <CloseIcon className="h-5 w-5" />
          </button>
        </div>
        <div tabIndex={pdf ? 0 : undefined} className={`min-h-0 flex-1 ${view.kind === "docx" ? "overflow-hidden" : "overflow-y-auto px-7 pb-7"} ${showable ? "" : "flex items-center justify-center"}`}>
          {view.kind === "docx" && <Suspense fallback={<p className="p-6 text-sm">{chat("previewLoading")}</p>}><WordPreview key={view.path} threadId={threadId} path={view.path} /></Suspense>}
          {view.kind === "image" && (
            <img {...imageProps(view.src, view.name)} className="mx-auto max-h-[70vh] max-w-full rounded-lg object-contain" />
          )}
          {view.kind === "pdf" && (
            <>
              {error && <p role="alert" className="py-10 text-center text-sm text-[var(--muted)]">{initialPage !== undefined && chat("failPage", { page: initialPage })}{error}</p>}
              {!error && pages === null && <p className="py-10 text-center text-sm text-[var(--muted)]">{chat("loading")}</p>}
              {pages !== null && (
                <div className="flex flex-col items-center gap-4">
                  {Array.from({ length: Math.min(pages, 50) }, (_, i) => (
                    <img
                      key={i}
                      {...imageProps(pdfPageUrl(view.path, threadId, start + i, 900, look), chat("page", { page: start + i }))}
                      loading={start + i === initialPage ? "eager" : "lazy"}
                      onLoad={start + i === initialPage ? (event) => event.currentTarget.scrollIntoView({ block: "start" }) : undefined}
                      onError={start + i === initialPage ? failed : undefined}
                      style={initialPage ? { aspectRatio: "auto 3 / 4" } : undefined}
                      className="w-full max-w-[26rem] rounded-lg border border-[var(--border)] shadow-sm"
                    />
                  ))}
                  <p className="text-sm text-[var(--muted)]">
                    {chat("pages", { count: pages })}
                    {pages > 50 ? chat("pagesShown", { start, end: start + 49 }) : ""}
                  </p>
                </div>
              )}
            </>
          )}
          {view.kind === "xlsx" && <Suspense fallback={null}><SpreadsheetPreview key={view.path} path={view.path} threadId={threadId} /></Suspense>}
          {view.kind === "file" && (
            <p className="text-[15px]">{chat("noPreview")}</p>
          )}
        </div>
      </div>
      {menu && <ImageMenu inline={pdf} at={menu.at} src={menu.src} onClose={() => setMenu(null)} />}
    </Frame>,
    document.body,
  );
}
