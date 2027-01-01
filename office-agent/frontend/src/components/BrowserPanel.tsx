import { useEffectEvent } from "react";
import { panelsCopy } from "../lib/panelsCopy";
import { useEffect, useRef, useState } from "react";
import { CloseIcon } from "./icons";
import { BrowserToolbar } from "./browser";
import { isElectron } from "../lib/electron";
import { socketUrl } from "../lib/launchToken";
import { DesktopBrowserPanel } from "./DesktopBrowserPanel";
import { useDockPanel } from "./dock";

import { PickedPreview, type BrowserCapture, type PickedElement } from "./browser";

export type { BrowserCapture };

interface ElementRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

interface HoveredElement {
  tag: string;
  rect: ElementRect;
}

type PanelStatus = "connecting" | "ready" | "error";

/** Flexible keeps the desktop layout. In Tabbed the page reflows to the panel
 * like the native view. One resize after a drag avoids restarting the browser
 * stream for every pixel. Map input to the last size sent during that delay. */
function useRemoteViewport(socket: React.RefObject<WebSocket | null>, status: PanelStatus, size: { width: number; height: number }) {
  const { hidden, tabbed } = useDockPanel();
  const last = useRef<{ width: number; height: number; scale: number } | null>(null);
  const target = tabbed ? size : window.screen;
  // The server clamps the emulated viewport to this range.
  const width = Math.max(200, Math.min(target.width, 6000));
  const height = Math.max(200, Math.min(target.height, 6000));
  const scale = window.devicePixelRatio || 1;
  useEffect(() => {
    if (status !== "ready" || hidden) return;
    const previous = last.current;
    if (previous?.width === width && previous.height === height && previous.scale === scale) return;
    const resize = () => {
      const ws = socket.current;
      if (ws?.readyState !== WebSocket.OPEN) return;
      last.current = { width, height, scale };
      ws.send(JSON.stringify({ type: "resize", width, height, scale }));
    };
    if (!previous) return resize();
    const timer = window.setTimeout(resize, 160);
    return () => window.clearTimeout(timer);
  }, [status, hidden, width, height, scale, socket]);
  return last;
}

/** Live embedded browser for showing-not-just-describing a real page to
 * the model -- point at something instead of writing a paragraph about
 * it. A real headless Chromium the backend drives over the Chrome
 * DevTools Protocol (web/browser_panel.py), screencasting frames to this
 * canvas and forwarding this panel's own mouse/keyboard back to it -- not
 * an iframe (most real sites this would actually matter for block
 * framing outright) and not the model's own separate playwright MCP
 * automation (that one the model drives itself, never shown live).
 *
 * Deliberately narrow for v1 -- see browser_panel.py's own docstring for
 * the full reasoning: no cookie import, no annotate/freehand-drawing
 * tool. What's here: navigate, back/forward/reload, click/type inside
 * the page, and "select an element" -- hover highlights whatever's under
 * the cursor live, with
 * a tag+size tooltip alongside it (the same preview-before-you-commit a
 * real DevTools element inspector gives you), a click commits it,
 * screenshots just that element, and hands it to onSendToChat once the
 * user confirms. */
