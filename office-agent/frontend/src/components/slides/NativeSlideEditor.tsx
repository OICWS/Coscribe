import { createPortal } from "react-dom";
import { useRef, useState } from "react";
import { editNative, type NativeAction, type NativeDeck } from "../../lib/nativeSlides";
import type { SlideInfo } from "../../lib/slides";

const control = "rounded-md border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5 text-xs text-[var(--fg)] hover:bg-[var(--card-bg)] disabled:opacity-40";
const bar = "flex flex-wrap items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--bg)] p-1.5 text-xs text-[var(--fg)] shadow-[var(--panel-shadow)]";

interface Props {
  toolbar: HTMLDivElement | null;
  threadId: string;
  path: string;
  deck: NativeDeck;
  slide: SlideInfo;
  index: number;
  refresh: () => void;
}

/** Preserve the Office drawing. Hit areas follow object-contain, including on 4:3 slides. */
export function NativeSlideEditor({ toolbar, threadId, path, deck, slide, index, refresh }: Props) {
  const page = deck.slides[index];
  const [selected, select] = useState<number | null>(null);
  const [failure, setFailure] = useState("");
  const [saving, setSaving] = useState(false);
  const card = useRef<HTMLDivElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const field = useRef<HTMLInputElement>(null);
  if (!page) return null;
  const object = page.objects.find((item) => item.id === selected);
  const top = slide.elements.find((item) => Number(item.id) === selected)?.box[1] ?? 1;
  const ratio = deck.ratio / (16 / 9);
  const save = async (change: NativeAction) => {
    if (saving) return;
    setSaving(true);
    setFailure("");
    try {
      const result = await editNative(threadId, path, deck.version, page.id, change);
      if (result.version === deck.version) setSaving(false);
      refresh();
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "Could not save the presentation.");
      setSaving(false);
    }
  };
  const insert = (file: File) => {
    if (!["image/png", "image/jpeg", "image/gif"].includes(file.type) || file.size > 15 * 1024 * 1024) {
      setFailure("Choose a PNG, JPEG or GIF up to 15 MB.");
      return;
    }
    void save({ action: "picture", file });
  };
  return (
    <div
      ref={card}
      tabIndex={0}
      aria-label="PowerPoint objects"
      className="absolute inset-0 outline-none"
      onKeyDown={(e) => {
        if (e.key === "Escape") select(null);
        if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement) return e.stopPropagation();
        if ((e.ctrlKey || e.metaKey) && ["z", "y"].includes(e.key.toLowerCase())) {
          e.preventDefault();
          e.stopPropagation();
          const action = e.shiftKey || e.key.toLowerCase() === "y" ? "redo" : "undo";
          if (deck[action]) void save({ action });
        }
      }}
      onPaste={(e) => {
        const file = Array.from(e.clipboardData.files).find((item) => item.type.startsWith("image/"));
        if (!file) return;
        e.preventDefault();
        e.stopPropagation();
        insert(file);
      }}
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); e.stopPropagation(); }
      }}
      onDrop={(e) => {
        const file = e.dataTransfer.files[0];
        if (!file) return;
        e.preventDefault();
        e.stopPropagation();
        insert(file);
      }}
    >
      <div
        className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 overflow-hidden"
        style={{ width: `${100 * Math.min(1, ratio)}%`, height: `${100 * Math.min(1, 1 / ratio)}%` }}
        onClick={() => { select(null); card.current?.focus(); }}
      >
        {slide.elements.map(({ id, box: [x, y, w, h], label }, at) => (
          <button
            type="button"
            key={at}
            disabled={saving}
            aria-label={`Select ${label}`}
            aria-pressed={selected === Number(id)}
            className="absolute hover:ring-1 hover:ring-[var(--accent)] aria-pressed:ring-2 aria-pressed:ring-[var(--accent)]"
            style={{ left: `${100*x}%`, top: `${100*y}%`, width: `${100*w}%`, height: `${100*h}%` }}
            onClick={(e) => { e.stopPropagation(); select(Number(id)); }}
            onDoubleClick={() => { field.current?.focus(); field.current?.select(); }}
          />
        ))}
      </div>
      {toolbar && createPortal(<NativeControls {...{ page, deck, picker, insert, select, save, selected, saving }} />, toolbar)}
      {selected !== null && (
        <div className={`absolute left-2 ${top < 0.5 ? "bottom-2" : "top-2"} z-10 max-w-[calc(100%-1rem)] ${bar}`}>
          <ObjectForm key={selected} {...{ object, saving, save, field }} />
          <button className={control} onClick={() => select(null)}>Close</button>
        </div>
      )}
      {failure && <div role="alert" className={`absolute bottom-2 left-2 z-10 ${bar}`}>{failure}<button className={control} onClick={refresh}>Refresh</button></div>}
    </div>
  );
}

type Page = NativeDeck["slides"][number];
type Save = (change: NativeAction) => Promise<void>;
type Input = React.RefObject<HTMLInputElement | null>;

function NativeControls({ page, deck, picker, insert, select, save, selected, saving }: {
  page: Page; deck: NativeDeck; picker: Input; insert: (file: File) => void;
  select: (id: number | null) => void; save: Save; selected: number | null; saving: boolean;
}) {
  return (
    <fieldset disabled={saving} className="flex min-w-0 flex-wrap items-center gap-1 border-b border-[var(--border)] px-3 py-1.5 text-xs">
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
      {saving && <span role="status">Saving…</span>}
    </fieldset>
  );
}

function ObjectForm({ object, save, saving, field }: {
  object?: Page["objects"][number]; save: Save; saving: boolean; field: Input;
}) {
  const [confirm, setConfirm] = useState(false);
  if (!object?.actions.length) return <span>This object can only be edited in PowerPoint.</span>;
  const target = object.id;
  return (
    <fieldset disabled={saving} className="flex min-w-0 flex-wrap items-center gap-1">
      <span className="max-w-36 truncate px-2">{object.name}</span>
      {object.actions.includes("text") && (
        <form className="flex min-w-0 gap-1" onSubmit={(e) => {
          e.preventDefault();
          if (field.current) void save({ action: "text", target, value: field.current.value });
        }}>
          <input className={`${control} min-w-0`} aria-label="Object text" ref={field} maxLength={10000} defaultValue={object.text} />
          <button className={control}>Apply text</button>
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
