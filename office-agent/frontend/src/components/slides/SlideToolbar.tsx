import type { useSlideHistory } from "./useSlideHistory";
import { zoomLabel } from "../../lib/slides";
import { ChevronDownIcon, DownloadIcon, PlayIcon, RedoIcon, UndoIcon } from "../icons";
import { PropertiesBelowIcon, PropertiesBesideIcon } from "./slideIcons";

const toolButton = "flex h-8 w-8 items-center justify-center rounded-lg text-[var(--fg)] hover:bg-[var(--card-bg)]";
const toolButtonOn = "flex h-8 w-8 items-center justify-center rounded-lg bg-[var(--accent-soft)] text-[var(--accent-ink)]";

/** Always reachable, including when the thumbnail strip is hidden. */
export function SlideHistoryButtons({ history, step }: ReturnType<typeof useSlideHistory>) {
  return (
    <div role="group" aria-label="Slide history" className="flex shrink-0 items-center gap-1" onPointerDown={(e) => e.stopPropagation()}>
      {(["undo", "redo"] as const).map((action) => {
        const Icon = action === "undo" ? UndoIcon : RedoIcon;
        const verb = action === "undo" ? "Undo" : "Redo";
        const label = history[action] === "coscribe" ? `${verb} Coscribe's change` : verb;
        return (
          <button
            key={action}
            type="button"
            aria-label={label}
            title={`${label} (${action === "undo" ? "Ctrl+Z" : "Ctrl+Shift+Z"})`}
            disabled={!history[action]}
            className={`${toolButton} disabled:opacity-40 disabled:hover:bg-transparent`}
            onClick={() => step(action)}
          >
            <Icon className="h-4 w-4" />
          </button>
        );
      })}
    </div>
  );
}

/** The card at the stage's top right: Download, Present, the properties panel and the zoom menu. */
export function SlideToolbar({
  zoom,
  secondRow,
  propertiesShown,
  beside,
  onToggleProperties,
  onZoomMenu,
  onPresentMenu,
  onDownloadMenu,
  busy,
}: {
  zoom: number;
  secondRow: boolean;
  propertiesShown: boolean;
  beside: boolean;
  /** An imported deck reserves the same slot (null). A plain viewer omits it. */
  onToggleProperties?: (() => void) | null;
  onZoomMenu: (anchor: DOMRect) => void;
  onPresentMenu: (anchor: DOMRect) => void;
  onDownloadMenu: (anchor: DOMRect) => void;
  /** A download being made: the button shows it is working. */
  busy: boolean;
}) {
  return (
    <div className={`absolute right-4 ${secondRow ? "top-[68px]" : "top-4"} z-10 flex h-11 items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--bg)] px-1.5 shadow-[var(--panel-shadow)]`}>
      <button
        type="button"
        title={busy ? "Preparing the download" : "Download"}
        aria-label="Download"
        aria-haspopup="menu"
        aria-busy={busy}
        disabled={busy}
        className={`${toolButton} disabled:animate-pulse`}
        onClick={(e) => onDownloadMenu(e.currentTarget.getBoundingClientRect())}
      >
        <DownloadIcon className="h-[17px] w-[17px]" />
      </button>
      <button
        type="button"
        title="Present"
        aria-label="Present"
        aria-haspopup="menu"
        className={toolButton}
        onClick={(e) => onPresentMenu(e.currentTarget.getBoundingClientRect())}
      >
        <PlayIcon className="h-[16px] w-[16px]" />
      </button>
      {onToggleProperties !== undefined && (
        <>
          <span className="mx-1 h-5 border-l border-[var(--border)]" />
          <button
            type="button"
            title={!onToggleProperties ? "Properties unavailable for imported slides" :
              propertiesShown ? "Hide the properties panel" : "Show the properties panel"}
            aria-label="Properties panel"
            aria-pressed={!!onToggleProperties && propertiesShown}
            disabled={!onToggleProperties}
            className={propertiesShown && onToggleProperties ? toolButtonOn : `${toolButton} disabled:opacity-40 disabled:hover:bg-transparent`}
            onClick={onToggleProperties ?? undefined}
          >
            {beside ? <PropertiesBesideIcon className="h-[18px] w-[18px]" /> : <PropertiesBelowIcon className="h-[18px] w-[18px]" />}
          </button>
        </>
      )}
      <span className="mx-1 h-5 border-l border-[var(--border)]" />
      <button
        type="button"
        aria-haspopup="menu"
        aria-label={`Zoom ${zoomLabel(zoom)}`}
        className="flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[15px] tabular-nums text-[var(--fg)] hover:bg-[var(--card-bg)]"
        onClick={(e) => onZoomMenu(e.currentTarget.getBoundingClientRect())}
      >
        {zoomLabel(zoom)}
        <ChevronDownIcon className="h-3.5 w-3.5 text-[var(--muted)]" />
      </button>
    </div>
  );
}
