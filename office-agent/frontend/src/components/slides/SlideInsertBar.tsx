import { copy } from "./copy";
import { useRef, useState } from "react";
import type { Insert } from "../../lib/slideSource";
import { ChevronDownIcon, TextToolIcon } from "../icons";
import { SlideMenu, type MenuEntry } from "./SlideMenu";
import { PictureIcon, ShapesIcon, TableIcon } from "./formatIcons";

const button = "flex h-8 w-8 items-center justify-center rounded-lg text-[var(--fg)] hover:bg-[var(--card-bg)] disabled:opacity-40 disabled:hover:bg-transparent";
const shapeLabels = (): [string, Extract<Insert, { kind: "shape" }>["shape"]][] => [
  [copy("rectangle"), "rect"],
  [copy("roundedRectangle"), "round-rect"],
  [copy("ellipse"), "ellipse"],
  [copy("triangle"), "triangle"],
  [copy("arrow"), "arrow"],
  [copy("line"), "line"],
];

/** The card at the stage's top left: a text box, a picture, a table or a shape, added to the
 * middle of the slide and selected. */
export function SlideInsertBar({
  disabled,
  onInsert,
  pictureOnly,
}: {
  pictureOnly?: boolean;
  disabled: boolean;
  onInsert: (insert: Insert | File) => void;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [shapes, setShapes] = useState<DOMRect | null>(null);
  const insertion = (label: string) => ({
    "aria-label": label,
    title: pictureOnly ? copy("unavailableForImportedSlides", { label }) : label,
    disabled: disabled || pictureOnly,
  });
  return (
    <div className="absolute left-4 top-4 z-10 flex h-11 items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--bg)] px-1.5 shadow-[var(--panel-shadow)]">
      <button type="button" {...insertion(copy("addATextBox"))} className={button} onClick={pictureOnly ? undefined : () => onInsert({ kind: "text" })}>
        <TextToolIcon className="h-[17px] w-[17px]" />
      </button>
      <button type="button" title={copy("insertAPicture")} aria-label={copy("insertAPicture")} disabled={disabled} className={button} onClick={() => fileRef.current?.click()}>
        <PictureIcon className="h-[17px] w-[17px]" />
      </button>
      <button type="button" {...insertion(copy("insertATable"))} className={button} onClick={pictureOnly ? undefined : () => onInsert({ kind: "table" })}>
        <TableIcon className="h-[17px] w-[17px]" />
      </button>
      <button
        type="button"
        {...insertion(copy("insertAShape"))}
        aria-haspopup={pictureOnly ? undefined : "menu"}
        className="flex h-8 items-center gap-0.5 rounded-lg px-1.5 text-[var(--fg)] hover:bg-[var(--card-bg)] disabled:opacity-40 disabled:hover:bg-transparent"
        onClick={pictureOnly ? undefined : (e) => setShapes(e.currentTarget.getBoundingClientRect())}
      >
        <ShapesIcon className="h-[17px] w-[17px]" />
        <ChevronDownIcon className="h-3 w-3 text-[var(--muted)]" />
      </button>
      <input
        ref={fileRef}
        type="file"
        hidden
        accept={pictureOnly ? "image/png,image/jpeg,image/gif" : "image/png,image/jpeg,image/gif,image/webp"}
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) onInsert(file);
          e.target.value = "";
        }}
      />
      {shapes && !pictureOnly && (
        <SlideMenu
          anchor={shapes}
          label={copy("shapes")}
          width={200}
          align="left"
          entries={[
            ...shapeLabels().map(([label, shape]): MenuEntry => ({ label, onSelect: () => onInsert({ kind: "shape", shape }) })),
            "divider",
            { label: copy("rowContainer"), onSelect: () => onInsert({ kind: "container", layout: "row" }) },
            { label: copy("columnContainer"), onSelect: () => onInsert({ kind: "container", layout: "column" }) },
          ]}
          onClose={() => setShapes(null)}
        />
      )}
    </div>
  );
}
