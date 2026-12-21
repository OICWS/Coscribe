// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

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

HTMLElement.prototype.scrollIntoView ??= () => {};

const { Composer } = await import("./Composer");

const commands = [
  { name: "clear", description: "Clear the conversation" },
  { name: "compact", description: "Compact the conversation" },
];

const draft = "A draft message";
const onSend = vi.fn();
const noop = () => {};
let container: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
let textarea: HTMLTextAreaElement;

function typeDraft(value: string) {
  const setValue = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!;
  act(() => {
    setValue.call(textarea, value);
    textarea.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

function pressKey(key: string, isComposing = false) {
  const event = new KeyboardEvent("keydown", { key, isComposing, bubbles: true, cancelable: true });
  act(() => textarea.dispatchEvent(event));
  return event;
}

function highlightedCommand() {
  return container.querySelector('[role="option"][aria-selected="true"]')?.textContent;
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  onSend.mockClear();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  act(() => root.render(
    <Composer
      turnInFlight={false} compaction={null} turnStartedAt={null} totalTokens={0} commands={commands}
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
  typeDraft(draft);
  textarea.setSelectionRange(0, 0);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

it("focuses the textarea at the end of the draft when the bordered box is pressed", () => {
  const box = container.querySelector('[data-tour="composer"]')!;
  act(() => box.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true })));

  expect(document.activeElement).toBe(textarea);
  expect(textarea.selectionStart).toBe(draft.length);
  expect(textarea.selectionEnd).toBe(draft.length);
});

it("keeps the Send button's focus and sends the draft once", () => {
  const send = container.querySelector<HTMLButtonElement>('button[title="Send"]')!;
  expect(send.disabled).toBe(false);
  send.focus();
  act(() => {
    send.querySelector("svg")!.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
    send.click();
  });

  expect(document.activeElement).toBe(send);
  expect(onSend).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ outgoingText: draft }));
});

it.each(["Enter", "Tab", "ArrowDown", "ArrowUp", "Escape"])(
  "leaves composing %s to the IME instead of handling it in the slash menu",
  (key) => {
    typeDraft("/c");
    expect(highlightedCommand()).toBe("clear");

    expect(pressKey(key, true).defaultPrevented).toBe(false);
    expect(textarea.value).toBe("/c");
    expect(highlightedCommand()).toBe("clear");
    expect(onSend).not.toHaveBeenCalled();
  },
);

it("uses the keyboard to select and then send a slash command outside composition", () => {
  typeDraft("/c");
  expect(pressKey("ArrowDown").defaultPrevented).toBe(true);
  expect(highlightedCommand()).toBe("compact");

  expect(pressKey("Enter").defaultPrevented).toBe(true);
  expect(textarea.value).toBe("/compact ");
  expect(highlightedCommand()).toBeUndefined();
  expect(onSend).not.toHaveBeenCalled();

  expect(pressKey("Enter").defaultPrevented).toBe(true);
  expect(onSend).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ outgoingText: "/compact " }));
});

it("does not send an ordinary draft while the IME is composing", () => {
  typeDraft("笔记");
  expect(pressKey("Enter", true).defaultPrevented).toBe(false);
  expect(textarea.value).toBe("笔记");
  expect(onSend).not.toHaveBeenCalled();

  expect(pressKey("Enter").defaultPrevented).toBe(true);
  expect(onSend).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ outgoingText: "笔记" }));
});
