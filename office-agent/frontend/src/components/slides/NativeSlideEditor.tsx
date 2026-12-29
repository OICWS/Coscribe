import { createPortal } from "react-dom";
import { useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { editNative, type NativeAction } from "../../lib/nativeSlides";
import { slideCanvas, type SlideDeck, type SlideInfo } from "../../lib/slides";
import type { SlideSave } from "../../lib/slideEditing";
import type { Box } from "../../lib/slideSource";
import { ConfirmDialog } from "../ConfirmDialog";
import { CheckIcon, TextToolIcon, TrashIcon } from "../icons";
import { Selection, useDeselectOnStageClick } from "./SlideEditor";
import { FormatBarFrame, SelectionTools, Toggle } from "./SlideFormatBar";
import { SlideInsertBar } from "./SlideInsertBar";
import { slideWriter } from "./SlideRecovery";
import { pictureInput } from "./slidePictures";
import { caretAt, useStopOnOutsidePress } from "./useTextEditing";

export interface NativeControls {
  blocked: () => boolean;
  step: (action: "undo" | "redo") => void;
}

type NativeDeck = NonNullable<SlideDeck["native"]>;

interface Props {
  toolbar: HTMLDivElement | null;
  threadId: string;
  path: string;
  deck: NativeDeck;
  refreshing: boolean;
  slide: SlideInfo;
  index: number;
  zoom: number;
  controls: React.Ref<NativeControls>;
  clearNotice: () => void;
  refresh: (result?: SlideSave, action?: "undo" | "redo") => void;
}

type NativeObject = NativeDeck["slides"][number]["objects"][number];

function refusal(object?: NativeObject) {
  if (object?.textRefusal) return `${object.textRefusal} Edit the text in PowerPoint.`;
  // A single OOXML run can itself contain a literal line break.
  if (/[\r\n]/.test(object?.text ?? "")) return "Edit multiline text in PowerPoint.";
  if (!object?.actions.length || (object.actions.includes("text") && object.text === undefined)) return "This object can only be edited in PowerPoint.";
  return "";
}

function useNativeEditing({ threadId, path, deck, refreshing, slide, index, zoom, controls, clearNotice, refresh }: Props) {
  const page = deck.slides[index];
  const [selected, setSelected] = useState<number | null>(null);
  const [typing, setTyping] = useState<{ point?: { x: number; y: number } } | null>(null);
  const [failure, setFailure] = useState("");
  const [saving, setSaving] = useState(false);
  const writer = useMemo(() => slideWriter(threadId, path, setFailure), [threadId, path]);
  const busy = saving || refreshing;
  const card = useRef<HTMLDivElement>(null);
  const hit = useRef<HTMLButtonElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const objectAt = (at: number) => page?.objects.find((item) => item.id === Number(slide.elements[at].id));
  const object = selected === null ? undefined : objectAt(selected);

  const hasDraft = () => {
    if (!field.current || field.current.value === object?.text) return false;
    field.current.focus();
    return true;
  };
  const blocked = () => busy || hasDraft();
  const select = (at: number | null) => {
    if (blocked()) return false;
    setTyping(null);
    setSelected(at);
    setFailure("");
    return true;
  };
  useDeselectOnStageClick(card, () => select(null));

  const save = async (change: NativeAction) => {
    if (!page || busy || (change.action !== "text" && hasDraft())) return;
    clearNotice();
    setSaving(true);
    setFailure("");
    try {
      const acknowledge = change.action === "text"
        ? writer(deck.version, { index, target: change.target, text: change.value }, page.draftFingerprint) : null;
      const result = await editNative(threadId, path, deck.version, page.id, change);
      acknowledge?.();
      refresh(result, change.action === "undo" || change.action === "redo" ? change.action : undefined);
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "Could not save the presentation.");
      field.current?.focus();
    } finally {
      setSaving(false);
    }
  };

  useImperativeHandle(controls, () => ({ blocked, step: (action) => void save({ action }) }));

  const start = (at: number, point?: { x: number; y: number }) => {
    if (!select(at)) return;
    const target = objectAt(at);
    if (target?.actions.includes("text") && !refusal(target)) setTyping({ point });
  };
  useLayoutEffect(() => {
    alignBaseline(field.current);
    if (field.current) fitPreview(field.current, object);
  }, [typing, zoom, object]);
  useLayoutEffect(() => {
    const input = field.current;
    if (!typing || !input) return;
    input.focus({ preventScroll: true });
    const caret = typing.point && caretAt(input, typing.point);
    if (caret) input.setSelectionRange(caret.offset, caret.offset);
    else input.select();
  }, [typing]);

  const stop = (explicit = false) => {
    if (busy || !field.current || !object) return;
    const value = field.current.value;
    if (value === object.text) {
      setTyping(null);
      setFailure("");
      if (explicit) hit.current?.focus({ preventScroll: true });
    } else if (/[\r\n]/.test(value)) {
      clearNotice();
      setFailure("Remove the line breaks to save this text.");
    } else if (explicit || !failure) {
      void save({ action: "text", target: object.id, value });
    }
  };
  useStopOnOutsidePress(!!typing, () => field.current, stop);

  const insert = (file: File) => {
    if (["image/png", "image/jpeg", "image/gif"].includes(file.type) && file.size <= 15 * 1024 * 1024) void save({ action: "picture", file });
    else {
      clearNotice();
      setFailure("Choose a PNG, JPEG or GIF up to 15 MB.");
    }
  };
  const record = (text: string) => {
    if (!object) return;
    setFailure("");
    const clear = writer(deck.version, { index, target: object.id, text }, page?.draftFingerprint);
    if (text === object.text) clear();
  };
  const discard = () => { setTyping(null); setSelected(null); setFailure(""); refresh(); };
  return { page, card, hit, field, object, selected, typing, failure, setFailure, busy, saving, select, start, stop, save, insert, record, discard };
}

