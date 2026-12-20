import { pictureInput } from "./slidePictures";
import { PreviewHover } from "./SlideGuides";
import { useCallback, useContext, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { threadFileUrl } from "../../lib/rest";
import {
  saveBlob,
  slideExport,
  stepZoom,
  type SlideDeck,
  type SlideExport,
  type SlideInfo,
} from "../../lib/slides";
import { useDockPanel } from "../dock";
import { ExternalLinkIcon } from "../icons";
import { DraftPages } from "../../lib/draftPages";
import { fileTitle } from "../../lib/fileMentions";
import type { CommentLink } from "../../lib/slideComments";
import type { FilePlace } from "../../lib/viewers";
import { SlideComments, useSlideComments, type CommentStart } from "./SlideComments";
import { NativeSlideEditor, type NativeControls } from "./NativeSlideEditor";
import { SlideRecovery, slideWriter } from "./SlideRecovery";
import { SlideEditor } from "./SlideEditor";
import { SlideInsertBar } from "./SlideInsertBar";
import { ConfirmDialog } from "../ConfirmDialog";
import { NewSlideDialog } from "./NewSlideDialog";
import { useSlideArranging } from "./useSlideArranging";
import { useSlideDeck } from "./useSlideDeck";
import { useSlideHistory } from "./useSlideHistory";
import { deckEntries, downloadEntries, presentEntries, zoomEntries } from "./slideMenus";
import { PanelFileMenu } from "../artifacts";
import { PanelCommentButton } from "../artifacts";
import { PanelTitleButton } from "../artifacts";
import { setNotes, type Insert } from "../../lib/slideSource";
import { useSlideSaveNotice } from "./useSlideSaveNotice";
import { editSlide, getSlideParts, type SlideSave } from "../../lib/slideEditing";
import { SlideMenu, type MenuEntry } from "./SlideMenu";
import { SlidePresenter } from "./SlidePresenter";
import { SlideProperties } from "./SlideProperties";
import type { EditorSelection } from "./SlideTextProperties";
import { useDesignSystem } from "./useDesignSystem";
import { SlideStage, stageLayout, type SlideEditorKind } from "./SlideStage";
import { SlideHistoryButtons, SlideToolbar } from "./SlideToolbar";
import { SlideFooter, SlideMiniBar, SlideThumbnails, type SlidesView } from "./SlideStrip";

/** From this panel width the properties sit beside the slide instead of below it. */
const PROPERTIES_BESIDE_FROM = 880;

type Menu = { kind: "zoom" | "title" | "present" | "download" | "comments"; anchor: DOMRect };

function useDeckMenu(version?: string | null) {
  const [menu, setMenu] = useState<(Menu & { version?: string | null }) | null>(null);
  const openMenu = (kind: Menu["kind"], anchor: DOMRect) => setMenu({ kind, anchor, version });
  return { menu: menu?.version === version ? menu : null, openMenu, closeMenu: () => setMenu(null) };
}

/** A deck coscribe built, beside the conversation: the slide, its thumbnails, its notes and
 * properties, and all slides at once in Canvas view. A click on the slide starts editing it. */
export function SlidesPanel({
  threadId,
  path,
  at,
  refreshKey,
  onSendComment,
  onFileChanged,
}: {
  threadId: string;
  path: string;
  at?: FilePlace;
  refreshKey: string;
  /** The deck was renamed (its new path) or deleted (null) from its menu. */
  onFileChanged?: (path: string | null) => void;
  /** Sends a comment to coscribe as a message; absent where there is no conversation. */
  onSendComment?: (text: string, link: CommentLink) => void;
}) {
  const [nativeBar, setNativeBar] = useState<HTMLDivElement | null>(null);
  const edits = useEdits(threadId, path, refreshKey);
  const { deck, layoutDeck, editorKey, refreshing, error, notBuilt, open, srcOf } = useSlideDeck(threadId, path, `${refreshKey}.${edits.outside}`, edits.count);
  const comments = useSlideComments(threadId, path, editorKey, edits.saved);
  const design = useDesignSystem(threadId, path);
  const { menu, openMenu, closeMenu } = useDeckMenu(deck?.native?.version ?? deck?.version);
  const { stage, panelWidth, rootRef, stageRef } = useSizes(deck !== null);
  const downloads = useSlideDownloads(threadId, path, srcOf);

  const slides = deck?.slides ?? [];
  const ui = useSlidesUi(slides.length, at, JSON.stringify([threadId, path, editorKey]));
  const { index, view, setCurrent } = ui;
  const savedAt = (at: number, result: SlideSave) => { edits.changed(result); setCurrent(at); };
  const history = useSlideHistory(threadId, path, deck, edits.changed, edits.setProblem, ui.nativeControls, view === "slide");
  const arranging = useSlideArranging({ threadId, path, version: deck?.version ?? null, layoutDeck, onDone: savedAt, onProblem: edits.setProblem });
  const { editor, toolbarRoom, secondRow, fit } = stageLayout(deck, view, stage, slides[index]?.pageSize);
  const locked = editor !== "source";
  const shownZoom = ui.zoom ?? fit;
  const name = path.split(/[\\/]/).pop() ?? path;
  const slide = slides[index];
  const building = useContext(DraftPages).length > 0;
  const beside = panelWidth >= PROPERTIES_BESIDE_FROM;
  const properties = ui.propertiesShown && slide && !locked && (
    <SlideProperties slide={slide} beside={beside} selection={ui.selection} design={design} onEdit={(change) => edits.edit(index, slide.version, change)} loadSource={() => edits.loadSource(index)} />
  );

  return (
    <div
      ref={rootRef} tabIndex={-1}
      className="relative flex h-full min-h-0 flex-col outline-none"
      onKeyDown={(e) => ui.onKey(e, shownZoom, history.step)}
    >
      <PanelTop title={deck?.title ?? fileTitle(path)} path={path} ui={ui} canComment={!locked} history={deck && editor !== "viewer" ? history : null} onMenu={openMenu} />
      {deck && <SlideRecovery key={JSON.stringify([threadId, path])} thread={threadId} path={path} deck={deck} clearNotice={edits.clear} refresh={savedAt} />}
      <DeckNotices notice={deck && !building ? edits.notice : null} changed={deck?.changed ?? false} readOnly={Boolean(deck?.readOnly && !deck.native)} error={shownError(building, deck, [error, edits.problem, downloads.failed, comments.failed])} />
      {(notBuilt || !deck) && building ? (
        <Building name={name} threadId={threadId} />
      ) : notBuilt ? (
        <NotBuilt name={name} onOpen={() => open(false)} />
      ) : (
        <div className="flex min-h-0 flex-1">
          <div className="flex min-w-0 flex-1 flex-col">
            <SlideStage
              ref={stageRef} toolbarRoom={toolbarRoom}
              view={view} slides={slides} current={index}
              zoom={shownZoom}
              srcOf={srcOf}
              onSelect={setCurrent}
              onWheelZoom={(direction) => ui.setZoom(stepZoom(shownZoom, direction))}
              onOpen={ui.openSlide}
              overlay={
                slide && (
                  <SlideLayers at={{ threadId, path, ui, zoom: shownZoom, slide, nativeBar, native: deck?.native, refreshing }} edits={edits} refreshKey={editorKey} readOnly={locked}>
                    <SlideComments
                      threadId={threadId}
                      path={path}
                      deckName={name}
                      slide={slide}
                      slideNumber={index + 1}
                      store={comments}
                      commenting={ui.commenting}
                      showResolved={ui.showResolved}
                      onSend={onSendComment}
                      startAt={ui.commentAt}
                    />
                  </SlideLayers>
                )
              }
            >
              {deck?.native && <div ref={setNativeBar} />}
              <StageControls secondRow={secondRow} ui={ui} editor={editor} count={slides.length} zoom={shownZoom} beside={beside} busy={downloads.busy} onMenu={openMenu} />
            </SlideStage>
            <BelowStage ui={ui} editor={editor} slides={slides} srcOf={srcOf} edits={edits} arranging={arranging} />
            {!beside && properties}
          </div>
          {beside && properties}
        </div>
      )}
      <SlidesOverlays menu={menu} ui={ui} slides={slides} zoom={shownZoom} srcOf={srcOf} onCloseMenu={closeMenu} onStopped={() => rootRef.current?.focus()}
        actions={{ download: (format) => downloads.download(format, index), history }} file={{ threadId, path, onChanged: onFileChanged }} />
    </div>
  );
}

/** Saves made in the panel, which redraw the deck, and what the last one found. */
function useEdits(threadId: string, path: string, refreshKey: string) {
  const [count, setCount] = useState(0);
  // Saves made outside the editor (notes, properties), after which it reads its slide again.
  const [outside, setOutside] = useState(0);
  const { show, notice, clear, problem, setProblem } = useSlideSaveNotice(threadId, path, refreshKey);
  const saved = useCallback((result?: SlideSave, step?: "undo" | "redo" | "discard") => {
    show(result, step);
    setCount((n) => n + 1);
  }, [show]);
  /** The deck changed as a whole (a slide added, moved, deleted): read it and its slides again. */
  const changed = (result: SlideSave, step?: "undo" | "redo" | "discard") => {
    saved(result, step);
    setOutside((n) => n + 1);
  };
  const edit = (index: number, version: string | null | undefined, change: (doc: Document) => void) =>
    void editSlide(threadId, path, index, version ?? null, change, slideWriter(threadId, path, setProblem)).then(
      (done) => {
        setProblem(done.problems[0] ?? null);
        changed(done);
      },
      (e: unknown) => setProblem(e instanceof Error ? e.message : String(e)),
    );
  const loadSource = (index: number) => getSlideParts(threadId, path, index).then((read) => read.source);
  return { count, outside, problem, setProblem, notice, clear, saved, edit, loadSource, changed };
}

/** Over the slide: the editor, then the comments (`children`) above it. */
function SlideLayers({
  at,
  edits,
  refreshKey,
  readOnly,
  children,
}: {
  at: { threadId: string; path: string; ui: ReturnType<typeof useSlidesUi>; zoom: number; slide: SlideInfo; nativeBar: HTMLDivElement | null; native: SlideDeck["native"]; refreshing: boolean };
  edits: ReturnType<typeof useEdits>;
  refreshKey: string;
  readOnly: boolean;
  children: ReactNode;
}) {
  return (
    <>
      {readOnly && at.native && (
        <NativeSlideEditor
          key={JSON.stringify([at.threadId, at.path, at.native.version, at.ui.index])}
          threadId={at.threadId}
          path={at.path}
          toolbar={at.nativeBar}
          deck={at.native}
          refreshing={at.refreshing}
          slide={at.slide}
          index={at.ui.index}
          zoom={at.zoom}
          controls={at.ui.nativeControls}
          clearNotice={edits.clear} refresh={edits.saved}
        />
      )}
      {/* A new editor must not mount against a preview about to be replaced. Keep active typing mounted. */}
      {!at.ui.commenting && !readOnly && (!at.refreshing || at.ui.editing?.index === at.ui.index) && (
        <SlideEditing {...at} refreshKey={refreshKey} onSaved={edits.saved} onProblem={edits.setProblem} />
      )}
      {children}
    </>
  );
}

/** The slide's editor once the slide is clicked; before that, the click that starts it. */
function SlideEditing({
  threadId,
  path,
  slide,
  ui,
  zoom,
  refreshKey,
  onSaved,
  onProblem,
}: {
  threadId: string;
  path: string;
  slide: SlideInfo;
  ui: ReturnType<typeof useSlidesUi>;
  zoom: number;
  refreshKey: string;
  onSaved: (result: SlideSave) => void;
  onProblem: (message: string | null) => void;
}) {
  if (ui.editing?.index !== ui.index) {
    return (
      <div
        aria-label="Edit the slide"
        {...pictureInput(ui.requestInsert)}
        className="absolute inset-0 select-none"
        onPointerDown={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          ui.startEditing({ x: (e.clientX - box.left) / zoom, y: (e.clientY - box.top) / zoom });
        }}
      >
        <PreviewHover key={slide.name} slide={slide} zoom={zoom} />
      </div>
    );
  }
  return (
    <SlideEditor
      key={JSON.stringify([threadId, path, ui.index, refreshKey])}
      {...{ threadId, path, zoom, refreshKey, onSaved, onProblem }}
      index={ui.index}
      pageVersion={slide.version ?? ""}
      svgSize={slide.kind === "page" ? slide.pageSize ?? "" : null}
      firstPoint={ui.editing.point}
      onComment={ui.setCommentAt}
      onSelection={ui.setSelection}
      onMore={() => ui.setPropertiesShown(true)}
      insert={ui.insert}
      onInserted={ui.clearInsert}
      onExit={ui.stopEditing}
    />
  );
}

