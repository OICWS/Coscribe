import { PRESETS, elementsOf, hexColour, presetOf, retag, setStyle, styleOf, type Preset } from "../../lib/slideSource";
import { isUnderlined, setUnderline, textValues } from "../../lib/slideText";
import type { useTextEditing } from "./useTextEditing";
import type { Align, TextFormat } from "./SlideFormatBar";

type Change = (edit: (elements: Element[]) => void, redraw: boolean) => void;
const TEXT_TAGS = ["h1", "h2", "h3", "p", "ul", "ol"];
const HEADINGS = ["h1", "h2", "h3"];

/** What the format bar shows for element `at` and what its buttons do. While typing with words
 * selected, bold, italic, underline and colour apply to those words; otherwise every change is
 * to the whole element, after the typing is written back. */
export function useFormatting(
  doc: Document | null,
  at: number | null,
  editor: ReturnType<typeof useTextEditing>,
  change: Change,
) {
  const typing = at !== null && editor.typing === at;
  const el = doc && at !== null ? elementsOf(doc)[at] : null;
  const format = el && TEXT_TAGS.includes(el.localName) ? formatOf(el, typing) : null;
  const onWords = () => typing ? editor.selectedWords() : null;

  const whole = (edit: (el: Element) => void) => {
    if (at === null) return;
    if (typing) editor.stop();
    change((els) => edit(els[at]), false);
  };
  return {
    format,
    actions: {
      preset: (preset: Preset) =>
        whole((target) => {
          const { tag, size } = PRESETS[preset];
          const next = target.localName === "ul" || target.localName === "ol" ? target : retag(target, tag);
          setStyle(next, "font-size", size === null ? null : `${size}px`);
          if (HEADINGS.includes(next.localName)) setStyle(next, "font-weight", null);
        }),
      colour: () => {
        const selected = onWords();
        return (colour: string) => {
          if (selected) selected("foreColor", colour);
          else whole((target) => setStyle(target, "color", colour));
        };
      },
      toggle: (what: "bold" | "italic" | "underline" | "list") => {
        const selected = what === "list" ? null : onWords();
        if (selected) return selected(what);
        if (!format) return;
        whole((target) => toggled(target, what, format));
      },
      align: (align: Align) => whole((target) => setStyle(target, "text-align", align)),
    },
  };
}

function toggled(target: Element, what: "bold" | "italic" | "underline" | "list", format: TextFormat) {
  if (what === "bold") setStyle(target, "font-weight", format.bold ? "400" : "700");
  else if (what === "italic") setStyle(target, "font-style", format.italic ? "normal" : "italic");
  else if (what === "list") retag(target, format.list ? "p" : "ul");
  else setUnderline(target, !format.underline);
}

function formatOf(el: Element, typing: boolean): TextFormat {
  const size = Number.parseFloat(styleOf(el, "font-size") ?? "");
  const weight = styleOf(el, "font-weight");
  const section = el.ownerDocument.documentElement;
  const colour = styleOf(el, "color") ?? styleOf(section, "color") ?? "#000000";
  const command = (name: string) => typing && document.queryCommandState(name);
  return {
    preset: presetOf(el.localName, Number.isFinite(size) ? size : null),
    size: textValues(el).size,
    colour: hexColour(colour) ?? "#000000",
    bold: command("bold") || (weight ? weight === "bold" || Number(weight) >= 600 : HEADINGS.includes(el.localName)),
    italic: command("italic") || styleOf(el, "font-style") === "italic",
    underline: command("underline") || isUnderlined(el),
    list: el.localName === "ul" || el.localName === "ol",
    align: (["center", "right"].includes(styleOf(el, "text-align") ?? "") ? styleOf(el, "text-align") : "left") as Align,
  };
}
