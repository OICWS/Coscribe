import { copy } from "./copy";
import { useLayoutEffect, useRef, useState } from "react";
import type { getSlideParts, SavedSlide } from "../../lib/slideEditing";
import { ConfirmDialog } from "../ConfirmDialog";
import { ChevronRightIcon, TrashIcon } from "../icons";
import { ListIcon } from "./formatIcons";
import { ColourPicker, FormatBarFrame, Toggle } from "./SlideFormatBar";
import { SlideMenu } from "./SlideMenu";

type Groups = NonNullable<Awaited<ReturnType<typeof getSlideParts>>["groups"]>;
type Target = Parameters<Groups["box"]>[0];

interface Props {
  groups: Groups;
  node: Target;
  zoom: number;
  width: number;
  colours: string[];
  select: (node: Target | null) => void;
  starting?: () => boolean;
  saved: (save: SavedSlide) => void;
  failed: (error: unknown) => void;
}

type Popup = { type: "layers" | "colour"; anchor: DOMRect } | { type: "delete" };

/** The editor owns the initial hit and refreshes the page after a write.
 * Remount on target changes so a confirmation cannot follow selection. */
export function SlideGroupTarget(props: Props) {
  return props.groups.box(props.node) && <TargetFrame key={JSON.stringify([props.groups.revision, props.node.key])} {...props} />;
}

function useGroupFocus(popup: Popup | null) {
  const focus = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (popup) return;
    focus.current?.focus({ preventScroll: true });
  }, [popup]);
  return focus;
}

function targetName(groups: Groups, item: Target) {
  const kind = item.kind === "group" ? copy("group") : copy("icon");
  const label = item.key.startsWith("svg:") ? item.key.slice(4) : groups.children(groups.parent(item)).indexOf(item) + 1;
  return `${kind} · ${label}`;
}

function consume(event: React.KeyboardEvent) {
  event.stopPropagation();
  event.preventDefault();
}

function TargetFrame({ groups, node, zoom, width, colours, select, starting, saved, failed }: Props) {
  const [popup, setPopup] = useState<Popup | null>(null);
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState<{ x: number; y: number; dx: number; dy: number } | null>(null);
  const [x, y, w, h] = groups.box(node)!;
  const left = x * zoom + (drag?.dx ?? 0), top = y * zoom + (drag?.dy ?? 0);
  const group = node.kind === "group";
  const siblings = groups.children(group ? node : groups.parent(node));
  const focus = useGroupFocus(popup);
  const close = () => setPopup(null);
  const change = async (action: Parameters<Groups["edit"]>[1]) => {
    if (busy || (starting && !starting())) return;
    close();
    setBusy(true);
    try {
      saved(await groups.edit(node, action));
    } catch (error) {
      setBusy(false);
      failed(error);
    }
  };
  const movable = node.actions.includes("move");
  const controls = 1 + (group ? 1 : Number(node.actions.includes("tint")) + Number(node.actions.includes("delete")));
  const barX = left + (w * zoom - (controls * 34 + 12)) / 2;
  return (
    <>
      <div
        ref={focus}
        tabIndex={0}
        role="group"
        aria-label={targetName(groups, node)}
        aria-busy={busy}
        className={`absolute border-2 border-[var(--accent)] outline-none ${group ? "pointer-events-none" : movable ? "cursor-move touch-none" : ""}`}
        style={{ left, top, width: w * zoom, height: h * zoom }}
        onKeyDown={e => {
          if (e.key === "Escape" && (popup || drag)) {
            consume(e);
            close();
            setDrag(null);
            return;
          }
          if (busy || popup || drag || e.altKey || e.metaKey || e.ctrlKey) return;
          const key = e.key;
          if (key === "Enter" || key === "Escape" || key === "ArrowUp" || key === "ArrowDown") {
            consume(e);
            select(groups.navigate(node, key));
          } else if ((key === "Delete" || key === "Backspace") && node.actions.includes("delete")) {
            consume(e);
            setPopup({ type: "delete" });
          }
        }}
        onPointerDown={e => {
          e.stopPropagation();
          if (busy || !movable || e.button !== 0 || !e.isPrimary) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          setDrag({ x: e.clientX, y: e.clientY, dx: 0, dy: 0 });
        }}
        onPointerMove={e => {
          if (drag && e.currentTarget.hasPointerCapture(e.pointerId)) {
            setDrag({ ...drag, dx: e.clientX - drag.x, dy: e.clientY - drag.y });
          }
        }}
        onLostPointerCapture={() => setDrag(null)}
        onPointerUp={e => {
          if (!drag || !e.currentTarget.hasPointerCapture(e.pointerId)) return;
          setDrag(null);
          const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
          if (Math.hypot(dx, dy) >= 3) void change({ action: "move", dx: dx / zoom, dy: dy / zoom });
        }}
      />
      {!drag && !busy && (
        <FormatBarFrame x={barX} y={top} bottom={top + h * zoom} width={width}>
          <Toggle label={copy("layers")} on={popup?.type === "layers"} onClick={e => setPopup({ type: "layers", anchor: e.currentTarget.getBoundingClientRect() })}>
            <ListIcon className="h-4 w-4" />
          </Toggle>
          {group && <Toggle label={copy("enterGroup")} on={false} onClick={() => select(groups.navigate(node, "Enter"))}>
            <ChevronRightIcon className="h-4 w-4" />
          </Toggle>}
          {!group && node.refusal && <span role="status" className="px-2 text-xs">{copy("readOnlyIcon")}</span>}
          {node.actions.includes("tint") && <Toggle label={copy("iconColour")} on={popup?.type === "colour"} onClick={e => setPopup({ type: "colour", anchor: e.currentTarget.getBoundingClientRect() })}>
            <span className="h-[18px] w-[18px] rounded border border-black/15 bg-[conic-gradient(red,yellow,lime,aqua,blue,magenta,red)]" />
          </Toggle>}
          {node.actions.includes("delete") && <Toggle label={copy("deleteIcon")} on={false} onClick={() => setPopup({ type: "delete" })}>
            <TrashIcon className="h-4 w-4" />
          </Toggle>}
        </FormatBarFrame>
      )}
      {popup?.type === "layers" && <SlideMenu anchor={popup.anchor} label={copy("layers")} onClose={close}
        entries={[...siblings].reverse().map(item => ({
          label: targetName(groups, item), checked: item === node, disabled: !groups.box(item), onSelect: () => select(item),
        }))} />}
      {popup?.type === "colour" && <ColourPicker anchor={popup.anchor} current="" colours={colours}
        onPick={color => void change({ action: "tint", color })} onClose={close} />}
      {popup?.type === "delete" && <ConfirmDialog title={copy("deleteIconQuestion")} description={targetName(groups, node)} confirmLabel={copy("confirmDelete")}
        onCancel={close} onConfirm={() => void change({ action: "delete" })} />}
    </>
  );
}