/** What floats over the stage: the toolbar, and the mini bar when the strip is hidden. */
function StageControls({
  secondRow,
  ui,
  editor,
  count,
  zoom,
  beside,
  busy,
  onMenu,
}: {
  ui: ReturnType<typeof useSlidesUi>;
  editor: SlideEditorKind;
  secondRow: boolean;
  count: number;
  zoom: number;
  beside: boolean;
  busy: boolean;
  onMenu: (kind: Menu["kind"], anchor: DOMRect) => void;
}) {
  return (
    <>
      {ui.view === "slide" && editor === "source" && (
        <SlideInsertBar disabled={count === 0 || ui.commenting} onInsert={ui.requestInsert} />
      )}
      <SlideToolbar
        secondRow={secondRow}
        zoom={zoom}
        propertiesShown={ui.propertiesShown}
        beside={beside}
        onToggleProperties={editor === "native" ? null : editor === "viewer" ? undefined : () => ui.setPropertiesShown((shown) => !shown)}
        onZoomMenu={(anchor) => onMenu("zoom", anchor)}
        onPresentMenu={(anchor) => onMenu("present", anchor)}
        onDownloadMenu={(anchor) => onMenu("download", anchor)}
        busy={busy}
      />
      {ui.view === "slide" && !ui.stripShown && count > 0 && (
        <SlideMiniBar
          current={ui.index}
          count={count}
          notesShown={ui.notesShown}
          onGo={ui.go}
          onToggleNotes={ui.toggleNotes}
          onShowStrip={() => ui.setStripShown(true)}
        />
      )}
    </>
  );
}

