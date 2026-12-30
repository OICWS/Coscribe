// @vitest-environment jsdom
import { act, type ReactElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;

import type { ComposerDraft } from "../lib/steerNotes";
const { Composer } = await import("./Composer");

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const show = (element: ReactElement) => act(async () => root.render(element));

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

const typeIn = (box: HTMLInputElement | HTMLTextAreaElement, text: string) =>
  act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(box), "value")!.set!.call(box, text);
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });

const onSend = vi.fn();
const onLocalError = vi.fn();
const noop = () => {};
let uploads: { name: string; answer: (body: object) => Promise<void> }[];

const composer = (draft: ComposerDraft | null = null) => (
  <Composer
    turnInFlight={false} compaction={null} turnStartedAt={null} totalTokens={0} commands={[]}
    modePill={null} environmentPicker={null} modelPicker={null} effortPicker={null} usageRing={null}
    onSend={onSend} onSteer={noop} onStop={noop} onLocalError={onLocalError}
    externalImage={null} onExternalImageConsumed={noop}
    externalPptxCapture={null} onExternalPptxCaptureConsumed={noop}
    externalDraft={draft} onExternalTextConsumed={noop}
    suggestion={null} onSuggestionDismiss={noop} artifact={null} onArtifactRemoved={noop}
    designSystem={null} onDesignSystem={noop} onManageDesignSystems={noop}
  />
);
const choose = (...names: string[]) =>
  act(async () => {
    const event = new Event("drop", { bubbles: true, cancelable: true });
    Object.assign(event, { dataTransfer: { files: names.map((name) => new File(["x"], name)), types: ["Files"], getData: () => "" } });
    window.dispatchEvent(event);
  });
const sendButton = () => host.querySelector<HTMLButtonElement>('button[data-send], button[title^="Send"]')!;
const enter = () => act(async () => void host.querySelector("textarea")!.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })));

beforeEach(() => {
  onSend.mockClear();
  onLocalError.mockClear();
  uploads = [];
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    if (url !== "/api/upload") return Promise.resolve(Response.json({}));
    return new Promise<Response>((resolve) =>
      uploads.push({ name: ((init!.body as FormData).get("file") as File).name, answer: (body) => act(async () => resolve(Response.json(body))) }));
  });
});

it("a message waits for the file chosen for it, and takes it along", async () => {
  await show(composer());
  await typeIn(host.querySelector("textarea")!, "Compare this");
  await choose("sales.xlsx");
  await enter();
  expect(onSend).not.toHaveBeenCalled();
  expect(host.textContent).toContain("sales.xlsx");
  await uploads[0].answer({ path: "uploads/sales.xlsx" });
  await enter();
  expect(onSend).toHaveBeenCalledOnce();
  expect(onSend.mock.calls[0][0].outgoingText).toContain("uploads/sales.xlsx");
});

it("says so when an upload fails, and the message can go", async () => {
  await show(composer());
  await typeIn(host.querySelector("textarea")!, "Compare this");
  await choose("sales.xlsx");
  await uploads[0].answer({ error: "Too large" });
  expect(onLocalError.mock.calls[0][0]).toContain("Too large");
  await enter();
  expect(onSend.mock.calls[0][0].outgoingText).toBe("Compare this");
});

it("counts the files still on their way in the limit", async () => {
  await show(composer());
  await choose("1.csv", "2.csv", "3.csv", "4.csv", "5.csv", "6.csv");
  expect(uploads.map((upload) => upload.name)).toEqual(["1.csv", "2.csv", "3.csv", "4.csv", "5.csv"]);
  expect(onLocalError).toHaveBeenCalledOnce();
});

it("text put in the box from elsewhere never replaces what is typed", async () => {
  await show(composer());
  await typeIn(host.querySelector("textarea")!, "my own words");
  await show(composer({ text: "An old question" }));
  expect(host.querySelector("textarea")!.value).toBe("An old question\n\nmy own words");
});

it("a message taken back brings its own pictures and files", async () => {
  await show(composer({ text: "Mark this", images: ["data:image/png;base64,AA=="], files: ["uploads/plan.csv"] }));
  expect(host.textContent).toContain("plan.csv");
  await act(async () => sendButton().click());
  expect(onSend.mock.calls[0][0].outgoingText).toContain("uploads/plan.csv");
  expect(JSON.stringify(onSend.mock.calls[0][0])).toContain("data:image/png;base64,AA==");
});
