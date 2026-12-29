import { useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { PAGE_KINDS, type PageKind } from "../lib/artifacts";
import { withAnnotatedCopy } from "../lib/annotation";
import { useAppearance } from "../lib/appearance";
import { useComposerAction } from "../lib/menuCommands";
import { isCommand, useCommandMenu } from "../lib/useCommandMenu";
import { CommandMenu, CommandsAfterReply } from "./CommandMenu";
import { useWindowFileDrop } from "../lib/useWindowFileDrop";
import { ArtifactChip } from "./ArtifactChip";
import { uploadFile } from "../lib/rest";
import { ThreadIdContext } from "./threadContext";
import type { CommandInfo } from "../types/session";
import type { BrowserCapture } from "./BrowserPanel";
import { attachedFilesNote, attachmentKind, type AttachmentView } from "../lib/attachments";
import { AttachmentCard, AttachmentDialog } from "./Attachments";
import { PlusIcon, ReturnIcon } from "./icons";
import { StopRingIcon } from "./StopRingIcon";
import type { PptxShapeCapture } from "./PptxShapeOverlay";
import { RunStatus } from "./RunStatus";
import { TextLightbox } from "./TextLightbox";
import type { ComposerDraft, SteerDraft } from "../lib/steerNotes";
import type { CompactionState } from "../state/reducer";

/** Commands that get an instant "state" reply and never run an agent
 * turn (see session.py's _handle_user_message_locked). */
const INSTANT_COMMANDS = new Set(["/plan", "/accept-edits", "/compact", "/clear"]);

export interface ComposerSendPayload {
  /** What the chat-log bubble shows. The raw typed text, plus any pasted
   * content collapsed into a "Pasted content" chip below it (see submit()
   * in Composer.tsx) -- unlike a file attachment (which points at a path
   * already on disk) or an image (rendered from its own `images` field
   * below), pasted text has nowhere else to live once the turn is sent, so
   * dropping it here would make it permanently unrecoverable from the chat
   * log, not just temporarily hidden. */
  displayText: string;
  /** What actually gets sent as user_message.text -- includes the
   * workspace attachment note, if any. */
  outgoingText: string;
  images?: string[];
  /** Workspace paths of the files sent along, shown as cards in the conversation. */
  files?: string[];
  isInstant: boolean;
}

interface PendingImage {
  name: string;
  dataUrl: string;
  text?: string;
  tag?: string;
  /** Distinguishes a PptxShapeCapture from a plain BrowserCapture/file
   * upload so the outgoing-note wording below matches its real source --
   * undefined covers both a plain upload (no note at all) and a
   * BrowserCapture (the original "from the browser panel" wording, kept
   * as the default so that call site didn't need touching). */
  source?: "pptx" | "annotation";
  /** Where a picture attached from the computer was saved in the workspace, for the note that
   * tells the model; absent when it couldn't be saved, and the picture is still sent. */
  path?: string;
}

function readDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

function pickNote(img: PendingImage): string {
  if (img.source === "pptx") return `(Selected from the pptx preview: ${img.text})`;
  if (img.source === "annotation") return `(${img.text})`;
  return `(Selected <${img.tag ?? "element"}> from the browser panel -- text: "${img.text}")`;
}

interface PendingFile {
  name: string;
  path: string;
}

interface PendingPaste {
  text: string;
  charCount: number;
}

// A paste under this size just lands in the textarea as normal typed text --
// only a paste big enough to actually clutter the box (a whole doc, a long
// log) gets collapsed into a removable pill, mirroring claude.ai's own
// "Pasted content" card. No single official threshold to match here, so
// this is a deliberately chosen, documented cutover point rather than a
// guess at an exact upstream number.
const PASTE_CARD_MIN_CHARS = 1000;
const PASTE_CARD_MIN_LINES = 12;

// Explicit cap: images and files share this limit (both are literal file
// attachments, unlike a pasted-text card, which isn't).
const MAX_ATTACHED_FILES = 5;

// A draft can wrap differently after a panel resize or font switch. A
// bundled font can finish loading after the preference has been applied.
function useDraftBox(value: string) {
  const { interfaceFont } = useAppearance();
  const box = useRef<HTMLTextAreaElement>(null);
  const fit = () => {
    const el = box.current;
    if (!el || !el.clientWidth) return;
    el.style.height = "auto";
    if (el.value) el.style.height = `${el.scrollHeight}px`;
  };
  useLayoutEffect(fit, [value, interfaceFont]);
  useLayoutEffect(() => {
    if (!box.current || typeof ResizeObserver === "undefined") return;
    let width = 0;
    const observer = new ResizeObserver(([entry]) => {
      const next = entry.contentRect.width;
      if (next === width) return;
      width = next;
      fit();
    });
    observer.observe(box.current);
    document.fonts?.addEventListener("loadingdone", fit);
    return () => {
      observer.disconnect();
      document.fonts?.removeEventListener("loadingdone", fit);
    };
  }, []);
  return box;
}

// Center the h-7 buttons on the last text line inside the p-3 frame.
const besideLastLine = "bottom-[calc(0.75rem+(var(--chat-line-height)-1.75rem)/2)]";

interface ComposerProps {
  turnInFlight: boolean;
  compaction: CompactionState;
  turnStartedAt: number | null;
  totalTokens: number;
  workflowTest?: { done: number; total: number } | null;
  commands: CommandInfo[];
  /** The menu is opening: skills may have changed since the list was fetched. */
  onCommandsWanted?: () => void;
  modePill: ReactNode;
  environmentPicker: ReactNode;
  modelPicker: ReactNode;
  effortPicker: ReactNode;
  usageRing: ReactNode;
  /** False when it did not send, which keeps the draft in the box. */
  onSend: (payload: ComposerSendPayload) => void | false;
  /** A card shown above the box, such as /doctor's, while the command menu is closed. */
  card?: ReactNode;
  /** A message sent while a reply is being worked on, attachments included: a note the model
   * reads before its next step, instead of a message waiting for the reply. */
  onSteer: (note: SteerDraft) => void | false;
  onStop: () => void;
  stopping?: boolean;
  onLocalError: (message: string) => void;
  /** Set by BrowserPanel's "Add to chat" -- an element it picked, handed
   * down from App.tsx as a prop instead of a DOM event since there's no
   * drag-and-drop surface here to hook. Consumed the moment it changes
   * (appended to pendingImages below), then immediately reported back via
   * onExternalImageConsumed so App.tsx can null it out -- otherwise the
   * same capture would get re-appended on any later unrelated re-render. */
  externalImage: BrowserCapture | null;
  onExternalImageConsumed: () => void;
  /** Same pattern as externalImage/onExternalImageConsumed above, for a
   * shape clicked in a pptx preview (PptxShapeOverlay) instead of an
   * element picked in the Browser panel -- two props rather than
   * generalizing into one queue since there are exactly two sources
   * today and each already has its own dedicated App.tsx state slot. */
  externalPptxCapture: PptxShapeCapture | null;
  onExternalPptxCaptureConsumed: () => void;
  /** Same pattern again, for prefilling the composer's own text -- used
   * by SkillsTab's "Create a skill" (see App.tsx's onCreateSkill), which
   * prefills "/skill-creator " without sending it, so the user can
   * review/edit before hitting Enter themselves. */
  externalDraft: ComposerDraft | null;
  onExternalTextConsumed: () => void;
  /** Whether the box holds anything (text or attachments): a note taken back to edit would overwrite it. */
  onHasDraftChange?: (hasDraft: boolean) => void;
  /** The server's guess at the next message; shown as gray text in the empty box. */
  suggestion: string | null;
  onSuggestionDismiss: () => void;
  /** The kind this conversation's first message is to make, when it started from the Artifacts
   * page: shown as a chip, and the box asks for it. */
  artifact: PageKind | null;
  onArtifactRemoved: () => void;
  /** A Slides start's choice from the design-system library, and the way to the page that manages it. */
  designSystem: string | null;
  onDesignSystem: (id: string | null) => void;
  onManageDesignSystems: (startNew: boolean) => void;
}

/** Tells the parent whether the box holds a draft, each time that changes. */
function useReportDraft(report: ((hasDraft: boolean) => void) | undefined, hasDraft: boolean) {
  useEffect(() => {
    report?.(hasDraft);
  }, [report, hasDraft]);
}

export function Composer({
  turnInFlight,
  compaction,
  turnStartedAt, totalTokens,
  workflowTest = null,
  commands,
  onCommandsWanted,
  modePill,
  environmentPicker,
  modelPicker,
  effortPicker,
  usageRing,
  onSend, card,
  onSteer,
  onStop,
  stopping = false,
  onLocalError,
  externalImage, onExternalImageConsumed,
  externalPptxCapture, onExternalPptxCaptureConsumed,
  externalDraft, onExternalTextConsumed, onHasDraftChange,
  suggestion,
  onSuggestionDismiss,
  artifact,
  designSystem,
  onDesignSystem,
  onManageDesignSystems,
  onArtifactRemoved,
}: ComposerProps) {
  const threadId = useContext(ThreadIdContext);
  const [value, setValue] = useState("");
  const [sendFailed, setSendFailed] = useState(false);
  const [pendingImages, setPendingImages] = useState<PendingImage[]>([]);
  const [pendingFiles, setPendingFiles] = useState<PendingFile[]>([]);
  const [pendingPastes, setPendingPastes] = useState<PendingPaste[]>([]);
  const [openAttachment, setOpenAttachment] = useState<AttachmentView | null>(null);
  const [pastePreview, setPastePreview] = useState<string | null>(null);
  const menu = useCommandMenu(commands, value);
  const textareaRef = useDraftBox(value);
  const fileInputRef = useRef<HTMLInputElement>(null);
  useComposerAction("open-file", () => fileInputRef.current?.click());

  const autocompleteOpen = menu.open && !turnInFlight;
  // During a reply a command would reach the model as a note; it waits in the box instead.
  const heldDuringReply = (text: string) => turnInFlight && !/^\/stop\s*$/i.test(text.trim()) && isCommand(text, commands);
  const showReplyNote = turnInFlight && !/^\/stop$/i.test(value) && /^\/\S*$/.test(value);
  useReportDraft(onHasDraftChange, value.trim() !== "" || [pendingImages, pendingFiles, pendingPastes].some((list) => list.length > 0));

  useEffect(() => {
    if (!externalImage) return;
    setPendingImages((prev) => [...prev, externalImage]);
    onExternalImageConsumed();
  }, [externalImage, onExternalImageConsumed]);

  useEffect(() => {
    if (!externalPptxCapture) return;
    setPendingImages((prev) => [...prev, externalPptxCapture]);
    onExternalPptxCaptureConsumed();
  }, [externalPptxCapture, onExternalPptxCaptureConsumed]);

  useEffect(() => {
    if (externalDraft === null) return;
    setValue(externalDraft.text);
    const images = externalDraft.images ?? [];
    if (images.length > 0) {
      setPendingImages((prev) => [...prev, ...images.map((dataUrl, i) => ({ name: `Image ${prev.length + i + 1}`, dataUrl }))]);
    }
    const files = externalDraft.files ?? [];
    if (files.length > 0) {
      setPendingFiles((prev) => [...prev, ...files.map((path) => ({ name: path.split(/[\\/]/).pop() ?? path, path }))]);
    }
    onExternalTextConsumed();
    requestAnimationFrame(() => textareaRef.current?.focus());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [externalDraft, onExternalTextConsumed]);

  const selectAutocomplete = (index: number) => {
    const cmd = menu.matches[index];
    if (!cmd) return;
    setValue(`/${cmd.name} `);
    menu.hide();
    requestAnimationFrame(() => textareaRef.current?.focus());
  };

  const hasAttachments = pendingImages.length > 0 || pendingFiles.length > 0 || pendingPastes.length > 0;
  const isCompacting = compaction?.status === "running";

  const ghost = suggestion && !value && !turnInFlight && !hasAttachments && !artifact && !autocompleteOpen ? suggestion : null;

  const submit = (override?: string) => {
    if (isCompacting) return;
    const text = override ?? value;
    if (
      !text.trim() &&
      pendingImages.length === 0 &&
      pendingFiles.length === 0 &&
      pendingPastes.length === 0
    )
      return;
    // "/stop" reaches the currently-running turn directly (a dedicated WS
    // "stop" message, not "user_message") -- App.tsx's onSend special-cases
    // displayText for this, same as it already does for the Stop button.
    let outgoingText = text;
    const savedPaths = [...pendingFiles.map((f) => f.path), ...pendingImages.flatMap((img) => (img.path ? [img.path] : []))];
    if (savedPaths.length > 0) {
      const note = attachedFilesNote(savedPaths);
      outgoingText = text ? `${text}\n\n${note}` : note;
    }
    // Unlike pendingFiles above, a paste has no workspace path to point
    // at -- it's inline text that never left the browser -- so its full
    // content goes straight into outgoingText verbatim (what the model
    // sees is identical to what a normal, uncollapsed paste would have
    // produced). displayText below is left untouched, same as the file
    // note above: the chat bubble stays short, the model still gets
    // everything.
    // Same text, appended to displayText too -- previously only outgoingText
    // got it, so the chat-log bubble showed nothing but the generic
    // "(attachment sent)" fallback below with no way to see what was
    // actually sent. ChatLog.tsx's UserMessageView collapses a long bubble
    // behind "Show more" on its own, so there's no separate truncation
    // needed here.
    let displayText = text;
    if (pendingPastes.length > 0) {
      const pasted = pendingPastes.map((p) => p.text).join("\n\n");
      outgoingText = outgoingText ? `${outgoingText}\n\n${pasted}` : pasted;
      displayText = displayText ? `${displayText}\n\n${pasted}` : pasted;
    }
    // Browser-panel "Select an element" captures include the element's
    // own extracted text alongside the screenshot -- previously read
    // into `picked.text`/shown in BrowserPanel's own preview, but then
    // silently dropped at "Add to chat": the model only ever received
    // the image, never the text it can't reliably read back out of a
    // picture (small text, a truncated/cropped icon label, etc). Same
    // "(...)" contextual-note convention as the file-attachment note
    // above, not a separate mechanism. A pptx-shape pick's own `.text`
    // is already the full note content (a precise path/slide/shape_index
    // locator, not just a loose description -- see PptxShapeOverlay's
    // own comment), so it's used verbatim instead of wrapped in the
    // browser-panel-specific phrasing.
    const picksWithText = pendingImages.filter((img) => img.text);
    if (picksWithText.length > 0) {
      const note = picksWithText.map(pickNote).join("\n");
      outgoingText = outgoingText ? `${outgoingText}\n\n${note}` : note;
    }
    const commandWord = text.trim().split(/\s+/, 1)[0]?.toLowerCase();
    const message = {
      // With only attachments the bubble has no text: the cards say what was sent.
      displayText: displayText || (pendingImages.length > 0 || pendingFiles.length > 0 ? "" : "(attachment sent)"),
      outgoingText,
      images: pendingImages.length > 0 ? pendingImages.map((f) => f.dataUrl) : undefined,
      files: savedPaths.length > 0 ? savedPaths : undefined,
    };
    // While a reply is being worked on, a message goes to it as a note, attachments and all (or
    // answers the card it waits on), rather than queuing behind it; "/stop" still stops it.
    if (heldDuringReply(text)) return;
    const sent = turnInFlight && text.trim().toLowerCase() !== "/stop"
      ? onSteer({ ...message, displayText: message.displayText.trim(), outgoingText: message.outgoingText.trim() })
      : onSend({ ...message, isInstant: INSTANT_COMMANDS.has(commandWord ?? "") });
    setSendFailed(sent === false);
    if (sent === false) return;
    setValue("");
    setPendingImages([]);
    setPendingFiles([]);
    setPendingPastes([]);
  };

  const performSend = () => {
    if (autocompleteOpen && menu.index >= 0) {
      selectAutocomplete(menu.index);
      return;
    }
    submit();
    menu.hide();
  };

  const onKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    // The chip sits where the text would start, so Backspace in an empty box takes it off.
    if (event.key === "Backspace" && artifact && !value && !event.nativeEvent.isComposing) return onArtifactRemoved();
    if (autocompleteOpen) {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        menu.move(1);
        return;
      }
      if (event.key === "ArrowUp") {
        event.preventDefault();
        menu.move(-1);
        return;
      }
      if (event.key === "Tab" || event.key === "Enter") {
        event.preventDefault();
        selectAutocomplete(menu.index);
        return;
      }
      if (event.key === "Escape") {
        menu.hide();
        return;
      }
    }

    if (ghost && !event.nativeEvent.isComposing) {
      const plain = !event.shiftKey && !event.ctrlKey && !event.metaKey && !event.altKey;
      if (event.key === "Tab" && plain) {
        event.preventDefault();
        setValue(ghost);
        onSuggestionDismiss();
        const el = event.currentTarget;
        requestAnimationFrame(() => {
          if (el.value === ghost) el.selectionStart = el.selectionEnd = ghost.length; // else a key typed meanwhile placed it
        });
        return;
      }
      if (event.key === "Enter" && plain) {
        event.preventDefault();
        submit(ghost);
        return;
      }
      if (event.key === "Escape") onSuggestionDismiss();
    }

    if (event.key !== "Enter" || event.nativeEvent.isComposing) return;
    if (event.ctrlKey || event.metaKey) {
      // Native textarea behavior has no "insert newline" for Ctrl/Cmd+Enter
      // (unlike bare Enter or Shift+Enter) -- insert it by hand.
      event.preventDefault();
      const el = event.currentTarget;
      const start = el.selectionStart;
      const end = el.selectionEnd;
      const next = value.slice(0, start) + "\n" + value.slice(end);
      setValue(next);
      requestAnimationFrame(() => {
        el.selectionStart = el.selectionEnd = start + 1;
      });
      return;
    }
    if (!event.shiftKey) {
      event.preventDefault();
      performSend();
    }
  };

  const onPaste = (event: React.ClipboardEvent<HTMLTextAreaElement>) => {
    // A copied *file* (e.g. from Finder/Explorer, or a screenshot tool
    // that puts image bytes straight on the clipboard) shows up in
    // clipboardData.files, not as text -- previously fell through to
    // "let it behave natively," which for a plain <textarea> means
    // nothing happens at all. Route it through the same onFileChosen
    // path drag-and-drop already uses.
    if (event.clipboardData.files.length > 0) {
      event.preventDefault();
      // A picture copied to the clipboard (a screenshot) arrives as "image.png"; a copied file keeps its name.
      for (const file of Array.from(event.clipboardData.files)) void onFileChosen(file, file.name === "image.png");
      return;
    }
    const text = event.clipboardData.getData("text/plain");
    if (!text) return;
    const lineCount = text.split("\n").length;
    if (text.length < PASTE_CARD_MIN_CHARS && lineCount < PASTE_CARD_MIN_LINES) return;
    event.preventDefault();
    setPendingPastes((prev) => [...prev, { text, charCount: text.length }]);
  };

  const onFileChosen = async (file: File, pasted = false) => {
    if (pendingImages.length + pendingFiles.length >= MAX_ATTACHED_FILES) {
      onLocalError(`Up to ${MAX_ATTACHED_FILES} attachments at a time -- remove one first.`);
      return;
    }
    if (file.type.startsWith("image/")) {
      const [dataUrl, saved] = await Promise.all([
        readDataUrl(file),
        uploadFile(file, threadId, pasted).catch(() => null),
      ]);
      setPendingImages((prev) => [...prev, { name: file.name, dataUrl, path: saved && !("error" in saved) ? saved.path : undefined }]);
      return;
    }
    const result = await uploadFile(file, threadId);
    if ("error" in result) {
      onLocalError(`couldn't attach ${file.name} -- ${result.error}`);
      return;
    }
    setPendingFiles((prev) => [...prev, { name: file.name, path: result.path }]);
  };

  const dropping = useWindowFileDrop((files) => files.forEach((file) => void onFileChosen(file)), !isCompacting);

  let sendTitle = "Send";
  if (turnInFlight) sendTitle = "Add to the reply in progress";
  const canSend = value.trim().length > 0 || hasAttachments;

  return (
    <>
    {dropping && (
      <div
        data-testid="drop-overlay"
        className="pointer-events-none fixed inset-1 z-[60] flex items-center justify-center rounded-xl border-2 border-[var(--accent)] bg-[color-mix(in_srgb,var(--accent)_8%,transparent)] text-sm font-medium text-[var(--accent)]"
      >
        Drop files to attach
      </div>
    )}
    <div
      data-testid="composer"
      className="@container mx-auto w-full max-w-[880px] px-4 pb-4"
    >
      <div data-tour="composer"
        onMouseDown={(e) => {
          if (e.target !== e.currentTarget || !textareaRef.current) return;
          e.preventDefault(); textareaRef.current.focus();
          textareaRef.current.setSelectionRange(textareaRef.current.value.length, textareaRef.current.value.length);
        }}
        className={`relative rounded-2xl p-3 shadow-[var(--tab-shadow)] transition-colors @max-[400px]:pb-11 ${
          turnInFlight
            ? // Running-turn indicator: a rose->sage wave sweeping around
              // the composer's *entire* outline, not just the top edge --
              // explicit correction, see index.css's .running-wave-ring
              // for the animated-gradient-border technique itself.
              "running-wave-ring bg-[var(--bg)]"
            : "border border-[var(--border)] bg-[var(--field-bg)] hover:border-[var(--border-hover)] focus-within:border-[var(--border-hover)]"
        }`}
      >
        {autocompleteOpen && <CommandMenu menu={menu} onPick={selectAutocomplete} />}
        {showReplyNote && <CommandsAfterReply />}
        {!autocompleteOpen && !showReplyNote && card}

        {/* Attachment tray -- inside the composer box now (used to sit
         * above it, outside the border, reading as a separate element),
         * explicit correction. Each item stays click-to-preview/remove. */}
        {(pendingImages.length > 0 || pendingFiles.length > 0 || pendingPastes.length > 0) && (
          <div className="mb-2 flex flex-wrap gap-2">
            {pendingImages.map((img, i) => (
              <AttachmentCard
                key={`img-${i}`}
                view={{ kind: "image", name: img.name, src: img.dataUrl }}
                threadId={threadId}
                onOpen={() => setOpenAttachment({ kind: "image", name: img.name, src: img.dataUrl })}
                onRemove={() => setPendingImages((prev) => prev.filter((_, idx) => idx !== i))}
              />
            ))}
            {pendingFiles.map((f, i) => {
              const view: AttachmentView = { kind: attachmentKind(f.name), name: f.name, path: f.path };
              return (
                <AttachmentCard
                  key={`file-${i}`}
                  view={view}
                  threadId={threadId}
                  onOpen={() => setOpenAttachment(view)}
                  onRemove={() => setPendingFiles((prev) => prev.filter((_, idx) => idx !== i))}
                />
              );
            })}
            {pendingPastes.map((p, i) => (
              <span
                key={`paste-${i}`}
                className="flex max-w-[220px] items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--card-bg)] py-1.5 pl-3 pr-1.5 text-xs"
              >
                <button
                  type="button"
                  title="Preview pasted content"
                  className="min-w-0 flex-1 truncate text-left hover:underline"
                  onClick={() => setPastePreview(p.text)}
                >
                  Pasted ({p.charCount.toLocaleString()} chars)
                </button>
                <button
                  type="button"
                  aria-label="Remove pasted content"
                  className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-[var(--muted)] hover:bg-[var(--border)]"
                  onClick={() => setPendingPastes((prev) => prev.filter((_, idx) => idx !== i))}
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        )}

        <div className="flex items-start @max-[560px]:flex-col @max-[560px]:gap-2 @[400px]:pl-8">
          <input
            ref={fileInputRef}
            type="file"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) onFileChosen(file);
              e.target.value = "";
            }}
          />
          <button
            type="button"
            title="Attach a file or photo"
            disabled={isCompacting}
            className={`absolute ${besideLastLine} left-2 flex h-7 w-7 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]`}
            onClick={() => fileInputRef.current?.click()}
          >
            <PlusIcon className="h-[18px] w-[18px]" />
          </button>
          {artifact && <ArtifactChip kind={artifact} designSystem={designSystem} onDesignSystem={onDesignSystem} onManageDesignSystems={onManageDesignSystems} onRemove={onArtifactRemoved} />}
          <textarea
            ref={textareaRef}
            className={`chat-text max-h-40 min-w-0 flex-1 resize-none bg-transparent px-0.5 @[400px]:pr-9 @max-[560px]:w-full @max-[560px]:flex-none outline-none placeholder:text-[var(--muted)] ${artifact ? "mt-[3px]" : ""}`}
            rows={1}
            disabled={isCompacting}
            value={value}
            placeholder={ghost ?? ((artifact && PAGE_KINDS[artifact].placeholder) || "Type / for commands")}
            onChange={(event) => {
              if (suggestion) onSuggestionDismiss();
              setValue(event.target.value);
              if (event.target.value === "/") onCommandsWanted?.();
              menu.update(event.target.value);
            }}
            onKeyDown={onKeyDown}
            onPaste={onPaste}
          />
        </div>

        {turnInFlight && !value.trim() ? (
          <button
            type="button"
            // Still pressable while stopping: a second Stop is how a page that missed the end asks again.
            title={stopping ? "Stopping…" : "Stop"} aria-label={stopping ? "Stopping…" : "Stop"}
            className={`absolute ${besideLastLine} right-3 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg hover:bg-[var(--card-bg)] ${stopping ? "text-[var(--muted)]" : "text-[var(--fg)]"}`}
            onClick={() => (onStop(), textareaRef.current?.focus())}
          >
            <StopRingIcon className={stopping ? "h-5 w-5 animate-pulse" : "h-5 w-5"} />
          </button>
        ) : (
          <button
            type="button"
            title={sendTitle}
            className={`absolute ${besideLastLine} right-3 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)] disabled:opacity-40 disabled:hover:bg-transparent`}
            onClick={performSend}
            disabled={!canSend || isCompacting}
          >
            <ReturnIcon className="h-[15px] w-[15px]" />
          </button>
        )}
      </div>

      {sendFailed && canSend && <p role="alert" className="pt-2 text-sm text-[var(--danger)]">Your message wasn't sent. Try again.</p>}
      <div data-testid="composer-tools" className="relative flex items-center justify-between gap-x-2 gap-y-1 whitespace-nowrap pt-1 @max-[600px]:flex-wrap">
        <div className="flex min-w-0 items-center gap-0.5 @[400px]:ml-1 @max-[600px]:max-w-[46%]">
          {environmentPicker}
          {modePill}
        </div>
        <RunStatus key={threadId} threadId={threadId} turnInFlight={turnInFlight} compaction={compaction} serverStartedAt={turnStartedAt} totalTokens={totalTokens} workflowTest={workflowTest} stopping={stopping} />
        <div className="flex min-w-0 items-center gap-0.5 @[520px]:gap-1.5 @[400px]:@max-[600px]:max-w-[50%] @max-[400px]:max-w-[calc(100%-6.75rem)]">
          {modelPicker}
          {effortPicker}
          {usageRing}
        </div>
      </div>
    </div>
    {openAttachment && (
      <AttachmentDialog view={openAttachment} threadId={threadId} onClose={() => setOpenAttachment(null)} onAnnotated={(url) => setPendingImages((prev) => withAnnotatedCopy(prev, openAttachment.name, url))} />
    )}
    {pastePreview !== null && (
      <TextLightbox text={pastePreview} onClose={() => setPastePreview(null)} />
    )}
    </>
  );
}