function DeckNotices({ changed, readOnly, error, notice }: {
  changed: boolean; readOnly: boolean; error: string | null; notice: ReturnType<typeof useSlideSaveNotice>["notice"];
}) {
  return (
    <>
      {readOnly && (
        <div className="shrink-0 border-t border-[var(--border)] px-4 py-1.5 text-xs text-[var(--muted)]">
          Read-only: The source pages for this presentation are unavailable. Ask Coscribe to change it, or open it in PowerPoint.
        </div>
      )}
      {changed && (
        <div className="shrink-0 border-t border-[var(--border)] px-4 py-1.5 text-xs text-[var(--warning)]">
          The file has changed since Coscribe built it. Review the changes before editing.
        </div>
      )}
      {!error && !changed && !readOnly && notice && (
        <div className="relative h-0 shrink-0">
          <div role="status" aria-label="Slide save" title={notice.detail} className="absolute inset-x-4 top-0 z-20 flex gap-2 text-xs leading-4 text-[var(--muted)]">
            <span className="truncate">{notice.summary}</span>
            {notice.warning && <span className="max-w-[60%] shrink-0 truncate text-[var(--warning)]">{notice.warning}</span>}
          </div>
        </div>
      )}
      {error && (
        <div className="relative h-0 shrink-0">
          <div role="alert" className="absolute inset-x-3 top-1 z-20 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 py-2 text-xs text-[var(--danger)] shadow-md">
            {error}
          </div>
        </div>
      )}
    </>
  );
}

