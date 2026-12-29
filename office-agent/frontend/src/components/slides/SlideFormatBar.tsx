import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { PRESETS, type Preset } from "../../lib/slideSource";
import { CheckIcon, ChevronDownIcon, CloseIcon, FilterIcon, MoreIcon } from "../icons";
import { cornerSpread, textBarPosition, visibleSlide, type TextFrame } from "./useTextFrame";
import { copy } from "./copy";
import { SlideMenu } from "./SlideMenu";
import { AlignIcon, BoldIcon, CommentPlusIcon, ItalicIcon, ListIcon, UnderlineIcon } from "./formatIcons";

export type Align = "left" | "center" | "right";

/** What the bar shows for the selected text. */
export interface TextFormat {
  preset: Preset;
  size: number;
  colour: string;
  bold: boolean;
  italic: boolean;
  underline: boolean;
  list: boolean;
  align: Align;
}

type OpenPicker =
  | { kind: "preset"; anchor: DOMRect }
  | { kind: "colour"; anchor: DOMRect; apply: (colour: string) => void };

interface FormatActions {
  preset: (preset: Preset) => void;
  colour: () => (colour: string) => void;
  toggle: (what: "bold" | "italic" | "underline" | "list") => void;
  align: (align: Align) => void;
  comment: () => void;
  more: () => void;
}

/** The bar's height (h-10), to know whether it fits above the selection. */
const BAR_HEIGHT = 40;

const NEXT_ALIGN: Record<Align, Align> = { left: "center", center: "right", right: "left" };
const ALIGN_LABEL = { left: "alignLeft", center: "alignCenter", right: "alignRight" } as const;
const STYLE_LABEL = { Title: "title", Heading: "heading", Lead: "lead", Body: "body", Caption: "caption" } as const;

/** The floating bar over the selected element (design §3): for text its style, colour, bold,
 * italic, underline, list and alignment; for anything, a comment and the properties panel. Pressing
 * one keeps the text's own selection, so a change applies to the words selected. */
export function SlideFormatBar({
  x,
  y,
  bottom,
  width,
  frame,
  zoom,
  text,
  colours,
  objectTools,
  actions,
}: {
  /** The selection's top-left and its bottom edge, and the editor's width, in the editor's px:
   * the bar sits above the selection, under it when there is no room above, and inside the
   * editor either way (the stage scrolls when something pokes out of it). */
  x: number;
  y: number;
  bottom: number;
  width: number;
  frame: TextFrame | null;
  zoom: number;
  /** Null when the element is not text. */
  text: TextFormat | null;
  colours: string[];
  objectTools?: ReactNode;
  actions: FormatActions;
}) {
  const [open, setOpen] = useState<OpenPicker | null>(null);
  const [compact, setCompact] = useState(false);
  const [more, setMore] = useState<DOMRect | null>(null);
  const noList = text?.preset === "Title" || text?.preset === "Heading";
  return (
    <FormatBarFrame x={x} y={y} bottom={bottom} width={width} anchor={frame && { frame, zoom, setCompact }} object={!!objectTools}>
      {text && (
        <>
          <button
            type="button"
            aria-label={copy("textStyle")}
            className="flex h-8 items-center gap-1.5 rounded-lg px-2 text-[15px] hover:bg-[var(--card-bg)]"
            onClick={(e) => setOpen({ kind: "preset", anchor: e.currentTarget.getBoundingClientRect() })}
          >
            {copy(STYLE_LABEL[text.preset])}
            <span className="text-[var(--muted)]">{Math.round(text.size)}</span>
            <ChevronDownIcon className="h-3.5 w-3.5 text-[var(--muted)]" />
          </button>
          <Toggle label={copy("bold")} on={text.bold} onClick={() => actions.toggle("bold")}>
            <BoldIcon className="h-4 w-4" />
          </Toggle>
          {!compact && <>
            <Toggle label={copy("italic")} on={text.italic} onClick={() => actions.toggle("italic")}>
              <ItalicIcon className="h-4 w-4" />
            </Toggle>
            <Toggle label={copy("underline")} on={text.underline} onClick={() => actions.toggle("underline")}>
              <UnderlineIcon className="h-4 w-4" />
            </Toggle>
          </>}
          <button
            type="button"
            aria-label={copy("textColour")}
            className="flex h-8 w-8 items-center justify-center rounded-lg hover:bg-[var(--card-bg)]"
            onClick={(e) => setOpen({ kind: "colour", apply: actions.colour(), anchor: e.currentTarget.getBoundingClientRect() })}
          >
            <span className="size-5 rounded-[5px] border border-black/15" style={{ background: text.colour }} />
          </button>
          <Divider />
          {compact ? (
            <Toggle label={copy("moreOptions")} on={!!more} onClick={e => setMore(e.currentTarget.getBoundingClientRect())}>
              <MoreIcon className="size-4" />
            </Toggle>
          ) : <>
            <Toggle label={copy("bulletedList")} on={text.list} disabled={noList} onClick={() => actions.toggle("list")}>
              <ListIcon className="h-4 w-4" />
            </Toggle>
            <Toggle label={copy(ALIGN_LABEL[NEXT_ALIGN[text.align]])} on={false} onClick={() => actions.align(NEXT_ALIGN[text.align])}>
              <AlignIcon align={text.align} className="h-4 w-4" />
            </Toggle>
            <Divider />
          </>}
        </>
      )}
      {objectTools}
      {(!compact || !text) && <SelectionTools actions={actions} object={!!objectTools} />}
      {more && compact && text && (
        <SlideMenu label={copy("moreOptions")} anchor={more} onClose={() => setMore(null)} entries={[
          { label: copy("italic"), checked: text.italic, onSelect: () => actions.toggle("italic") },
          { label: copy("underline"), checked: text.underline, onSelect: () => actions.toggle("underline") },
          { label: copy("bulletedList"), checked: text.list, disabled: noList, onSelect: () => actions.toggle("list") },
          { label: copy(ALIGN_LABEL[NEXT_ALIGN[text.align]]), onSelect: () => actions.align(NEXT_ALIGN[text.align]) },
          "divider", { label: copy("comment"), onSelect: actions.comment }, { label: copy("properties"), onSelect: actions.more },
        ]} />
      )}
      {open && text && <BarPopup open={open} text={text} colours={colours} actions={actions} onClose={() => setOpen(null)} />}
    </FormatBarFrame>
  );
}