/** Office places the baseline one em into a 1.2 em line. Chromium splits the
 * remaining leading around the actual font, including local substitutes. */
function alignBaseline(field: HTMLTextAreaElement | null) {
  if (!field) return;
  const context = document.createElement("canvas").getContext("2d");
  if (!context) return;
  const style = getComputedStyle(field);
  context.font = style.font;
  const { fontBoundingBoxAscent, fontBoundingBoxDescent } = context.measureText(field.value || "M");
  const baseline = Math.floor((parseFloat(style.lineHeight) + fontBoundingBoxAscent - fontBoundingBoxDescent) / 2);
  const shift = parseFloat(style.fontSize) - baseline;
  if (!Number.isFinite(shift)) return;
  field.style.removeProperty("--native-baseline");
  // CSS clips negative padding. In a centred box the other edge has to
  // supply the missing half of the shift when an inset reaches zero.
  let offset = shift;
  if (style.alignContent.includes("center")) {
    offset += Math.max(0, shift - parseFloat(style.paddingBottom));
    offset -= Math.max(0, -shift - parseFloat(style.paddingTop));
  }
  field.style.setProperty("--native-baseline", `${offset}px`);
}

/** Constrain the original run to the renderer's lines without inserting
 * newlines into the draft. Let changed text flow in the full shape again. */
function fitPreview(field: HTMLTextAreaElement, object?: NativeObject) {
  field.style.removeProperty("padding-inline");
  field.style.removeProperty("letter-spacing");
  if (!object?.text || field.value !== object.text) return;
  const { previewLines, previewWidth } = object.textStyle ?? {};
  if (!previewLines && !previewWidth) return;
  const lines = previewLines ?? [object.text];
  const style = getComputedStyle(field);
  const ctx = document.createElement("canvas").getContext("2d");
  if (!ctx) return;
  ctx.font = style.font;
  const left = parseFloat(style.paddingLeft);
  const right = parseFloat(style.paddingRight);
  const available = field.clientWidth - left - right;
  const widths = lines.map((line) => ctx.measureText(line).width);
  // A substitute can be a whole character wider than the Office line
  // even with the same breaks. Ignore small differences from hinting.
  const painted = (previewWidth ?? 1) * field.clientWidth;
  const limit = Math.max(...widths) - painted > parseFloat(style.fontSize)
    ? Math.min(available - 1, painted) : available - 1;
  const spacing = Math.min(0, ...widths.map((w, i) => (limit - w) / lines[i].length));
  if (spacing < -0.1 * parseFloat(style.fontSize)) return;
  if (spacing < 0) field.style.letterSpacing = `${spacing}px`;
  if (!previewLines) return;
  const longest = Math.max(...widths.map((w, i) => w + lines[i].length * spacing));
  const extra = Math.max(0, available - longest - 1);
  const start = style.textAlign === "center" ? extra / 2 : style.textAlign === "right" ? extra : 0;
  field.style.paddingInline = `${left + start}px ${right + extra - start}px`;
}