/** Under the stage: the slide's notes, then the bar and the thumbnail strip. */
function BelowStage({
  ui,
  editor,
  slides,
  srcOf,
  edits,
  arranging,
}: {
  ui: ReturnType<typeof useSlidesUi>;
  editor: SlideEditorKind;
  slides: SlideInfo[];
  srcOf: (index: number) => string;
  edits: ReturnType<typeof useEdits>;
  arranging: ReturnType<typeof useSlideArranging>;
}) {
  const slide = slides[ui.index];
  const locked = editor !== "source";
  const onNotes = (text: string) => edits.edit(ui.index, slide?.version, (doc) => setNotes(doc, text));
  return (
    <>
      {arranging.dialog && <NewSlideDialog layouts={arranging.dialog.layouts} onPick={arranging.pick} onClose={arranging.closeDialog} />}
      {arranging.menu && (
        <SlideMenu
          anchor={arranging.menu.anchor}
          label="Slide"
          width={210}
          align="left"
          entries={arranging.menuEntries(arranging.menu.index, slides.length)}
          onClose={() => arranging.setMenu(null)}
        />
      )}
      {ui.notesShown && ui.view === "slide" && slide && <SpeakerNotes key={`${slide.name}:${slide.notes}`} notes={slide.notes} readOnly={locked} onSave={onNotes} />}
      {(ui.view === "canvas" || ui.stripShown) && (
        <SlideFooter
          view={ui.view}
          notesShown={ui.notesShown}
          onView={ui.showView}
          onToggleNotes={ui.toggleNotes}
          onHideStrip={() => ui.setStripShown(false)}
          onNewSlide={editor === "native" ? null : editor === "viewer" ? undefined : () => arranging.openNew(ui.index)}
        >
          {ui.view === "slide" && (
            <SlideThumbnails
              key={arranging.version}
              slides={slides}
              current={ui.index}
              srcOf={srcOf}
              onSelect={ui.setCurrent}
              onMenu={locked ? undefined : (at, anchor) => arranging.setMenu({ index: at, anchor })}
              onMove={locked ? undefined : arranging.move}
            />
          )}
        </SlideFooter>
      )}
    </>
  );
}

