import { slideWriter } from "./SlideRecovery";
import { createPortal } from "react-dom";
import { useImperativeHandle, useMemo, useRef, useState } from "react";
import { editNative, type NativeAction, type NativeDeck } from "../../lib/nativeSlides";
import type { SlideInfo } from "../../lib/slides";

const control = "rounded-md border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5 text-xs text-[var(--fg)] hover:bg-[var(--card-bg)] disabled:opacity-40";
const bar = "flex flex-wrap items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--bg)] p-1.5 text-xs text-[var(--fg)] shadow-[var(--panel-shadow)]";

interface Props {
  toolbar: HTMLDivElement | null;
  threadId: string;
  path: string;
  deck: NativeDeck;
  refreshing: boolean;
  slide: SlideInfo;
  index: number;
  blockNavigation: React.Ref<() => boolean>;
  refresh: () => void;
}

/** Preserve the Office drawing. Hit areas follow object-contain, including on 4:3 slides. */
export function NativeSlideEditor({ toolbar, threadId, path, deck, refreshing, slide, index, blockNavigation, refresh }: Props) {
  const page = deck.slides[index];
  const [selected, setSelected] = useState<number | null>(null);
  const [failure, setFailure] = useState("");
  const [saving, setSaving] = useState(false);
  const writer = useMemo(() => slideWriter(threadId, path, setFailure), [threadId, path]);
  const busy = saving || refreshing;
  const card = useRef<HTMLDivElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const object = page?.objects.find((item) => item.id === selected);
  const top = slide.elements.find((item) => Number(item.id) === selected)?.box[1] ?? 1;
  const ratio = deck.ratio / (16 / 9);
  const hasDraft = () => {
    if (!field.current || field.current.readOnly || field.current.value === (object?.text ?? "")) return false;
    setFailure("Apply text or close the editor to keep a private draft.");
    field.current.focus();
    return true;
  };
  // Switching the slide or the view unmounts this form, including a draft left by a rejected save.
  useImperativeHandle(blockNavigation, () => () => busy || hasDraft());
  if (!page) return null;
  const select = (id: number | null) => {
    if (!busy && !hasDraft()) setSelected(id);
  };
  const save = async (change: NativeAction) => {
    if (busy || (change.action !== "text" && hasDraft())) return;
    setSaving(true);
    setFailure("");
    try {
      const acknowledge = change.action === "text"
        ? writer(deck.version, { index, target: change.target, text: change.value }) : null;
      await editNative(threadId, path, deck.version, page.id, change);
      acknowledge?.();
      refresh();
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "Could not save the presentation.");
    } finally {
      setSaving(false);
    }
  };
  const insert = (file: File) => {
    if (validPicture(file)) void save({ action: "picture", file });
    else setFailure("Choose a PNG, JPEG or GIF up to 15 MB.");
  };
  return (
    <div
      ref={card}
      tabIndex={0}
      aria-label="PowerPoint objects"
      className="absolute inset-0 outline-none"
      onKeyDown={(e) => {
        if (e.key === "Escape" && !e.nativeEvent.isComposing && !busy && !hasDraft()) {
          setSelected(null);
          setFailure("");
        }
        handleHistory(e, deck, save);
      }}
      onPaste={(e) => takePicture(e, e.clipboardData.files, insert)}
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); e.stopPropagation(); }
      }}
      onDrop={(e) => takePicture(e, e.dataTransfer.files, insert)}
    >
      <div
        className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 overflow-hidden"
        style={{ width: `${100 * Math.min(1, ratio)}%`, height: `${100 * Math.min(1, 1 / ratio)}%` }}
        onClick={() => { card.current?.focus(); select(null); }}
      >
        {slide.elements.map(({ id, box: [x, y, w, h], label }, at) => (
          <button
            type="button"
            key={at}
            disabled={busy}
            aria-label={`Select ${label}`}
            aria-pressed={selected === Number(id)}
            className="absolute hover:ring-1 hover:ring-[var(--accent)] aria-pressed:ring-2 aria-pressed:ring-[var(--accent)]"
            style={{ left: `${100*x}%`, top: `${100*y}%`, width: `${100*w}%`, height: `${100*h}%` }}
            onClick={(e) => { e.stopPropagation(); select(Number(id)); }}
            onDoubleClick={() => { field.current?.focus(); field.current?.select(); }}
          />
        ))}
      </div>
      {toolbar && createPortal(<NativeControls {...{ page, deck, picker, insert, select, save, selected, saving, refreshing }} />, toolbar)}
      {selected !== null && (
        <div className={`absolute left-2 ${top < 0.5 ? "bottom-2" : "top-2"} z-10 max-w-[calc(100%-1rem)] ${bar}`}>
          <ObjectForm key={selected} record={(target, text) => writer(deck.version, { index, target, text })} {...{ object, busy, save, field }} />
          <button className={control} disabled={busy} onClick={() => { setFailure(""); setSelected(null); }}>Close</button>
        </div>
      )}
      {failure && (
        <div role="alert" className={`absolute left-2 top-1/2 z-20 max-w-[calc(100%-1rem)] -translate-y-1/2 ${bar}`}>
          {failure}
          <button className={control} onClick={() => setFailure("")}>Dismiss</button>
          <button className={control} disabled={busy} onClick={() => { setSelected(null); setFailure(""); refresh(); }}>Discard and refresh</button>
        </div>
      )}
    </div>
  );
}