/** Scale from the Office page, excluding any bars around its preview. */
function textStyle(style: NativeObject["textStyle"], pxPerPt: number): CSSProperties {
  if (!style) return {};
  const [top, right, bottom, left] = style.insetsPt.map((pt) => Math.max(0, pt * pxPerPt));
  // Match the Office renderer's substitutes when Calibri is unavailable.
  const fallback = style.fontFamily.toLowerCase() === "calibri" ? 'Carlito, "Noto Sans", sans-serif' : "sans-serif";
  return {
    fontFamily: style.fontFamily ? `${JSON.stringify(style.fontFamily)}, ${fallback}` : undefined,
    fontSize: style.fontSizePt * pxPerPt,
    fontWeight: style.bold ? "bold" : "normal",
    fontStyle: style.italic ? "italic" : "normal",
    textAlign: style.align,
    lineHeight: 1.2,
    alignContent: { top: "start", middle: "safe center", bottom: "safe end" }[style.anchor],
    paddingTop: `calc(${top}px + var(--native-baseline, 0px))`,
    paddingRight: right,
    paddingBottom: `calc(${bottom}px - var(--native-baseline, 0px))`,
    paddingLeft: left,
  };
}

export function NativeSlideEditor(props: Props) {
  const { toolbar, slide, deck, zoom } = props;
  const editing = useNativeEditing(props);
  const { page, card, hit, field, object, selected, typing, failure, busy, saving } = editing;
  if (!page) return null;
  // The preview is an object-contain image. Native boxes are fractions of that
  // image, excluding any letterboxing, while the shared controls use canvas px.
  const canvas = slideCanvas(slide.pageSize);
  const width = Math.min(canvas.width, canvas.height * deck.ratio);
  const height = width / deck.ratio;
  const boxes = slide.elements.map(({ box: [x, y, w, h] }): Box =>
    [(canvas.width - width) / 2 + x * width, (canvas.height - height) / 2 + y * height, w * width, h * height]);
  const box = selected === null ? null : boxes[selected];
  const place = ([x, y, w, h]: Box) => ({ left: x * zoom, top: y * zoom, width: w * zoom, height: h * zoom });

  const problem = failure && (
    <div role="alert" className="flex flex-wrap items-center gap-2 whitespace-normal text-xs">
      {failure}
      <button type="button" onClick={() => editing.setFailure("")}>Dismiss</button>
      <button type="button" disabled={busy} onClick={editing.discard}>Discard and refresh</button>
    </div>
  );
  return (
    <div
      ref={card}
      tabIndex={0}
      aria-label="PowerPoint objects"
      className="absolute inset-0 cursor-default outline-none"
      onKeyDown={(e) => {
        if (e.key === "Escape" && selected !== null && !e.nativeEvent.isComposing) {
          // Deselect without also collapsing the expanded viewer behind the editor.
          e.stopPropagation();
          editing.select(null);
        }
      }}
      {...pictureInput(editing.insert)}
    >
      {toolbar && createPortal(<SlideInsertBar pictureOnly disabled={busy} onInsert={(file) => file instanceof File && editing.insert(file)} />, toolbar)}
      <div className="absolute inset-0 overflow-hidden" onClick={() => { card.current?.focus(); editing.select(null); }}>
        {slide.elements.map(({ label }, at) => (
          <button
            type="button"
            key={at}
            ref={selected === at ? hit : undefined}
            disabled={busy}
            aria-label={`Select ${label}`}
            aria-pressed={selected === at}
            className="absolute cursor-default"
            style={place(boxes[at])}
            onClick={(e) => { e.stopPropagation(); editing.select(at); }}
            onDoubleClick={(e) => editing.start(at, { x: e.clientX, y: e.clientY })}
            onKeyDown={(e) => {
              if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
              e.preventDefault();
              editing.start(at);
            }}
          />
        ))}
      </div>
      {box && selected !== null ? (
        <>
          {typing && object && (
            <textarea
              key={object.id} aria-label="Object text" ref={field} maxLength={10000}
              rows={1} wrap={object.textStyle?.wrap === false ? "off" : "soft"} readOnly={busy} defaultValue={object.text}
              className="absolute resize-none overflow-auto bg-[var(--bg)] text-[var(--fg)] outline-none"
              style={{ ...place(box), ...textStyle(object.textStyle, height * zoom / deck.heightPt) }}
              onChange={(e) => {
                fitPreview(e.currentTarget, object);
                editing.record(e.currentTarget.value);
              }}
              onKeyDown={(e) => {
                e.stopPropagation();
                if ((e.key === "Enter" || e.key === "Escape") && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  editing.stop(true);
                }
              }}
            />
          )}
          <Selection box={box} zoom={zoom} handles={false} line={null} />
          <FormatBarFrame x={box[0] * zoom} y={box[1] * zoom} bottom={(box[1] + box[3]) * zoom}
            width={canvas.width * zoom} wrap anchor={{ frame: { box, neighbours: [], typing: !!typing }, zoom }}>
            {problem || (busy ? <span role="status">{saving ? "Saving…" : "Refreshing…"}</span> :
              <ObjectActions key={selected} object={object} typing={!!typing} edit={() => editing.start(selected)} save={editing.save} />)}
          </FormatBarFrame>
        </>
      ) : problem && <div className="absolute rounded-xl bg-[var(--bg)] p-2">{problem}</div>}
    </div>
  );
}

