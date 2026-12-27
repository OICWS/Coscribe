// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { DraftPages } from "../../lib/draftPages";
import { Building } from "./Building";

let host: HTMLDivElement;
let root: Root;
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});

function show(version: number, name = "Harbor.pptx", thread = "a") {
  act(() => root.render(
    <DraftPages.Provider value={[{ path: "pages/02.svg", version }]}>
      <Building name={name} threadId={thread} />
    </DraftPages.Provider>,
  ));
  return [...host.querySelectorAll("img")].find((image) => image.src.endsWith(`&v=${version}`))!;
}

function visible() {
  const images = [...host.querySelectorAll<HTMLImageElement>("img:not([hidden])")];
  expect(images).toHaveLength(1);
  expect(images[0].alt).toBe("02.svg");
  return images[0];
}

async function loaded(image: HTMLImageElement, decoded = Promise.resolve()) {
  image.decode = () => decoded;
  await act(async () => { image.dispatchEvent(new Event("load")); });
}

it("retains the last complete slide through a failed rewrite and shows the next decoded revision", async () => {
  const original = show(1);
  await loaded(original);
  const url = original.src;
  const heading = host.querySelector('[role="status"]')!.textContent;
  const pending = show(2);
  act(() => { pending.dispatchEvent(new Event("error")); });
  expect(visible().src).toBe(url);
  const third = show(3);
  await loaded(third, Promise.reject(new Error("Unreadable slide")));
  expect(visible().src).toBe(url);
  const fourth = show(4);
  await loaded(fourth);
  expect(visible()).toBe(fourth);
  expect(host.querySelector('[role="status"]')!.textContent).toBe(heading);
  expect(host.querySelector("span")!.textContent).toBe("02.svg");
});

it("ignores a late decode and drops the prior frame when the deck or conversation changes", async () => {
  await loaded(show(1));
  let finish!: () => void;
  const slow = new Promise<void>((resolve) => { finish = resolve; });
  await loaded(show(2), slow);
  expect(visible().src).toMatch(/&v=1$/);
  const latest = show(3);
  await loaded(latest);
  await act(async () => { finish(); });
  expect(visible()).toBe(latest);
  const otherDeck = show(1, "Ferry.pptx");
  expect(visible()).not.toBe(latest);
  expect(visible()).toBe(otherDeck);
  await loaded(otherDeck);
  const otherThread = show(1, "Ferry.pptx", "b");
  expect(visible()).not.toBe(otherDeck);
  expect(visible()).toBe(otherThread);
  expect(visible().src).toContain("/threads/b/");
});
