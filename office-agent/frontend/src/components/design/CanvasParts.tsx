import { copy } from "./copy";
import { useRef, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { designFileUrl } from "../../lib/artifacts";
import type { CanvasBoard, CanvasNote } from "../../lib/designCanvas";
import { CursorClickIcon, DownloadIcon, ExpandIcon, HandIcon, MoonIcon, PanelRightIcon, PlayIcon, SunIcon } from "../icons";
import { BoardPlayButton } from "./BoardPlay";
import type { PlayMode } from "./useBoardPlay";
import type { Tool } from "./useCanvasEditing";
import type { Scheme } from "./useCanvasLook";

const NOTE_FILL: Record<CanvasNote["color"], string> = { yellow: "#fff3b0", pink: "#ffd6e0", blue: "#d6e8ff", green: "#d8f5d0" };
const BAR = "absolute z-10 flex items-center gap-0.5 rounded-xl border border-[var(--border)] bg-[var(--panel-bg)] p-1 shadow-[var(--shadow)]";

function NoteIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" aria-hidden>
      <path d="M5 4h14v10l-6 6H5z" />
      <path d="M13 20v-6h6" />
    </svg>
  );
}

function SlidersIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden>
      <path d="M4 7h10M18 7h2M4 17h4M12 17h8" />
      <circle cx="16" cy="7" r="2" />
      <circle cx="10" cy="17" r="2" />
    </svg>
  );
}

function ToolButton({ label, active, onClick, children }: { label: string; active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-pressed={active}
      title={label}
      onClick={onClick}
      className={`flex h-8 w-8 items-center justify-center rounded-lg ${active ? "bg-[var(--accent)] text-white" : "hover:bg-[var(--card-bg)]"}`}
    >
      {children}
    </button>
  );
}

/** The tools at the canvas's top-left: Select, Hand, Note. */
export function CanvasTools({ tool, onTool }: { tool: Tool; onTool: (tool: Tool) => void }) {
  return (
    <div className={`${BAR} left-3 top-3`} role="toolbar" aria-label={copy("canvasTools")}>
      <ToolButton label={copy("select")} active={tool === "select"} onClick={() => onTool("select")}>
        <CursorClickIcon className="h-4 w-4" />
      </ToolButton>
      <ToolButton label={copy("hand")} active={tool === "hand"} onClick={() => onTool("hand")}>
        <HandIcon className="h-4 w-4" />
      </ToolButton>
      <ToolButton label={copy("note")} active={tool === "note"} onClick={() => onTool("note")}>
        <NoteIcon className="h-4 w-4" />
      </ToolButton>
    </div>
  );
}

interface ZoomProps {
  zoom: number;
  scheme: Scheme;
  /** Absent when the canvas declares no variables. */
  variablesOpen?: boolean;
  propertiesOpen: boolean;
  onPlay: () => void;
  onZoom: (factor: number) => void;
  onFit: () => void;
  onScheme: (scheme: Scheme) => void;
  onVariables: () => void;
  onProperties: () => void;
}

/** The variables, light or dark, Play and the zoom, at the canvas's top-right; the percentage fits
 * everything. */
export function CanvasZoom({ zoom, scheme, variablesOpen, propertiesOpen, onPlay, onZoom, onFit, onScheme, onVariables, onProperties }: ZoomProps) {
  const plain = "h-8 rounded-lg px-2 hover:bg-[var(--card-bg)]";
  const dark = scheme === "dark";
  return (
    <div className={`${BAR} right-3 top-3`}>
      {variablesOpen !== undefined && (
        <ToolButton label={copy("variables")} active={variablesOpen} onClick={onVariables}>
          <SlidersIcon className="h-4 w-4" />
        </ToolButton>
      )}
      <ToolButton label={dark ? copy("showLight") : copy("showDark")} active={false} onClick={() => onScheme(dark ? "light" : "dark")}>
        {dark ? <SunIcon className="h-4 w-4" /> : <MoonIcon className="h-4 w-4" />}
      </ToolButton>
      <ToolButton label={copy("properties")} active={propertiesOpen} onClick={onProperties}>
        <PanelRightIcon className="h-4 w-4" />
      </ToolButton>
      <ToolButton label={copy("present")} active={false} onClick={onPlay}>
        <PlayIcon className="h-4 w-4" />
      </ToolButton>
      <button type="button" aria-label={copy("zoomOut")} className={plain} onClick={() => onZoom(1 / 1.25)}>
        −
      </button>
      <button type="button" title={copy("fitEverything")} className={`${plain} min-w-14 text-sm tabular-nums`} onClick={onFit}>
        {Math.round(zoom * 100)}%
      </button>
      <button type="button" aria-label={copy("zoomIn")} className={plain} onClick={() => onZoom(1.25)}>
        +
      </button>
    </div>
  );
}

