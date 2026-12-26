import { lazy, Suspense, useState } from "react";
import type { LiveDoc } from "../lib/docDrafts";
import { DraftPages, draftPages, type DraftPage, type GeneratedDeck } from "../lib/draftPages";
import type { CommentLink } from "../lib/slideComments";
import { isPptx } from "../lib/slides";
import { isDesignCanvas } from "../lib/designCanvas";
import { isDesign, isDocMarkdown, isDocx, isXlsx, type FilePlace } from "../lib/viewers";
import { SaveNoticeLine } from "./SaveNoticeLine";
import { documentNotice } from "../lib/saveNotice";
import { filesCopy } from "../lib/filesCopy";
import { fileTitle } from "../lib/fileMentions";
import { PanelFileMenu, PanelTitleButton } from "./artifacts";
import { DesignPanel } from "./DesignPanel";
import { useDockPanel } from "./dock";
import { SlidesPanel } from "./slides";

// The editor and the canvas load when a document or a canvas is first opened, not with the app.
const DesignCanvasPanel = lazy(() => import("./design").then((m) => ({ default: m.DesignCanvasPanel })));
const SpreadsheetPreview = lazy(() => import("./SpreadsheetPreview"));
const WordPreview = lazy(() => import("./files").then((m) => m.loadWordPreview()));
const DocPanel = lazy(() => import("./doc").then((m) => ({ default: m.DocPanel })));

const NO_DRAFTS: DraftPage[] = [];

/** Word and Excel share a read-only preview header. The other viewers own their controls. */
export function ViewerPanel({
  threadId, path, at, refreshKey, draft, generated, items = [], busy = false, onSendComment, onFileChanged,
}: {
  threadId: string;
  path: string;
  /** The page, slide or cell to open the file at. */
  at?: FilePlace;
  refreshKey: string;
  draft?: LiveDoc;
  generated?: GeneratedDeck;
  onSendComment?: (text: string, link?: CommentLink) => void;
  /** The file was renamed (its new path) or deleted (null) from the menu under its name. */
  onFileChanged?: (path: string | null) => void;
  /** coscribe is in the middle of a turn, so the file may be half written. */
  busy?: boolean;
  /** The thread log supplies the last save receipt and in-progress slide pages. */
  items?: Parameters<typeof draftPages>[0];
}) {
  const { controls, headerProps } = useDockPanel();
  const [menu, setMenu] = useState<DOMRect | null>(null);
  if (isDocx(path) || isXlsx(path)) {
    const notice = documentNotice(items, path);
    return <div className="flex h-full min-h-0 min-w-0 flex-col">
      <div className="flex h-12 min-w-0 shrink-0 items-center gap-2 border-b border-[var(--border)] px-3" {...headerProps}>
        <PanelTitleButton title={fileTitle(path)} path={path} onMenu={setMenu} />
        <div className="flex-1" />
        {controls}
      </div>
      {notice && <div className="shrink-0 px-4 py-1">
        <p className="text-xs leading-4 text-[var(--muted)]">{filesCopy("saveLastScope")}</p>
        <SaveNoticeLine label={filesCopy("saveLast")} notice={notice} />
      </div>}
      {menu && <PanelFileMenu anchor={menu} threadId={threadId} path={path} onFileChanged={onFileChanged} onClose={() => setMenu(null)} />}
      <div className="min-h-0 flex-1">
        <Suspense fallback={null}>
          {isDocx(path)
            ? <WordPreview key={path} threadId={threadId} path={path} at={at} />
            : <SpreadsheetPreview key={path} path={path} threadId={threadId} refreshKey={refreshKey} at={at} />}
        </Suspense>
      </div>
    </div>;
  }
  if (isPptx(path)) {
    return (
      <DraftPages.Provider value={busy ? draftPages(items, path) : NO_DRAFTS}>
        <SlidesPanel threadId={threadId} path={path} at={at} writing={generated?.writing} refreshKey={generated ? `build:${generated.revision}` : refreshKey} onSendComment={onSendComment} onFileChanged={onFileChanged} />
      </DraftPages.Provider>
    );
  }
  if (isDocMarkdown(path)) {
    return (
      <Suspense fallback={null}>
        <DocPanel key={JSON.stringify([threadId, path])} threadId={threadId} path={path} refreshKey={refreshKey} draft={draft} onFileChanged={onFileChanged} onAsk={onSendComment} />
      </Suspense>
    );
  }
  if (isDesignCanvas(path)) {
    return (
      <Suspense fallback={null}>
        <DesignCanvasPanel threadId={threadId} path={path} refreshKey={refreshKey} onFileChanged={onFileChanged} />
      </Suspense>
    );
  }
  if (isDesign(path)) {
    return <DesignPanel threadId={threadId} path={path} refreshKey={refreshKey} onFileChanged={onFileChanged} onSend={onSendComment} busy={busy} />;
  }
  return null;
}