function ObjectActions({ object, save, typing, edit }: {
  object?: NativeObject; save: (action: NativeAction) => Promise<void>; typing: boolean; edit: () => void;
}) {
  const [confirm, setConfirm] = useState(false);
  const [colour, setColour] = useState("#2868d7");
  const reason = refusal(object);
  const canEditText = !reason && object?.actions.includes("text");
  const divider = <span aria-hidden className="mx-1 h-5 border-l border-[var(--border)]" />;
  return (
    <>
      {reason && <span role="status" className="max-w-80 whitespace-normal px-2 text-xs">{reason}</span>}
      {canEditText && (
        <Toggle label="Edit text" on={typing} onClick={edit}><TextToolIcon className="h-4 w-4" /></Toggle>
      )}
      {object?.actions.includes("fill") && <form className="flex items-center gap-0.5" onSubmit={(e) => {
        e.preventDefault();
        void save({ action: "fill", target: object.id, value: colour });
      }}>
        {canEditText && divider}
        <label className="relative flex h-8 w-8 items-center justify-center rounded-lg focus-within:ring-2 focus-within:ring-[var(--accent)] has-enabled:hover:bg-[var(--card-bg)]">
          <input aria-label="Fill colour" disabled={typing} type="color" value={colour} onChange={(e) => setColour(e.currentTarget.value)}
            className="peer absolute inset-0 h-full w-full cursor-pointer opacity-0 disabled:cursor-default" />
          <span aria-hidden className="pointer-events-none h-[18px] w-[18px] rounded border border-black/15 peer-disabled:opacity-60" style={{ background: colour }} />
        </label>
        <Toggle label="Apply fill" on={false} disabled={typing} onClick={(e) => e.currentTarget.form?.requestSubmit()}>
          <CheckIcon className="h-4 w-4" />
        </Toggle>
        {object.actions.includes("delete") && divider}
      </form>}
      {object?.actions.includes("delete") && (
        <Toggle label="Delete object" on={false} disabled={typing} onClick={() => setConfirm(true)}>
          <TrashIcon className="h-4 w-4" />
        </Toggle>
      )}
      <SelectionTools />
      {confirm && object && <ConfirmDialog title="Delete object?" description={object.name} confirmLabel="Confirm delete"
        onCancel={() => setConfirm(false)} onConfirm={() => { setConfirm(false); void save({ action: "delete", target: object.id }); }} />}
    </>
  );
}