function ScreencastBrowserPanel({
  onSendToChat,
}: {
  onSendToChat: (capture: BrowserCapture) => void;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  // A real, invisible, focusable <input> (see the block near the bottom
  // of this component) that keyboard input actually targets instead of
  // the canvas -- the whole reason typing an IME language (Chinese/
  // Japanese/Korean) didn't work at all before this. A <canvas> is never
  // an editable surface by spec, so the OS input method never attaches a
  // composition to it no matter what keydown handling is added -- there
  // is no alternative to a real text-input element behind the scenes,
  // same trick noVNC/Guacamole use for exactly this problem. Composing
  // state (mid-IME-conversion) is tracked in composingRef so the
  // existing control-key forwarding below (Backspace/Enter/arrows/...)
  // can get entirely out of the IME's way while it's active.
  const imeInputRef = useRef<HTMLInputElement>(null);
  const composingRef = useRef(false);
  // Swallows exactly one keyup right after compositionend -- e.g. the
  // Enter/Space that just confirmed an IME candidate. Its keydown was
  // already correctly skipped (composingRef was still true then), but by
  // keyup composingRef has already flipped back to false (compositionend
  // fires before that keyup), so without this the keyup half alone would
  // still forward a stray, unmatched "keyUp" for that key to the remote
  // page. Not independently verified against a real IME on real
  // hardware -- browsers are known to be inconsistent about exactly when
  // isComposing flips for this specific key, so this is the defensive,
  // best-effort side to get wrong, not the common case.
  const justEndedCompositionRef = useRef(false);
  const [imePos, setImePos] = useState({ left: 0, top: 0 });
  const wsRef = useRef<WebSocket | null>(null);
  // Mirrors canvasSize below but readable synchronously from effects/
  // handlers that shouldn't themselves be re-run on every resize (a
  // plain state read there would either be stale -- captured at mount --
  // or force those effects to re-subscribe on every resize tick).
  const canvasSizeRef = useRef({ width: 960, height: 600 });
  const lastHoverSentRef = useRef(0);
  // Mirrors `status` for the same reason canvasSizeRef mirrors
  // canvasSize -- read inside the WS "message" listener below, which is
  // registered once at mount and would otherwise only ever see status's
  // very first value ("connecting"), not its current one.
  const statusRef = useRef<PanelStatus>("connecting");
  const [status, setStatus] = useState<PanelStatus>("connecting");
  const [errorText, setErrorText] = useState<string | null>(null);
  // A BrowserPanelError arriving *after* the panel is already showing a
  // live view (pick_element finding nothing, back/forward run out of
  // history -- routine, expected outcomes, not connection failures) --
  // shown as a small dismissing banner instead of reusing errorText/
  // status="error", which replaces the whole live view with a full-panel
  // message and would otherwise hide a perfectly working browser over a
  // "you're already at the oldest page" notice.
  const [actionError, setActionError] = useState<string | null>(null);
  const [addressValue, setAddressValue] = useState("");
  const [pickMode, setPickMode] = useState(false);
  const [picked, setPicked] = useState<PickedElement | null>(null);
  const [canvasSize, setCanvasSize] = useState(canvasSizeRef.current);
  const remote = useRemoteViewport(wsRef, status, canvasSize);
  const [hoverElement, setHoverElement] = useState<HoveredElement | null>(null);
  const dock = useDockPanel();

  // A static page might not send another frame after the tab returns or the canvas resizes.
  const latestFrame = useRef<string | null>(null);
  const paint = useEffectEvent(() => {
    if (!dock.hidden && latestFrame.current) drawFrame(canvasRef.current, latestFrame.current);
  });
  useEffect(() => paint(), [dock.hidden, canvasSize]);

  useEffect(() => {
    statusRef.current = status;
  }, [status]);

  useEffect(() => {
    if (!actionError) return;
    const timer = setTimeout(() => setActionError(null), 4000);
    return () => clearTimeout(timer);
  }, [actionError]);

  const send = (message: Record<string, unknown>) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) wsRef.current.send(JSON.stringify(message));
  };

  useEffect(() => {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(socketUrl(`${protocol}//${window.location.host}/ws/browser`));
    wsRef.current = ws;

    ws.addEventListener("open", () => {
      if (ws === wsRef.current) setStatus("ready");
    });
    ws.addEventListener("close", () => {
      if (ws === wsRef.current) setStatus("error");
    });
    ws.addEventListener("message", (ev) => {
      if (ws !== wsRef.current) return;
      let msg: { type: string; [key: string]: unknown };
      try {
        msg = JSON.parse(ev.data);
      } catch {
        return;
      }
      if (msg.type === "frame") {
        latestFrame.current = msg.data as string;
        paint();
      } else if (msg.type === "picked") {
        setPicked({ screenshot: msg.screenshot as string, text: msg.text as string, tag: msg.tag as string });
        setPickMode(false);
      } else if (msg.type === "hover") {
        setHoverElement(msg.element as HoveredElement | null);
      } else if (msg.type === "error") {
        // Only a failure during the initial launch (still "connecting")
        // is fatal to the whole panel -- see actionError's own comment
        // above for why every other error stays a small banner instead.
        if (statusRef.current === "connecting") {
          setErrorText(msg.message as string);
          setStatus("error");
        } else {
          setActionError(msg.message as string);
        }
      }
    });

    return () => {
      ws.close();
      wsRef.current = null;
    };
  }, []);

  // Update the local canvas continuously, even while the remote resize is pending.
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const observer = new ResizeObserver((entries) => {
      const { width, height } = entries[0].contentRect;
      const next = { width: Math.round(width), height: Math.round(height) };
      if (next.width <= 0 || next.height <= 0) return;
      if (next.width === canvasSizeRef.current.width && next.height === canvasSizeRef.current.height) return;
      canvasSizeRef.current = next;
      setCanvasSize(next);
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // Select mode is a distinct interaction layer over the live page (see
  // onCanvasMouseMove below) -- leaving it clears whatever was still
  // highlighted rather than letting a stale box linger.
  useEffect(() => {
    if (!pickMode) setHoverElement(null);
  }, [pickMode]);

  const navigate = () => {
    if (addressValue.trim()) send({ type: "navigate", url: addressValue.trim() });
  };

  // Hit tests and the inspection overlay must use the same viewport.
  const toRemoteCoords = (e: { clientX: number; clientY: number }): [number, number] => {
    const canvas = canvasRef.current;
    if (!canvas) return [0, 0];
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return [0, 0];
    const viewport = remote.current ?? window.screen;
    return [
      ((e.clientX - rect.left) / rect.width) * viewport.width,
      ((e.clientY - rect.top) / rect.height) * viewport.height,
    ];
  };

  // A drag gesture on the remote page (a scrollbar thumb, selecting
  // text, a slider) needs a real mousedown -> however-many-mousemoves ->
  // mouseup sequence with the button genuinely held the whole time --
  // real-reported as "can't drag a scrollbar incrementally, it just
  // jumps to the end" (clicking a scrollbar *track* without a real drag
  // is exactly a jump-to-that-position scroll in every browser, the
  // correct behavior for what was actually being sent). The previous
  // onCanvasClick sent mousePressed immediately followed by
  // mouseReleased on every click -- there was no way for a drag to ever
  // exist as far as the remote page's own event handling was concerned,
  // click or not. Fixed the way any drag that may leave its element
  // works: mousedown starts it, a window-level mouseup (not just the canvas's own) ends it so a drag
  // that leaves the canvas mid-gesture still completes correctly, same
  // as a real OS would report it.
  const mouseDownRef = useRef(false);

  const onCanvasMouseDown = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (pickMode) return; // pick mode commits on click below, no drag involved
    const [x, y] = toRemoteCoords(e);
    mouseDownRef.current = true;
    send({ type: "mouse", kind: "mousePressed", x, y });
    // Moves keyboard focus onto the hidden IME-bridge input (see its own
    // comment near canvasRef above) and repositions it to roughly where
    // the press landed, so the OS's IME candidate window pops up near
    // where the user is about to type rather than in some fixed corner.
    const container = containerRef.current;
    if (container) {
      const rect = container.getBoundingClientRect();
      setImePos({ left: e.clientX - rect.left, top: e.clientY - rect.top });
    }
    imeInputRef.current?.focus();
  };

  const onCanvasClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (!pickMode) return; // an ordinary click is already handled by mousedown/mouseup above
    const [x, y] = toRemoteCoords(e);
    send({ type: "pick_element", x, y });
  };

  const onCanvasMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const [x, y] = toRemoteCoords(e);
    if (pickMode) {
      // Throttled, not one hover_element per mousemove event -- each is
      // a real CDP round trip (Runtime.evaluate) relayed through a
      // single-message-at-a-time WS loop server-side (see app.py's
      // browser_panel_ws), so firing at full mousemove rate would queue
      // up requests faster than the backend can answer them and the
      // highlight box would visibly lag behind the cursor.
      const now = performance.now();
      if (now - lastHoverSentRef.current < 60) return;
      lastHoverSentRef.current = now;
      send({ type: "hover_element", x, y });
      return;
    }
    send({ type: "mouse", kind: "mouseMoved", x, y });
  };

  const onCanvasMouseLeave = () => {
    if (pickMode) setHoverElement(null);
  };

  const onCanvasWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    const [x, y] = toRemoteCoords(e);
    send({ type: "mouse", kind: "mouseWheel", x, y, deltaX: e.deltaX, deltaY: e.deltaY });
  };

  // Ends a drag started by onCanvasMouseDown above -- listens on window,
  // not just the canvas, same reasoning as the panel's own resize-handle
  // drag: the pointer can leave the canvas mid-drag (dragging a
  // scrollbar thumb past the panel's own edge, e.g.) and the gesture
  // still needs to complete correctly rather than leaving mouseDownRef
  // stuck true forever.
  useEffect(() => {
    const onWindowMouseUp = (e: MouseEvent) => {
      if (!mouseDownRef.current) return;
      mouseDownRef.current = false;
      const [x, y] = toRemoteCoords(e);
      send({ type: "mouse", kind: "mouseReleased", x, y });
    };
    window.addEventListener("mouseup", onWindowMouseUp);
    return () => window.removeEventListener("mouseup", onWindowMouseUp);
  }, []);

  // Keyboard input all goes through the hidden IME-bridge <input> now
  // (imeInputRef, rendered near the bottom of this component), not the
  // canvas -- see imeInputRef's own comment for why a canvas can never
  // support IME composition at all, regardless of what its own keydown
  // handling does.
  //
  // Non-printable/control keys (Backspace/Enter/Tab/arrows/Escape) are
  // still forwarded here, from keydown, exactly as before -- but only
  // when not mid-composition (composingRef false), so Enter/Backspace/
  // arrows used to navigate or confirm IME candidates stay entirely
  // local to the OS input method instead of also reaching the remote
  // page. Plain printable single characters are deliberately NOT handled
  // here anymore (this used to send Input.insertText straight from
  // keydown) -- whether a given keypress turns out to be a standalone
  // character or the first letter of an IME composition can't be told
  // apart at keydown time (isComposing is still false for that very
  // first keystroke), so all printable text now flows through
  // onImeInput/onImeCompositionEnd below instead, which see the actual
  // outcome either way.
  const onImeKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (composingRef.current) return;
    if (e.key.length === 1) return;
    e.preventDefault();
    send({ type: "key", kind: "keyDown", key: e.key });
  };
  const onImeKeyUp = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (justEndedCompositionRef.current) {
      justEndedCompositionRef.current = false;
      return;
    }
    if (composingRef.current) return;
    if (e.key.length !== 1) send({ type: "key", kind: "keyUp", key: e.key });
  };
  const onImeCompositionStart = () => {
    composingRef.current = true;
  };
  const onImeCompositionEnd = (e: React.CompositionEvent<HTMLInputElement>) => {
    composingRef.current = false;
    justEndedCompositionRef.current = true;
    if (e.data) send({ type: "text", text: e.data });
    e.currentTarget.value = "";
  };
  // Fires for both a composed IME commit (ignored here -- already sent
  // by onImeCompositionEnd above, which also clears the field first) and
  // plain non-IME typing/paste, which is the actual case this handles:
  // grabs whatever just landed in the field (a single typed character in
  // the common case, a whole pasted string if the user pasted) and
  // forwards it in one Input.insertText call, then clears the field so
  // it never accumulates.
  const onImeInput = (e: React.FormEvent<HTMLInputElement>) => {
    if (composingRef.current) return;
    const value = e.currentTarget.value;
    if (value) {
      send({ type: "text", text: value });
      e.currentTarget.value = "";
    }
  };

  // Computed fresh on every render (not memoized) -- it's cheap
  // (getBoundingClientRect + arithmetic) and has to track the canvas's
  // real, current layout box, which a memo keyed on hoverElement/
  // pickMode alone could miss (e.g. a panel resize with no new hover
  // event yet).
  let highlightStyle: React.CSSProperties | null = null;
  let labelStyle: React.CSSProperties | null = null;
  let labelText = "";
  if (pickMode && hoverElement && canvasRef.current) {
    const canvas = canvasRef.current;
    const displayRect = canvas.getBoundingClientRect();
    const viewport = remote.current ?? window.screen;
    const scaleX = viewport.width > 0 ? displayRect.width / viewport.width : 1;
    const scaleY = viewport.height > 0 ? displayRect.height / viewport.height : 1;
    const { rect, tag } = hoverElement;
    const left = rect.x * scaleX;
    const top = rect.y * scaleY;
    const width = rect.width * scaleX;
    const height = rect.height * scaleY;
    highlightStyle = { left, top, width, height };
    labelText = `${tag} ${Math.round(rect.width)}×${Math.round(rect.height)}`;
    // Sits just above the box by default, like a real DevTools inspector
    // tooltip -- flips below when the element itself is too close to the
    // canvas's own top edge for that to fit. Clamped into the canvas's
    // own bounds either way, not just flipped: a full-page element (e.g.
    // hovering the page's own <body>) has no "above" *or* "below" that
    // isn't already off both edges, and the container clips anything
    // past them (overflow-hidden) -- a real, caught-in-testing case, not
    // hypothetical.
    const labelHeight = 20;
    const aboveTop = top - labelHeight;
    const belowTop = top + height;
    const preferredTop = top >= labelHeight ? aboveTop : belowTop;
    labelStyle = {
      left: Math.max(0, Math.min(left, canvasSize.width - 4)),
      top: Math.max(0, Math.min(preferredTop, canvasSize.height - labelHeight)),
    };
  }

  return (
    <div className="relative flex h-full min-h-0 flex-col">
      <div hidden={dock.tabbed} className="flex h-12 shrink-0 items-center gap-2 border-b border-[var(--border)] pl-3.5 pr-2" {...dock.headerProps}>
        <span className="text-sm font-medium">{panelsCopy("browser")}</span>
        <div className="ml-auto flex items-center gap-0.5">{dock.controls}</div>
      </div>

        <>
          <BrowserToolbar
            panelHidden={dock.hidden}
            boundsKey={dock.boundsKey}
            back={() => send({ type: "back" })}
            forward={() => send({ type: "forward" })}
            reload={() => send({ type: "reload" })}
            go={navigate}
            picking={pickMode}
            select={() => setPickMode((v) => !v)}
          >
            <input
              aria-label={panelsCopy("address")}
              className="h-full min-w-0 flex-1 bg-transparent px-2 text-[14px] outline-none placeholder:text-[var(--muted)]"
              placeholder={panelsCopy("enterUrl")}
              spellCheck={false}
              value={addressValue}
              onChange={(e) => setAddressValue(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) navigate(); }}
            />
          </BrowserToolbar>

          {actionError && (
            <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] bg-red-500/10 px-2.5 py-1.5 text-xs text-red-500">
              <span>{actionError}</span>
              <button type="button" className="shrink-0 hover:opacity-70" onClick={() => setActionError(null)}>
                <CloseIcon className="h-3 w-3" />
              </button>
            </div>
          )}

          <div ref={containerRef} className="relative min-h-0 flex-1 overflow-hidden bg-black/5">
            {status === "connecting" && (
              <div className="absolute inset-0 flex items-center justify-center text-sm text-[var(--muted)]">{panelsCopy("starting")}</div>
            )}
            {status === "error" && (
              <div className="absolute inset-0 flex items-center justify-center px-4 text-center text-sm text-red-500">
                {errorText ?? panelsCopy("lost")}
              </div>
            )}
            <canvas
              ref={canvasRef}
              // width/height (the backing pixel buffer) are scaled up by
              // devicePixelRatio for a sharp image on a high-DPI display --
              // reported live as "分辨率很低" (looks low-resolution)
              // otherwise, since the remote page was rendering at this
              // panel's CSS pixel size with no DPI awareness at all, which
              // Windows' own display scaling (125-200% is completely
              // ordinary) then stretches back up to fill the same box.
              // style.width/height (below) are left at the *unscaled*
              // canvasSize on purpose, in real CSS pixels -- explicit, not
              // the earlier w-full/h-full percentage. A canvas is a
              // "replaced element" in CSS layout terms (like <img>), and
              // its width/height *attributes* (its intrinsic content size)
              // can leak into a flex ancestor's own sizing in some engines
              // unless every explicit CSS size in the chain is unambiguous
              // -- reported live as the panel only ever showing part of the
              // page with a stray horizontal scrollbar appearing once the
              // attributes here grew large enough (this DPI change made
              // them larger still). Explicit numeric style removes the
              // ambiguity outright instead of chasing it through every flex
              // container up the tree.
              width={Math.round(canvasSize.width * (window.devicePixelRatio || 1))}
              height={Math.round(canvasSize.height * (window.devicePixelRatio || 1))}
              style={{ width: canvasSize.width, height: canvasSize.height }}
              className={`outline-none ${pickMode ? "cursor-crosshair" : ""}`}
              onClick={onCanvasClick}
              onMouseDown={onCanvasMouseDown}
              onMouseMove={onCanvasMouseMove}
              onMouseLeave={onCanvasMouseLeave}
              onWheel={onCanvasWheel}
            />
            {/* Invisible IME-bridge input -- see imeInputRef's own comment
             * above for why this exists at all. opacity: 0 (not display:none
             * or visibility:hidden, both of which would also make it
             * unfocusable and un-composable) keeps it truly present so the OS
             * input method attaches to it normally; pointerEvents: "none"
             * keeps it out of the way of clicks meant for the canvas
             * underneath. Repositioned to the last click (onCanvasClick) so
             * the IME candidate window opens near where the user is about to
             * type instead of a fixed corner. */}
            <input
              ref={imeInputRef}
              disabled={dock.hidden}
              data-testid="browser-ime-bridge"
              className="absolute h-5 w-1 border-none bg-transparent p-0 opacity-0 outline-none"
              style={{ left: imePos.left, top: imePos.top, pointerEvents: "none" }}
              autoComplete="off"
              autoCorrect="off"
              autoCapitalize="off"
              spellCheck={false}
              onKeyDown={onImeKeyDown}
              onKeyUp={onImeKeyUp}
              onCompositionStart={onImeCompositionStart}
              onCompositionEnd={onImeCompositionEnd}
              onInput={onImeInput}
            />
            {highlightStyle && (
              <div
                className="pointer-events-none absolute border-2 border-[var(--accent)] bg-[var(--accent)]/10"
                style={highlightStyle}
              />
            )}
            {labelStyle && (
              <div
                className="pointer-events-none absolute whitespace-nowrap rounded bg-[var(--accent)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--accent-fg)]"
                style={labelStyle}
              >
                {labelText}
              </div>
            )}
          </div>

          {picked && <PickedPreview picked={picked} onDiscard={() => setPicked(null)} onSendToChat={onSendToChat} />}
        </>
    </div>
  );
}

/** The desktop app's real, tabbed browser (shared with coscribe's AI);
 * in a plain browser tab, a screencast of a headless browser instead. */
export function BrowserPanel({
  threadId,
  onSendToChat,
  onStopAgent,
}: {
  threadId: string;
  onSendToChat: (capture: BrowserCapture) => void;
  onStopAgent: () => void;
}) {
  if (isElectron()) {
    return <DesktopBrowserPanel threadId={threadId} onSendToChat={onSendToChat} onStopAgent={onStopAgent} />;
  }
  // Unlike desktop groups, a screencast socket can represent only one conversation.
  return <ScreencastBrowserPanel key={threadId} onSendToChat={onSendToChat} />;
}

function drawFrame(canvas: HTMLCanvasElement | null, base64Jpeg: string): void {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const img = new Image();
  img.onload = () => ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
  img.src = `data:image/jpeg;base64,${base64Jpeg}`;
}
