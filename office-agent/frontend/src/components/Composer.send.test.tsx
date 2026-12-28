// @vitest-environment jsdom
import { act, type ComponentProps } from "react";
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

const renderComposer = (extras: Partial<ComponentProps<typeof Composer>> = {}) => act(() => root.render(
    <Composer
      turnInFlight={false} compaction={null} turnStartedAt={null} totalTokens={0} commands={[]}
      modePill={null} environmentPicker={null} modelPicker={null} effortPicker={null} usageRing={null}
      onSend={onSend} onSteer={noop} onStop={noop} onLocalError={noop}
      externalImage={null} onExternalImageConsumed={noop}
      externalPptxCapture={null} onExternalPptxCaptureConsumed={noop}
      externalDraft={null} onExternalTextConsumed={noop}
      suggestion={null} onSuggestionDismiss={noop} artifact={null} onArtifactRemoved={noop}
      designSystem={null} onDesignSystem={noop} onManageDesignSystems={noop}
      {...extras}
    />,
  ));

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  onSend.mockReset();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  renderComposer();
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

it.each(["browser", "pptx"] as const)("preserves a %s selection in the returned draft and resends it only once", source => {
  const text = source === "pptx" ? "Report.pptx slide 2 shape_index=3" : "Synthetic selected text";
  const image = { name: "Selection", dataUrl: "data:image/png;base64,AA==", text, tag: "button" };
  const note = source === "pptx" ? `(Selected from the pptx preview: ${text})` : `(Selected <button> from the browser panel -- text: "${text}")`;
  renderComposer(source === "pptx" ? { externalPptxCapture: { ...image, source: "pptx" } } : { externalImage: image });
  const send = container.querySelector<HTMLButtonElement>('button[title="Send"]')!;
  act(() => send.click());
  expect(onSend).toHaveBeenCalledTimes(1);
  const sent = onSend.mock.calls[0][0];
  expect(sent).toEqual(expect.objectContaining({
    displayText: draft, outgoingText: `${draft}\n\n${note}`, images: [image.dataUrl],
    recoveryText: `${draft}\n\n${note}`,
  }));
  renderComposer({ externalDraft: { text: sent.recoveryText!, images: sent.images, files: sent.files } });
  expect(textarea.value).toContain(note);
  expect(onSend).toHaveBeenCalledTimes(1);
  act(() => send.click());
  expect(onSend.mock.calls[1][0].outgoingText).toBe(`${draft}\n\n${note}`);
  expect(onSend.mock.calls[1][0].images).toEqual([image.dataUrl]);
});

it("restores a selected preview with a file without copying the generated file note into the draft", () => {
  const image = { name: "Selection", dataUrl: "data:image/png;base64,AA==", text: "Report.pptx slide 2 shape 3", tag: "shape", source: "pptx" as const };
  const path = "synthetic-notes.txt";
  renderComposer({ externalDraft: { text: "Additional instructions", files: [path] }, externalPptxCapture: image });
  const send = container.querySelector<HTMLButtonElement>('button[title="Send"]')!;
  act(() => send.click());
  const first = onSend.mock.calls[0][0];
  expect(first.recoveryText).toContain("(Selected from the pptx preview:");
  expect(first.recoveryText).not.toContain("(Attached files, now in the workspace:");
  expect(first.outgoingText).toContain(path);
  renderComposer({ externalDraft: { text: first.recoveryText!, images: first.images, files: first.files } });
  expect(onSend).toHaveBeenCalledTimes(1);
  act(() => send.click());
  const second = onSend.mock.calls[1][0];
  expect(second.outgoingText.match(/Attached files, now in the workspace:/g)).toHaveLength(1);
  expect(second.outgoingText.match(/Selected from the pptx preview:/g)).toHaveLength(1);
  expect(second.files).toEqual([path]);
  expect(second.images).toEqual([image.dataUrl]);
});
