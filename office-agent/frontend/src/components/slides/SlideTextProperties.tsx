import { copy } from "./copy";
import {
  applyTextStyle,
  familyName,
  setAlign,
  setBold,
  setFill,
  setFont,
  setItalic,
  setLetterSpacing,
  setLineHeight,
  setList,
  setPadding,
  setSize,
  setUnderline,
  textValues,
  type DesignSystem,
  type ListKind,
  type TextAlign,
} from "../../lib/slideText";
import { AlignIcon, ItalicIcon, ListIcon, NumberedListIcon, UnderlineIcon } from "./formatIcons";
import { ColourField, MenuField, NumberField, Row, Section, Segmented } from "./PropertyRows";
import { setStyle } from "../../lib/slideSource";
import type { MenuEntry } from "./SlideMenu";

/** The element selected in the editor, and the way to change it: `edit` runs on the element in the
 * editor's section, which draws and saves it. */
export interface EditorSelection {
  kind: "text" | "table" | "image" | "shape" | "container" | "chart" | "drawing";
  element: Element;
  /** `redraw` for what the server draws as a picture: the slide is read again after the save. */
  edit: (change: (element: Element) => void, redraw?: boolean) => void;
  /** Saves a picture into the deck, for an image to take. */
  upload?: (file: File) => Promise<{ src: string; width: number; height: number } | null>;
  /** Its place in the stack, a copy of it, removing it: the panel's Arrange section. */
  arrange: MenuEntry[];
}

const ALIGNS: TextAlign[] = ["left", "center", "right", "justify"];
const listLabels = (): { value: ListKind; title: string }[] => [
  { value: "none", title: copy("noList") },
  { value: "bullet", title: copy("bulletedList") },
  { value: "numbered", title: copy("numberedList") },
];

/** A text box's properties: layout, text and appearance. What the .pptx cannot carry is not offered. */
export function TextProperties({ selection, design }: { selection: EditorSelection; design: DesignSystem | null }) {
  const v = textValues(selection.element);
  const edit = selection.edit;
  const fonts = design?.fonts.includes(v.font) ? design.fonts : [v.font, ...(design?.fonts ?? [])];
  const named = design?.styles.find((s) => s.id === v.styleId);
  return (
    <>
      <Section title={copy("layout")}>
        <Row label={copy("padding")}>
          <NumberField label={copy("padding")} unit="px" value={v.padding} onCommit={(n) => edit((el) => setPadding(el, n))} />
        </Row>
      </Section>
      <Section title={copy("text")}>
        <Row label={copy("textStyle")}>
          <MenuField
            label={copy("textStyle")}
            value={named?.name ?? copy("custom")}
            entries={(design?.styles ?? []).map((s) => ({
              label: s.name,
              hint: `${s.size}`,
              checked: s.id === v.styleId,
              onSelect: () => edit((el) => void applyTextStyle(el, s)),
            }))}
          />
        </Row>
        <Row label={copy("font")}>
          <MenuField label={copy("font")} value={familyName(v.font)} entries={fonts.map((f) => ({ label: familyName(f), checked: f === v.font, onSelect: () => edit((el) => setFont(el, f)) }))} />
        </Row>
        <Row label={copy("weight")}>
          <MenuField
            label={copy("weight")}
            value={v.bold ? copy("bold") : copy("regular")}
            entries={[
              { label: copy("regular"), checked: !v.bold, onSelect: () => edit((el) => setBold(el, false)) },
              { label: copy("bold"), checked: v.bold, onSelect: () => edit((el) => setBold(el, true)) },
            ]}
          />
        </Row>
        <Row label={copy("size")}>
          <NumberField label={copy("size")} unit="px" value={v.size} onCommit={(n) => edit((el) => setSize(el, n))} />
        </Row>
        <Row label={copy("spacing")}>
          <NumberField label={copy("lineHeight")} value={v.lineHeight} onCommit={(n) => edit((el) => setLineHeight(el, n))} />
          <NumberField label={copy("letterSpacing")} unit="px" value={v.letterSpacing} onCommit={(n) => edit((el) => setLetterSpacing(el, n))} />
        </Row>
        <Row label={copy("color")}>
          <ColourField label={copy("textColour")} value={v.colour} colours={design?.palette ?? []} onPick={(c) => edit((el) => setStyle(el, "color", c))} />
        </Row>
        <Row label={copy("emphasis")}>
          <div className="flex gap-1">
            <Toggle label={copy("italic")} on={v.italic} onClick={() => edit((el) => setItalic(el, !v.italic))} icon={<ItalicIcon className="h-4 w-4" />} />
            <Toggle label={copy("underline")} on={v.underline} onClick={() => edit((el) => setUnderline(el, !v.underline))} icon={<UnderlineIcon className="h-4 w-4" />} />
          </div>
        </Row>
        <Row label={copy("list")}>
          <Segmented
            label={copy("list")}
            value={v.list}
            choices={listLabels().map((l) => ({ ...l, icon: l.value === "none" ? <span className="text-xs">{copy("none")}</span> : l.value === "bullet" ? <ListIcon className="h-4 w-4" /> : <NumberedListIcon className="h-4 w-4" /> }))}
            onChange={(list) => edit((el) => void setList(el, list))}
          />
        </Row>
        <Row label={copy("align")}>
          <Segmented
            label={copy("align")}
            value={v.align}
            choices={ALIGNS.map((a) => ({ value: a, title: copy(({ left: "alignLeft", center: "alignCenter", right: "alignRight", justify: "alignJustify" } as const)[a]), icon: <AlignIcon align={a} className="h-4 w-4" /> }))}
            onChange={(align) => edit((el) => setAlign(el, align))}
          />
        </Row>
      </Section>
      <Section title={copy("appearance")}>
        <Row label={copy("background")}>
          <ColourField
            label={copy("background")}
            value={v.background}
            colours={design?.palette ?? []}
            onPick={(c) => edit((el) => setFill(el, c))}
            onClear={() => edit((el) => setFill(el, null))}
          />
        </Row>
      </Section>
    </>
  );
}

function Toggle({ label, on, icon, onClick }: { label: string; on: boolean; icon: React.ReactNode; onClick: () => void }) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      aria-pressed={on}
      className={`flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border)] ${on ? "bg-[var(--card-bg)] text-[var(--fg)]" : "text-[var(--muted)] hover:text-[var(--fg)]"}`}
      onClick={onClick}
    >
      {icon}
    </button>
  );
}