type Page = NativeDeck["slides"][number];
type Save = (change: NativeAction) => Promise<void>;

function takePicture(e: React.SyntheticEvent, files: FileList, insert: (file: File) => void) {
  const file = Array.from(files).find((item) => item.type.startsWith("image/")) ?? files[0];
  if (!file) return;
  e.preventDefault();
  e.stopPropagation();
  insert(file);
}

function validPicture(file: File) {
  return ["image/png", "image/jpeg", "image/gif"].includes(file.type) && file.size <= 15 * 1024 * 1024;
}

function handleHistory(e: React.KeyboardEvent, deck: NativeDeck, save: Save) {
  if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement || e.target instanceof HTMLTextAreaElement) {
    e.stopPropagation();
    return;
  }
  if ((e.ctrlKey || e.metaKey) && ["z", "y"].includes(e.key.toLowerCase())) {
    e.preventDefault();
    e.stopPropagation();
    const action = e.shiftKey || e.key.toLowerCase() === "y" ? "redo" : "undo";
    if (deck[action]) void save({ action });
  }
}

function NativeControls({ page, deck, picker, insert, select, save, selected, saving, refreshing }: {
  page: Page; deck: NativeDeck; picker: React.RefObject<HTMLInputElement | null>; insert: (file: File) => void;
  select: (id: number | null) => void; save: Save; selected: number | null; saving: boolean; refreshing: boolean;
}) {
  return (
    <fieldset disabled={saving || refreshing} className="flex min-w-0 flex-wrap items-center gap-1 border-b border-[var(--border)] px-3 py-1.5 text-xs">
      <select className={`${control} max-w-44`} aria-label="Choose a PowerPoint object" value={selected ?? ""} onChange={(e) => select(e.target.value ? Number(e.target.value) : null)}>
        <option value="">Edit object</option>
        {page.objects.map((item, i) => <option key={i} value={item.id}>{item.name || `Object ${item.id}`}</option>)}
      </select>
      <input hidden type="file" ref={picker} accept="image/png,image/jpeg,image/gif" onChange={(e) => {
        const file = e.target.files?.[0];
        if (file) insert(file);
        e.target.value = "";
      }} />
      <button className={control} onClick={() => picker.current?.click()}>Insert picture</button>
      <button className={control} disabled={!deck.undo} onClick={() => void save({ action: "undo" })}>Undo</button>
      <button className={control} disabled={!deck.redo} onClick={() => void save({ action: "redo" })}>Redo</button>
      {(saving || refreshing) && <span role="status">{saving ? "Saving…" : "Refreshing…"}</span>}
    </fieldset>
  );
}

function ObjectForm({ object, save, busy, field, record }: {
  record: (target: number, text: string) => void;
  object?: Page["objects"][number]; save: Save; busy: boolean; field: React.RefObject<HTMLTextAreaElement | null>;
}) {
  const [confirm, setConfirm] = useState(false);
  if (!object || (!object.actions.length && !object.textRefusal)) return <span>This object can only be edited in PowerPoint.</span>;
  const target = object.id;
  // The native API accepts one line. Even a single OOXML run can contain a literal line break.
  const multiline = /[\r\n]/.test(object.text ?? "");
  return (
    <fieldset disabled={busy} className="flex min-w-0 flex-wrap items-center gap-1">
      <span className="max-w-36 truncate px-2">{object.name}</span>
      {object.textRefusal && <span role="status">{object.textRefusal} Edit the text in PowerPoint.</span>}
      {object.actions.includes("text") && (
        <form className="flex min-w-0 gap-1" onSubmit={(e) => {
          e.preventDefault();
          if (!multiline && field.current) void save({ action: "text", target, value: field.current.value });
        }}>
          <textarea
            className={`${control} min-w-0`} aria-label="Object text" ref={field} maxLength={10000}
            rows={multiline ? 3 : 1} wrap="off" readOnly={multiline} defaultValue={object.text}
            onChange={(e) => {
              record(target, e.currentTarget.value);
              const invalid = /[\r\n]/.test(e.currentTarget.value);
              e.currentTarget.setCustomValidity(invalid ? "Remove the line breaks before applying text." : "");
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.nativeEvent.isComposing && !multiline) {
                e.preventDefault();
                e.currentTarget.form?.requestSubmit();
              }
            }}
          />
          {multiline ? <span>Edit multiline text in PowerPoint.</span> : <button className={control}>Apply text</button>}
        </form>
      )}
      {object.actions.includes("fill") && <form className="flex items-center gap-1" onSubmit={(e) => {
        e.preventDefault();
        void save({ action: "fill", target, value: String(new FormData(e.currentTarget).get("colour")) });
      }}>
        <input aria-label="Fill colour" className="h-7 w-8" type="color" name="colour" defaultValue="#2868d7" />
        <button className={control}>Apply fill</button>
      </form>}
      {object.actions.includes("delete") && <button className={`${control} text-[var(--danger)]`} onClick={() => {
        if (confirm) void save({ action: "delete", target });
        else setConfirm(true);
      }}>{confirm ? "Confirm delete" : "Delete object"}</button>}
    </fieldset>
  );
}