/** The same trailing slots in both editors. Imports have no page source for these tools. */
export function SelectionTools({ actions, object }: { actions?: Pick<FormatActions, "comment" | "more">; object?: boolean }) {
  return (
    <>
      <Toggle label={copy("comment")} on={false} onClick={actions?.comment}>
        <CommentPlusIcon className={object ? "size-[18px]" : "h-4 w-4"} />
      </Toggle>
      <Toggle label={copy("properties")} on={false} onClick={actions?.more}>
        {object ? <FilterIcon className="size-[18px]" /> : <MoreIcon className="h-4 w-4" />}
      </Toggle>
    </>
  );
}

export function FormatBarFrame({ x, y, bottom, width, wrap, anchor, object, children }: {
  x: number; y: number; bottom: number; width: number; wrap?: boolean; children: ReactNode;
  object?: boolean;
  anchor?: { frame: TextFrame; zoom: number; setCompact?: (compact: boolean) => void } | null;
}) {
  const bar = useRef<HTMLDivElement>(null);
  const [barWidth, setBarWidth] = useState(0);
  const [height, setHeight] = useState(BAR_HEIGHT);
  const side = useRef<boolean | undefined>(undefined);
  useLayoutEffect(() => {
    const element = bar.current;
    const stage = element?.closest<HTMLElement>("[data-slide-stage]");
    const slide = element?.closest<HTMLElement>("[data-slide]");
    if (anchor && element && stage && slide) {
      const { frame, zoom, setCompact } = anchor;
      const position = () => {
        const visible = visibleSlide(stage, slide);
        setCompact?.(visible[2] < 460);
        // At high zoom only part of the slide fits. Measure the wrapped
        // PowerPoint controls inside that part before placing the bar.
        if (wrap) element.style.maxWidth = Math.max(0, visible[2] - 8) + "px";
        const extra = object ? cornerSpread(bottom - y) : 0;
        const pos = textBarPosition([x, y - extra, frame.box[2] * zoom, bottom - y + 2 * extra], frame.neighbours,
          visible, element.offsetWidth, element.offsetHeight, frame.typing ? side.current : undefined);
        if (!frame.typing || side.current === undefined) side.current = pos.above;
        element.style.left = pos.left + "px";
        element.style.top = pos.top + "px";
      };
      position();
      const observer = new ResizeObserver(position);
      observer.observe(stage);
      observer.observe(element);
      stage.addEventListener("scroll", position);
      return () => {
        observer.disconnect();
        stage.removeEventListener("scroll", position);
      };
    }
    setBarWidth(bar.current?.offsetWidth ?? 0);
    if (wrap) setHeight(bar.current?.offsetHeight ?? BAR_HEIGHT);
  }, [children, wrap, anchor, object, x, y, bottom, width]);
  const above = !anchor && y - 8 - height >= 0;
  const top = above ? y - 8 : Math.max(0, bottom + 8);
  return (
    <div
      ref={bar}
      data-format-bar
      className={`absolute z-20 flex ${wrap ? "min-h-10 w-max flex-wrap py-0.5" : "h-10"} ${above ? "-translate-y-full" : ""} items-center gap-0.5 whitespace-nowrap rounded-xl border border-[var(--border)] bg-[var(--bg)] px-1.5 shadow-[0_4px_16px_rgba(0,0,0,0.12)]
        ${object ? "motion-safe:animate-[slide-enter-fade_90ms_ease-out] [&>button]:transition-colors [&>button]:duration-100" : ""}`}
      style={anchor ? { width: "max-content" } : { maxWidth: wrap ? width - 8 : undefined, left: Math.max(4, Math.min(x, width - barWidth - 4)), top }}
      onPointerDown={(e) => e.stopPropagation()}
      onMouseDown={(e) => e.preventDefault()}
    >
      {children}
    </div>
  );
}

