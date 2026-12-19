import { useState } from "react";
import { readBorder, readFill, readFit, setBorder, setFit } from "../../lib/slideShape";
import { setFill } from "../../lib/slideText";
import { ColourPicker, Divider, Toggle } from "./SlideFormatBar";
import { SlideMenu, type MenuEntry } from "./SlideMenu";
import { BORDERS, FITS } from "./SlideObjectProperties";
import { BorderIcon, LayersIcon, PictureIcon } from "./formatIcons";

type Popup = { name: "Shape fill" | "Picture fit" | "Border style" | "Arrange"; anchor: DOMRect };

/** Shortcuts to the same edits as the Image, Appearance and Arrange panels. */
export function ObjectTools({ element, colours, edit, arrange }: {
  element: Element;
  colours: string[];
  edit: (apply: (element: Element) => void) => void;
  arrange: MenuEntry[];
}) {
  const [open, setOpen] = useState<Popup | null>(null);
  const close = () => setOpen(null);
  const toggle = (name: Popup["name"]) => ({
    label: name,
    on: open?.name === name,
    onClick: (e: React.MouseEvent<HTMLButtonElement>) => setOpen({ name, anchor: e.currentTarget.getBoundingClientRect() }),
  });
  const fill = readFill(element);
  const border = readBorder(element);
  const entries = (): MenuEntry[] => {
    if (open?.name === "Picture fit") return FITS.map(({ value, title }) => ({
      label: title, checked: readFit(element) === value, onSelect: () => edit(el => setFit(el, value)),
    }));
    if (open?.name === "Border style") return BORDERS.map(kind => ({
      label: kind === "none" ? "No border" : kind === "solid" ? "Solid" : "Dashed",
      checked: border.kind === kind, onSelect: () => edit(el => setBorder(el, { ...border, kind })),
    }));
    return arrange;
  };
  return (
    <>
      {element.localName === "img" ? (
        <Toggle {...toggle("Picture fit")}><PictureIcon className="size-[18px]" /></Toggle>
      ) : (
        <Toggle {...toggle("Shape fill")}>
          <span className="size-5 rounded-[5px] border border-black/15" style={{ background: fill ?? "linear-gradient(135deg,white 45%,#e25555 46% 54%,white 55%)" }} />
        </Toggle>
      )}
      <Toggle {...toggle("Border style")}><BorderIcon className="size-[18px]" /></Toggle>
      <Divider />
      <Toggle {...toggle("Arrange")}><LayersIcon className="size-[18px]" /></Toggle>
      <Divider />
      {open && (open.name === "Shape fill" ? (
        <ColourPicker anchor={open.anchor} current={fill ?? "#FFFFFF"} colours={colours}
          onPick={colour => { edit(el => setFill(el, colour)); close(); }} onClose={close} />
      ) : <SlideMenu label={open.name} anchor={open.anchor} entries={entries()} onClose={close} />)}
    </>
  );
}
