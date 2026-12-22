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

/** The viewer panel's content: a deck in the Slides panel, a Doc in the Doc editor. */
export function ViewerPanel({
  threadId,
  path,
  at,
  refreshKey,
  draft,
  onSendComment,
  onFileChanged,
  busy = false,
  items = [],
  generated,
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
  /** The conversation's log: the slide pages written so far show until the deck is built from them. */
  items?: Parameters<typeof draftPages>[0];
}) {
  const { controls, headerProps } = useDockPanel();
  const [menu, setMenu] = useState<DOMRect | null>(null);
  // Word and Excel files are shown, not edited: what can be done to the file (open it in its
  // program, show it in its folder) is in the menu under its name, as in the Slides panel.
  const notice = documentNotice(items, path);
  const header = isDocx(path) || isXlsx(path) ? <>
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
  </> : null;
  if (isDocx(path)) {
    return <Suspense fallback={null}>
      <div className="flex h-full min-h-0 flex-col">
        {header}
        <div className="min-h-0 flex-1"><WordPreview key={path} threadId={threadId} path={path} at={at} /></div>
      </div>
    </Suspense>;
  }
  if (isXlsx(path)) {
    return <div className="flex h-full min-h-0 min-w-0 flex-col">
      {header}
      <div className="min-h-0 flex-1">
        <Suspense fallback={null}>
          <SpreadsheetPreview key={path} path={path} threadId={threadId} refreshKey={refreshKey} at={at} />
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