/** The text style menu or the colour picker, under the button that opened it. */
function BarPopup({
  open,
  text,
  colours,
  actions,
  onClose,
}: {
  open: OpenPicker;
  text: TextFormat;
  colours: string[];
  actions: FormatActions;
  onClose: () => void;
}) {
  if (open.kind === "colour") {
    return (
      <ColourPicker
        anchor={open.anchor}
        current={text.colour}
        colours={colours}
        onPick={(colour) => {
          open.apply(colour);
          onClose();
        }}
        onClose={onClose}
      />
    );
  }
  return (
    <SlideMenu
      anchor={open.anchor}
      label={copy("textStyle")}
      width={160}
      entries={(Object.keys(PRESETS) as Preset[]).map((preset) => ({
        label: copy(STYLE_LABEL[preset]),
        checked: preset === text.preset,
        onSelect: () => actions.preset(preset),
      }))}
      onClose={onClose}
    />
  );
}

export const Divider = () => <span className="mx-1 h-5 border-l border-[var(--border)]" />;

export function Toggle({
  label,
  on,
  disabled,
  onClick,
  children,
}: {
  label: string;
  on: boolean;
  disabled?: boolean;
  onClick?: (e: React.MouseEvent<HTMLButtonElement>) => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      title={onClick ? label : copy("unavailableForImportedSlides", { label })}
      aria-label={label}
      aria-pressed={on}
      disabled={disabled || !onClick}
      className={`flex h-8 w-8 items-center justify-center rounded-lg disabled:opacity-35 disabled:hover:bg-transparent ${on ? "bg-[var(--accent-soft)] text-[var(--accent-ink)]" : "hover:bg-[var(--card-bg)]"}`}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

/** The slide's own colours first (Theme), or any as hex (Custom). */
export function ColourPicker({
  anchor,
  current,
  colours,
  onPick,
  onClose,
}: {
  anchor: DOMRect;
  current: string;
  colours: string[];
  onPick: (colour: string) => void;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<"theme" | "custom">("theme");
  const [typed, setTyped] = useState(current);
  const valid = /^#[0-9a-fA-F]{6}$/.test(typed);
  const tabClass = (on: boolean) => `rounded-md px-2.5 py-1 text-[15px] ${on ? "bg-[var(--card-bg)] font-medium" : "text-[var(--muted)]"}`;
  return (
    <div
      role="dialog"
      aria-label={copy("colour")}
      className="fixed z-50 w-[300px] rounded-xl border border-[var(--border)] bg-[var(--bg)] p-2 shadow-[0_8px_28px_rgba(0,0,0,0.16)]"
      style={{
        left: Math.min(anchor.left, window.innerWidth - 308),
        // Above the field when there is no room for it below, as by the properties panel.
        ...(anchor.bottom + 360 > window.innerHeight ? { bottom: window.innerHeight - anchor.top + 6 } : { top: anchor.bottom + 6 }),
      }}
    >
      <div className="mb-1 flex items-center gap-1">
        <button type="button" className={tabClass(tab === "theme")} onClick={() => setTab("theme")}>
          {copy("theme")}
        </button>
        <button type="button" className={tabClass(tab === "custom")} onClick={() => setTab("custom")}>
          {copy("custom")}
        </button>
        <span className="flex-1" />
        <button type="button" aria-label={copy("close")} className="rounded p-1 text-[var(--muted)] hover:bg-[var(--card-bg)]" onClick={onClose}>
          <CloseIcon className="h-4 w-4" />
        </button>
      </div>
      {tab === "theme" ? (
        <div className="max-h-[260px] overflow-auto">
          {colours.map((colour) => (
            <button
              key={colour}
              type="button"
              className={`flex w-full items-center gap-3 rounded-lg px-2 py-1.5 text-left text-[15px] hover:bg-[var(--card-bg)] ${colour === current ? "bg-[var(--card-bg)]" : ""}`}
              onClick={() => onPick(colour)}
            >
              <span className="h-5 w-5 rounded border border-black/15" style={{ background: colour }} />
              <span className="flex-1">{colour}</span>
              {colour === current && <CheckIcon className="h-4 w-4 text-[var(--accent)]" />}
            </button>
          ))}
        </div>
      ) : (
        <form
          className="flex items-center gap-2 p-1"
          onSubmit={(e) => {
            e.preventDefault();
            if (valid) onPick(typed.toUpperCase());
          }}
        >
          <input type="color" aria-label={copy("pickColour")} value={valid ? typed : "#000000"} onChange={(e) => setTyped(e.target.value.toUpperCase())} />
          <input
            aria-label={copy("hexColour")}
            className="h-8 flex-1 rounded-lg border border-[var(--border)] bg-transparent px-2 text-[15px]"
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
          />
          <button type="submit" disabled={!valid} className="h-8 rounded-lg bg-[var(--accent)] px-3 text-sm text-white disabled:opacity-40">
            {copy("apply")}
          </button>
        </form>
      )}
    </div>
  );
}
