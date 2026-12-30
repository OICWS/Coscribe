// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { Markdown } from "./Markdown";

vi.hoisted(() => {
  window.matchMedia = (media) => ({
    media, matches: false, onchange: null, addListener() {}, removeListener() {},
    addEventListener() {}, removeEventListener() {}, dispatchEvent: () => true,
  });
});

async function copyTable(value: string) {
  const box = document.createElement("div"), root = createRoot(box);
  const writeText = vi.fn(async (_text: string) => undefined);
  const previous = Object.getOwnPropertyDescriptor(navigator, "clipboard");
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  try {
    await act(async () => root.render(<Markdown text={`| Heading |\n| --- |\n| ${value} |`} />));
    const cell = box.querySelector("tbody td")!, before = cell.innerHTML;
    const button = box.querySelector<HTMLButtonElement>('[title="Copy table"]')!;
    await act(async () => button.click());
    expect(cell.innerHTML).toBe(before);
    expect(writeText).toHaveBeenCalledOnce();
    return writeText.mock.calls[0][0];
  } finally {
    await act(async () => root.unmount());
    if (previous) Object.defineProperty(navigator, "clipboard", previous);
    else Reflect.deleteProperty(navigator, "clipboard");
    vi.unstubAllGlobals();
  }
}

it("copies two distinct formulas and non-math neighbors in order", async () => {
  expect(await copyTable("$x^2$ and $a+b$ & units")).toBe("Heading\n$x^2$ and $a+b$ & units");
});

it("leaves a literal inline code sample and ordinary table text alone", async () => {
  expect(await copyTable("`$not_math$` and A & B")).toBe("Heading\n$not_math$ and A & B");
});