// Quiet like the Play pill, and pressing one must not start dragging the board.
function BoardIconButton({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className="flex h-[18px] w-[18px] items-center justify-center rounded-full text-[var(--muted)] hover:bg-[var(--panel-bg)] hover:text-[var(--text)]"
      onPointerDown={(e) => e.stopPropagation()}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

/** One artboard: its page in a sandboxed frame at its real size and in the canvas's colour scheme, its title above it at a steady
 * size whatever the zoom with its Play, and, unless it is played, a cover that takes the pointer for the canvas. */
export function BoardFrame({
  board,
  threadId,
  version,
  zoom,
  live,
  selected,
  scheme,
  onPress,
  onPlay,
  onEdit,
  onDownload,
  onPick,
  onEditText,
  highlight,
  children,
}: {
  board: CanvasBoard;
  threadId: string;
  version: string;
  zoom: number;
  live: boolean;
  selected: boolean;
  scheme: Scheme;
  onPress: (e: ReactPointerEvent) => void;
  onPlay: (mode: PlayMode) => void;
  onEdit: () => void;
  onDownload: () => void;
  /** A click that did not drag, at a point of the board's page. */
  onPick?: (x: number, y: number) => void;
  /** A double click, at a point of the board's page. */
  onEditText?: (x: number, y: number) => void;
  /** The inspected element's box, in the page's pixels. */
  highlight?: { x: number; y: number; width: number; height: number } | null;
  /** Drawn over the board in the page's pixels, such as text being edited in place. */
  children?: ReactNode;
}) {
  const down = useRef<{ x: number; y: number } | null>(null);
  return (
    <div className="absolute" style={{ left: board.x, top: board.y, width: board.width, height: board.height }}>
      <div className="absolute bottom-full left-0 z-10 mb-2.5 flex origin-bottom-left items-center gap-2" style={{ transform: `scale(${1 / zoom})`, width: board.width * zoom }}>
        <span className={`min-w-0 flex-1 truncate text-[13px] ${selected ? "text-[var(--accent)]" : "text-[var(--muted)]"}`}>{board.title}</span>
        <BoardIconButton label={copy("presentFromHere")} onClick={() => onPlay("full")}>
          <ExpandIcon className="h-3 w-3" />
        </BoardIconButton>
        <BoardIconButton label={copy("downloadPNG")} onClick={onDownload}>
          <DownloadIcon className="h-3 w-3" />
        </BoardIconButton>
        <BoardPlayButton live={live} onPlay={onPlay} onEdit={onEdit} />
      </div>
      <iframe
        key={`${board.path}.${version}.${scheme}`}
        title={board.title}
        data-board={board.id}
        src={designFileUrl(threadId, board.path, version, scheme)}
        sandbox="allow-scripts"
        className="h-full w-full border-0 bg-white shadow-sm"
        style={{ pointerEvents: live ? "auto" : "none" }}
      />
      {!live && (
        <div
          data-testid={`board-${board.id}`}
          className={`absolute inset-0 ${selected ? "outline outline-2 outline-[var(--accent)]" : "hover:outline hover:outline-1 hover:outline-[var(--accent)]"}`}
          onPointerDown={(e) => {
            down.current = { x: e.clientX, y: e.clientY };
            onPress(e);
          }}
          onClick={(e) => {
            const from = down.current;
            if (!onPick || !from || Math.hypot(e.clientX - from.x, e.clientY - from.y) > 3) return;
            onPick(...pagePoint(e, board));
          }}
          onDoubleClick={(e) => onEditText?.(...pagePoint(e, board))}
        />
      )}
      {children}
      {highlight && (
        <div
          data-testid="inspected-element"
          className="pointer-events-none absolute outline outline-2 outline-[var(--accent)]"
          style={{ left: highlight.x, top: highlight.y, width: highlight.width, height: highlight.height }}
        />
      )}
    </div>
  );
}

// The cover is drawn scaled with the canvas; the page's own pixels are the board's.
function pagePoint(e: ReactMouseEvent<HTMLElement>, board: CanvasBoard): [number, number] {
  const box = e.currentTarget.getBoundingClientRect();
  return [((e.clientX - box.left) * board.width) / box.width, ((e.clientY - box.top) * board.height) / box.height];
}

/** A note the person left on the canvas: dragged by its body, its text edited after a double click. */
export function NoteCard({
  note,
  editing,
  onPress,
  onEdit,
  onDone,
}: {
  note: CanvasNote;
  editing: boolean;
  onPress: (e: ReactPointerEvent) => void;
  onEdit: () => void;
  onDone: (text: string) => void;
}) {
  return (
    <div
      data-testid={`note-${note.id}`}
      className="absolute rounded-md p-3 text-[14px] leading-snug text-[#3a3320] shadow-md"
      style={{ left: note.x, top: note.y, width: note.width, background: NOTE_FILL[note.color] }}
      onPointerDown={onPress}
      onDoubleClick={onEdit}
    >
      {editing ? (
        <textarea
          aria-label={copy("noteText")}
          autoFocus
          defaultValue={note.text}
          className="block min-h-16 w-full resize-none bg-transparent outline-none"
          onPointerDown={(e) => e.stopPropagation()}
          onBlur={(e) => onDone(e.target.value)}
        />
      ) : (
        <div className="whitespace-pre-wrap">{note.text}</div>
      )}
    </div>
  );
}
