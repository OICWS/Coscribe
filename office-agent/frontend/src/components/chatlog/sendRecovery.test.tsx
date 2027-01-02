// @vitest-environment jsdom
import { act, useReducer, type SetStateAction } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useSteerNotes, type ComposerDraft } from "../../lib/steerNotes";
import { chatReducer, initialChatState, type ChatAction } from "../../state/reducer";
import type { HistoryEvent } from "../../types/wire";
import { useSendRecovery } from "./sendRecovery";

const history: HistoryEvent = {
  type: "history", view_id: "view", entries: [], has_older: false,
  saved_requests: [], pending_requests: [], handled_requests: [],
};
const image = "data:image/png;base64,AA==";
const selection = {
  displayText: "Keep the selection", outgoingText: "Keep the selection (file note) (selection)",
  recoveryText: "Keep the selection (selection)", images: [image], files: ["synthetic.pptx"],
};
let root: ReturnType<typeof createRoot>;
let recovery: ReturnType<typeof useSendRecovery>;
let draft: ComposerDraft | null;
const restore = vi.fn((update: SetStateAction<ComposerDraft | null>) => {
  draft = typeof update === "function" ? update(draft) : update;
});
const dispatch = vi.fn();
function Probe() {
  recovery = useSendRecovery(restore, dispatch);
  return null;
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  root = createRoot(document.createElement("div"));
  draft = null;
  restore.mockClear();
  dispatch.mockClear();
  act(() => root.render(<Probe />));
});
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});

it("recognizes a handled request on reconnect without clearing a different lost send", () => {
  recovery.remember("thread", "handled", { displayText: "yes", outgoingText: "yes" });
  recovery.remember("thread", "lost", selection);
  recovery.disconnected("thread");
  recovery.receive("thread", { ...history, handled_requests: ["handled"] }, true);
  expect(draft).toEqual({ text: selection.recoveryText, files: selection.files, images: selection.images });
  recovery.receive("thread", history, true);
  expect(restore).toHaveBeenCalledTimes(1);
});

it("acknowledges a connected dialogue input only by its request id", () => {
  recovery.remember("thread", "handled", { displayText: "yes", outgoingText: "yes" });
  recovery.remember("thread", "lost", selection);
  recovery.receive("thread", { type: "tasks_changed", handled_request_id: "handled" }, true);
  recovery.disconnected("thread");
  recovery.receive("thread", history, true);
  expect(draft?.text).toBe(selection.recoveryText);
});

it("does not resurrect a selection from withheld history or any unverified snapshot", () => {
  recovery.remember("thread", "lost", selection);
  recovery.disconnected("thread");
  recovery.receive("thread", { type: "history", view_id: "view", entries: [], has_older: false }, true);
  recovery.receive("thread", history, false);
  expect(restore).not.toHaveBeenCalled();
  expect(dispatch).not.toHaveBeenCalled();
  expect(draft).toBeNull();
});

it("retains selected context when queued notes become a new explicit Send now message", () => {
  const sendWire = vi.fn();
  const sendMessage = vi.fn();
  let steering: ReturnType<typeof useSteerNotes>;
  let update: (action: ChatAction) => void;
  function SteeringProbe() {
    const [state, dispatch] = useReducer(chatReducer, { ...initialChatState, turnInFlight: true });
    update = dispatch;
    steering = useSteerNotes(state, dispatch, sendWire, vi.fn(), sendMessage);
    return null;
  }
  act(() => root.render(<SteeringProbe />));
  act(() => steering.steer(selection));
  act(() => steering.actions.sendNow());
  expect(sendMessage).not.toHaveBeenCalled();
  act(() => update({ type: "tasks_changed" }));
  expect(sendMessage).toHaveBeenCalledExactlyOnceWith({ ...selection, isInstant: false });
});

it("returns just the refused switch-window draft once, including attachments", () => {
  recovery.remember("thread", "draft", selection);
  recovery.remember("thread", "other", { displayText: "other", outgoingText: "other" });
  draft = { text: "new typing" };
  const refused = { type: "error", message: "Choose a larger window", reply_failure: "fallback_window", unsent_request_id: "draft" } as const;
  recovery.receive("thread", refused, true);
  recovery.receive("thread", refused, true);
  expect(restore).toHaveBeenCalledTimes(1);
  expect(draft).toEqual({ text: selection.recoveryText + "\n\nnew typing", images: [image], files: selection.files });
});