function PanelTop({
  title,
  path,
  ui,
  canComment,
  history,
  onMenu,
}: {
  title: string;
  path: string;
  ui: ReturnType<typeof useSlidesUi>;
  /** Comments are pinned to a slide coscribe built; a foreign deck has none. */
  canComment: boolean;
  history: ReturnType<typeof useSlideHistory> | null;
  onMenu: (kind: "title" | "comments", anchor: DOMRect) => void;
}) {
  const { commenting, toggleCommenting: onToggleComments } = ui;
  const dock = useDockPanel();
  return (
    <div className="flex h-12 shrink-0 items-center gap-2 px-3" {...dock.headerProps}>
      <PanelTitleButton title={title} path={path} onMenu={(anchor) => onMenu("title", anchor)} />
      {history && <SlideHistoryButtons {...history} />}
      <div className="flex-1" />
      {canComment && (
        <PanelCommentButton
          pressed={commenting}
          title={commenting ? "Stop commenting (Esc)" : "Comment: click anything on the slide"}
          onToggle={onToggleComments}
          onMenu={(anchor) => onMenu("comments", anchor)}
        />
      )}
      {dock.controls}
    </div>
  );
}

/** The slide's speaker notes under it, written here; saved when the box loses focus. */
function SpeakerNotes({ notes, readOnly, onSave }: { notes: string; readOnly: boolean; onSave: (text: string) => void }) {
  // A refresh while typing must not rebind the draft to the new occupant of this slot.
  const [draft, setDraft] = useState<{ text: string; save: typeof onSave } | null>(null);
  return (
    <textarea
      aria-label="Speaker notes"
      placeholder={readOnly ? "No speaker notes" : "Add speaker notes"}
      readOnly={readOnly}
      maxLength={4000}
      value={draft?.text ?? notes}
      className="h-[120px] w-full shrink-0 resize-none border-t border-[var(--border)] bg-[var(--bg)] px-4 py-3 text-[15px] text-[var(--fg)] outline-none placeholder:text-[var(--muted)]"
      onChange={(e) => setDraft({ text: e.target.value, save: draft?.save ?? onSave })}
      onBlur={() => draft && draft.text.trim() !== notes.trim() && draft.save(draft.text)}
    />
  );
}

/** Opens the slide asked for once the deck is read, once per time it is asked: a deck read again
 * after an edit stays on the slide the person moved to. A slide past the end (the deck lost slides
 * since it was checked) opens the last. */
