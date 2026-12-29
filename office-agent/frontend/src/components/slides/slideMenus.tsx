import { RestoreEditsIcon } from "./slideIcons";
import { copy } from "./copy";
import { ZOOM_STEPS, stepZoom, zoomLabel, type SlideExport } from "../../lib/slides";
import { BookOpenIcon, PlayIcon } from "../icons";
import type { MenuEntry } from "./SlideMenu";
import type { SlidesView } from "./SlideStrip";
import type { useSlideHistory } from "./useSlideHistory";

/** The entries of the Slides panel's menus: zoom, download, present, and the presentation's own. */

export function zoomEntries(
  zoom: number,
  view: SlidesView,
  setZoom: (zoom: number | null) => void,
): MenuEntry[] {
  const now = (step: number) => Math.abs(step - zoom) < 1e-6;
  return [
    {
      label: copy("zoomIn"),
      hint: "Ctrl +",
      disabled: stepZoom(zoom, 1) === zoom,
      onSelect: () => setZoom(stepZoom(zoom, 1)),
    },
    {
      label: copy("zoomOut"),
      hint: "Ctrl −",
      disabled: stepZoom(zoom, -1) === zoom,
      onSelect: () => setZoom(stepZoom(zoom, -1)),
    },
    {
      label: view === "slide" ? copy("fitTheSlide") : copy("fitTheSlides"),
      onSelect: () => setZoom(null),
    },
    "divider",
    { note: copy("now", { value: zoomLabel(zoom) }) },
    ...ZOOM_STEPS.map((step) => ({
      label: zoomLabel(step),
      checked: now(step),
      disabled: now(step),
      onSelect: () => setZoom(step),
    })),
  ];
}

export function downloadEntries(download: (format: SlideExport) => void): MenuEntry[] {
  return [
    { label: "PDF (.pdf)", onSelect: () => download("pdf") },
    { label: copy("webPageHtml"), onSelect: () => download("html") },
    { label: copy("currentSlideAsAnImagePng"), onSelect: () => download("png") },
    "divider",
    { label: copy("powerpointCurrentFontsPptx"), onSelect: () => download("pptx") },
    { label: copy("powerpointBasicFontsPptx"), onSelect: () => download("pptx-basic") },
    { note: copy("basicFontsWorkOnAnyComputer") },
  ];
}

export function presentEntries(present: (withNotes: boolean) => void): MenuEntry[] {
  return [
    { label: copy("present"), icon: <PlayIcon className="h-4 w-4" />, onSelect: () => present(false) },
    { label: copy("presentWithSpeakerNotes"), icon: <BookOpenIcon className="h-4 w-4" />, onSelect: () => present(true) },
  ];
}

/** What only a deck's menu has, after the entries every artifact's menu has. */
export function deckEntries(history: ReturnType<typeof useSlideHistory>, askDiscard: () => void): MenuEntry[] {
  return [{ label: copy("discardMyEdits"), icon: <RestoreEditsIcon className="size-4" />, disabled: !history.canDiscard, onSelect: askDiscard }];
}

