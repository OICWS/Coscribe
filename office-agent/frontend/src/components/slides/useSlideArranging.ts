import { useState } from "react";
import { arrangeSlides, getSlideParts, type Arrange, type SlideSave } from "../../lib/slideEditing";
import { defaultInk, slideLayouts, type SlideLayout } from "../../lib/slideLayouts";
import { accentOf, parseSection, styleOf } from "../../lib/slideSource";
import type { SlideDeck } from "../../lib/slides";
import type { MenuEntry } from "./SlideMenu";

/** New, copied, moved and deleted slides: the New slide dialog (its layouts in the look of the
 * slide it follows), the thumbnails' menu, and the change itself, after which the deck is read
 * again and the slide it names is shown. */
export function useSlideArranging({
  threadId,
  path,
  version,
  layoutDeck,
  onDone,
  onProblem,
}: {
  threadId: string;
  path: string;
  version: string | null;
  layoutDeck: () => Promise<SlideDeck | null>;
  onDone: (index: number, result: SlideSave) => void;
  onProblem: (message: string | null) => void;
}) {
  const [dialog, setDialog] = useState<{ after: number; layouts: SlideLayout[]; version: string } | null>(null);
  const [menu, setMenu] = useState<{ index: number; anchor: DOMRect; version: string } | null>(null);
  const fail = (e: unknown) => onProblem(e instanceof Error ? e.message : String(e));

  const act = (change: Arrange) => {
    if (!version) return;
    void arrangeSlides(threadId, path, version, change).then((result) => {
      onProblem(null);
      onDone(result.index, result);
    }, fail);
  };
  const openNew = (after: number) => {
    if (!version) return;
    const index = Math.max(after, 0);
    void Promise.all([layoutDeck(), getSlideParts(threadId, path, index)]).then(([deck, page]) => {
      const slide = deck?.slides[index];
      if (!deck?.version || !slide || slide.version !== page.version) {
        onProblem("This slide changed. Review the presentation before adding a slide.");
        return;
      }
      const layouts = slideLayouts(lookOf(page.source, slide.effective_background));
      setDialog({ after, layouts, version: deck.version });
    }, fail);
  };

  const menuEntries = (index: number, count: number): MenuEntry[] => [
    { label: "New slide after this", onSelect: () => openNew(index) },
    { label: "Duplicate", onSelect: () => act({ action: "duplicate", index }) },
    { label: "Delete", disabled: count <= 1, onSelect: () => act({ action: "delete", index }) },
  ];
  return {
    version,
    dialog: dialog?.version === version ? dialog : null,
    closeDialog: () => setDialog(null),
    pick: (layout: SlideLayout) => {
      if (dialog?.version === version) act({ action: "insert", index: dialog.after, source: layout.source });
      setDialog(null);
    },
    openNew,
    menu: menu?.version === version ? menu : null,
    setMenu: (target: { index: number; anchor: DOMRect } | null) => setMenu(target && version ? { ...target, version } : null),
    menuEntries,
    move: (index: number, to: number) => index !== to && act({ action: "move", index, to }),
  };
}

/** The look a new slide takes from the slide it follows. */
export function lookOf(source: string, inherited?: string | null) {
  const doc = parseSection(source);
  const section = doc.documentElement;
  const background = styleOf(section, "background") ?? inherited ?? "#FFFFFF";
  const text = styleOf(section, "color") ?? defaultInk(background, "#1F2937");
  return {
    background,
    pageSize: section.getAttribute("data-page-size"),
    text,
    muted: text,
    accent: accentOf(doc),
    font: styleOf(section, "font-family") ?? "Microsoft YaHei, Arial",
  };
}