function useOpenAt(at: FilePlace | undefined, count: number, openSlide: (index: number) => void) {
  const asked = at?.slide ? `${at.slide}:${at.asked ?? 0}` : "";
  const opened = useRef("");
  useEffect(() => {
    if (!asked || !count || opened.current === asked) return;
    opened.current = asked;
    openSlide(Math.min(Number(asked.split(":")[0]), count) - 1);
  }, [asked, count, openSlide]);
}

/** Which slide, which view, and what is shown around it; the keys that change them. */
function useSlidesUi(count: number, at: FilePlace | undefined, revision: string) {
  const [current, setPage] = useState(0);
  const nativeControls = useRef<NativeControls | null>(null);
  const [view, setView] = useState<SlidesView>("slide");
  const [stripShown, setStripShown] = useState(true);
  const [notesShown, setNotesShown] = useState(false);
  const [propertiesShown, setPropertiesShown] = useState(false);
  const [zoom, setZoom] = useState<number | null>(null);
  const [presenting, setPresenting] = useState<{ withNotes: boolean } | null>(null);
  const [commenting, setCommenting] = useState(false);
  const [showResolved, setShowResolved] = useState(false);
  // Bind the initial click to one editor revision so undo cannot replay it.
  const [editing, setEditing] = useState<{ index: number; revision: string; point: { x: number; y: number } | null } | null>(null);
  // An insert asked for from the toolbar, for the editor to add once the slide is read.
  const [insert, setInsert] = useState<{ what: Insert | File; revision: string; index: number } | null>(null);
  const stopEditing = () => {
    setInsert(null);
    setEditing(null);
  };
  const [commentAt, setCommentAt] = useState<CommentStart | null>(null);
  const [selection, setSelection] = useState<EditorSelection | null>(null);
  const index = Math.min(current, Math.max(count - 1, 0));
  const setCurrent = (next: number) => {
    if (next !== index && nativeControls.current?.blocked()) return;
    if (next !== index) stopEditing();
    setPage(next);
  };
  const go = (delta: number) => setCurrent(Math.max(0, Math.min(count - 1, index + delta)));
  const showView = (next: SlidesView) => {
    if (next !== view && nativeControls.current?.blocked()) return;
    setView(next);
    setZoom(null);
    if (next !== "slide") stopEditing();
  };
  const openSlide = (i: number) => {
    setCurrent(i);
    showView("slide");
  };
  useOpenAt(at, count, openSlide);
  const onKey = (e: KeyboardEvent<HTMLDivElement>, shownZoom: number, step: (action: "undo" | "redo") => void) => {
    if (e.key === "Escape" && commenting) return setCommenting(false);
    const key = slideKey(e, view);
    if (key === null) return;
    e.preventDefault();
    if (key === "undo" || key === "redo") step(key);
    else if (typeof key === "number") go(key);
    else if (key === "fit") setZoom(null);
    else if (key === "in" || key === "out") setZoom(stepZoom(shownZoom, key === "in" ? 1 : -1));
    else if (key === "open") openSlide(index);
    else setCurrent(key === "first" ? 0 : count - 1);
  };
  const toggleNotes = () => setNotesShown((shown) => !shown);
  const stopPresenting = (last: number) => {
    setPresenting(null);
    setCurrent(last);
  };
  const toggleCommenting = () => {
    setCommenting((on) => !on);
    stopEditing();
    showView("slide");
  };
  return {
    nativeControls,
    insert: insert?.revision === revision && insert.index === index ? insert : null,
    requestInsert: (what: Insert | File) => {
      if (editing?.index !== index) setEditing({ index, revision, point: null });
      setInsert({ what, index, revision });
    },
    clearInsert: () => setInsert(null),
    commentAt,
    setCommentAt,
    editing: editing && editing.revision !== revision ? { ...editing, point: null } : editing,
    startEditing: (point: { x: number; y: number }) => setEditing({ index, revision, point }),
    stopEditing,
    commenting,
    toggleCommenting,
    showResolved,
    setShowResolved,
    presenting,
    setPresenting,
    stopPresenting,
    index,
    view,
    zoom,
    stripShown,
    notesShown,
    propertiesShown,
    selection,
    setSelection,
    setCurrent,
    setZoom,
    setStripShown,
    setPropertiesShown,
    go,
    showView,
    openSlide,
    onKey,
    toggleNotes,
  };
}

