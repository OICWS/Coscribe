// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ComposerSendPayload } from "./Composer";

window.matchMedia ??= (query) => ({
  matches: false,
  media: query,
  onchange: null,
  addListener() {},
  removeListener() {},
  addEventListener() {},
  removeEventListener() {},
  dispatchEvent: () => true,
});

const { Composer } = await import("./Composer");
const draft = "Summarize this spreadsheet.";
const onSend = vi.fn<(payload: ComposerSendPayload) => void | false>();
const noop = () => {};
let container: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
let textarea: HTMLTextAreaElement;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  onSend.mockReset();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  act(() => root.render(
    <Composer
      turnInFlight={false} compaction={null} turnStartedAt={null} totalTokens={0} commands={[]}
      modePill={null} environmentPicker={null} modelPicker={null} effortPicker={null} usageRing={null}
      onSend={onSend} onSteer={noop} onStop={noop} onLocalError={noop}
      externalImage={null} onExternalImageConsumed={noop}
      externalPptxCapture={null} onExternalPptxCaptureConsumed={noop}
      externalDraft={null} onExternalTextConsumed={noop}
      suggestion={null} onSuggestionDismiss={noop} artifact={null} onArtifactRemoved={noop}
      designSystem={null} onDesignSystem={noop} onManageDesignSystems={noop}
    />,
  ));
  textarea = container.querySelector("textarea")!;
  const setValue = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!;
  act(() => {
    setValue.call(textarea, draft);
    textarea.dispatchEvent(new Event("input", { bubbles: true }));
  });
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

it("keeps the draft and shows an inline error when the connection is not ready", () => {
  onSend.mockReturnValueOnce(false);
  const send = container.querySelector<HTMLButtonElement>('button[title="Send"]')!;
  act(() => send.click());

  expect(onSend).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ outgoingText: draft }));
  expect(textarea.value).toBe(draft);
  expect(container.querySelector('[role="alert"]')?.textContent).toBe("Your message wasn't sent. Try again.");

  act(() => send.click());
  expect(onSend).toHaveBeenCalledTimes(2);
  expect(textarea.value).toBe("");
  expect(container.querySelector('[role="alert"]')).toBeNull();
});

it("clears the draft when Enter sends it successfully", () => {
  act(() => textarea.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })));

  expect(onSend).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ outgoingText: draft }));
  expect(textarea.value).toBe("");
  expect(container.querySelector('[role="alert"]')).toBeNull();
});