function useSizes(ready: boolean) {
  const rootRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const [stage, setStage] = useState({ width: 0, height: 0 });
  const [panelWidth, setPanelWidth] = useState(0);
  useEffect(() => {
    const observer = new ResizeObserver(() => {
      const box = stageRef.current?.getBoundingClientRect();
      if (box) setStage({ width: box.width, height: box.height });
      setPanelWidth(rootRef.current?.getBoundingClientRect().width ?? 0);
    });
    if (stageRef.current) observer.observe(stageRef.current);
    if (rootRef.current) observer.observe(rootRef.current);
    return () => observer.disconnect();
  }, [rootRef, stageRef, ready]);
  return { stage, panelWidth, rootRef, stageRef };
}

type SlideKey = "in" | "out" | "fit" | "first" | "last" | "open" | "undo" | "redo" | 1 | -1;

/** What a key does in the panel; nothing while typing in a field. */
function slideKey(e: KeyboardEvent<HTMLDivElement>, view: SlidesView): SlideKey | null {
  if ((e.target as HTMLElement).closest("input, textarea, [contenteditable]")) return null;
  if (e.ctrlKey || e.metaKey) {
    const letter = e.key.toLowerCase();
    if (letter === "z") return e.shiftKey ? "redo" : "undo";
    if (letter === "y") return "redo";
    return ({ "=": "in", "+": "in", "-": "out", "0": "fit" } as const)[e.key as "=" | "+" | "-" | "0"] ?? null;
  }
  if (["ArrowRight", "ArrowDown", "PageDown"].includes(e.key)) return 1;
  if (["ArrowLeft", "ArrowUp", "PageUp"].includes(e.key)) return -1;
  if (e.key === "Home") return "first";
  if (e.key === "End") return "last";
  if (e.key === "Enter" && view === "canvas") return "open";
  return null;
}

/** The open menu, and the presenter over the whole panel. */
function SlidesOverlays({
  menu,
  ui,
  slides,
  zoom,
  srcOf,
  actions,
  file,
  onCloseMenu,
  onStopped,
}: {
  menu: Menu | null;
  ui: ReturnType<typeof useSlidesUi>;
  slides: SlideInfo[];
  zoom: number;
  srcOf: (index: number) => string;
  actions: Pick<MenuActions, "download" | "history">;
  /** The deck's file, for the menu under its name. */
  file: { threadId: string; path: string; onChanged?: (path: string | null) => void };
  onCloseMenu: () => void;
  /** Presenting ended, back on the panel. */
  onStopped: () => void;
}) {
  const { presenting, index } = ui;
  const [discardFor, setDiscardFor] = useState<string | null>(null);
  const askDiscard = () => setDiscardFor(actions.history.version ?? null);
  const menuEntries = (kind: Menu["kind"]) =>
    entriesFor(kind, zoom, ui.view, {
      ...actions,
      ui,
      setZoom: ui.setZoom,
      present: (withNotes) => ui.setPresenting({ withNotes }),
      askDiscard,
    });
  const onStopPresenting = (last: number) => {
    ui.stopPresenting(last);
    onStopped();
  };
  return (
    <>
      {menu?.kind === "title" && (
        <PanelFileMenu
          anchor={menu.anchor}
          threadId={file.threadId}
          path={file.path}
          extra={deckEntries(actions.history, askDiscard)}
          onFileChanged={file.onChanged}
          onClose={onCloseMenu}
        />
      )}
      {menu && menu.kind !== "title" && (
        <SlideMenu
          anchor={menu.anchor}
          label={MENU_LABELS[menu.kind]}
          width={menu.kind === "zoom" ? 210 : menu.kind === "download" ? 280 : 240}
          entries={menuEntries(menu.kind)}
          onClose={onCloseMenu}
        />
      )}
      {discardFor && discardFor === actions.history.version && (
        <ConfirmDialog
          title="Discard my edits?"
          description="Every change you made since Coscribe's last version of this presentation is taken back."
          confirmLabel="Discard"
          onCancel={() => setDiscardFor(null)}
          onConfirm={() => {
            setDiscardFor(null);
            actions.history.step("discard");
          }}
        />
      )}
      {presenting && slides.length > 0 && (
        <SlidePresenter slides={slides} start={index} withNotes={presenting.withNotes} srcOf={srcOf} onExit={onStopPresenting} />
      )}
    </>
  );
}

interface MenuActions {
  setZoom: (zoom: number | null) => void;
  history: ReturnType<typeof useSlideHistory>;
  present: (withNotes: boolean) => void;
  download: (format: SlideExport) => void;
  ui: ReturnType<typeof useSlidesUi>;
  askDiscard: () => void;
}

function entriesFor(kind: Menu["kind"], zoom: number, view: SlidesView, actions: MenuActions): MenuEntry[] {
  if (kind === "zoom") return zoomEntries(zoom, view, actions.setZoom);
  if (kind === "download") return downloadEntries(actions.download);
  if (kind === "comments") return commentEntries(actions.ui);
  return presentEntries(actions.present);
}

function commentEntries(ui: ReturnType<typeof useSlidesUi>): MenuEntry[] {
  return [
    { label: ui.commenting ? "Stop commenting" : "Comment on the slide", onSelect: ui.toggleCommenting },
    { label: "Show resolved comments", checked: ui.showResolved, onSelect: () => ui.setShowResolved((shown) => !shown) },
  ];
}

const MENU_LABELS: Record<Menu["kind"], string> = {
  zoom: "Zoom",
  title: "Presentation",
  present: "Present",
  download: "Download",
  comments: "Comments",
};

/** One download at a time: made (on the server, or drawn here for a PNG), then saved. */
function useSlideDownloads(threadId: string, path: string, srcOf: (index: number) => string) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const download = (format: SlideExport, index: number) => {
    setBusy(true);
    setFailed(null);
    slideExport(threadId, path, format, index, srcOf(index))
      .then(({ blob, name }) => saveBlob(blob, name))
      .catch((e: unknown) => setFailed(`The download failed: ${e instanceof Error ? e.message : String(e)}`))
      .finally(() => setBusy(false));
  };
  return { busy, failed, download };
}

/** The first problem to show. While coscribe works on the file nothing is, and comments are not
 * read from a deck coscribe did not build, which has none. */
function shownError(busy: boolean, deck: SlideDeck | null, [error, edit, download, comment]: (string | null)[]): string | null {
  return busy ? null : (error ?? edit ?? download ?? (deck && !deck.readOnly ? comment : null));
}

function Building({ name, threadId }: { name: string; threadId: string }) {
  const drafts = useContext(DraftPages);
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-auto bg-[var(--stage-bg)] p-4" role="status">
      <p className="text-sm text-[var(--muted)]">
        Coscribe is building {name}: {drafts.length} {drafts.length === 1 ? "page" : "pages"} so far
      </p>
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(220px,1fr))] gap-3">
        {drafts.map((page) => (
          <li key={page.path} className="flex flex-col gap-1">
            <img
              alt={page.path.split("/").pop()}
              src={`${threadFileUrl(threadId, page.path)}&v=${page.version}`}
              className="aspect-video w-full rounded-md border border-[var(--border)] bg-white object-contain"
            />
            <span className="truncate text-xs text-[var(--muted)]">{page.path.split("/").pop()}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function NotBuilt({ name, onOpen }: { name: string; onOpen: () => void }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 bg-[var(--stage-bg)] p-6 text-center">
      <p className="max-w-[360px] text-sm text-[var(--muted)]">
        {name} was not made by Coscribe from slide pages, so it can't be shown here yet.
      </p>
      <button
        type="button"
        className="flex h-9 items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 text-sm hover:bg-[var(--card-bg)]"
        onClick={onOpen}
      >
        <ExternalLinkIcon className="h-4 w-4" />
        Open in PowerPoint
      </button>
    </div>
  );
}
