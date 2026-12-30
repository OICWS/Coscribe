// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
const { ThreadList } = await import("./ThreadList");

// The report's kind of name: what tells it from the next one is past what the sidebar shows.
const LONG = "Equipment handover for the north warehouse packing line, second shift, device number T-732";

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
let saved: string[];

const box = () => host.querySelector<HTMLInputElement>('input[aria-label="Session name"]');
const press = (key: string) => act(async () => void box()!.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true })));

async function rename(preview: string) {
  const threads = [{ thread_id: "t1", preview, status: "idle", archived: false, group: null }] as never;
  await act(async () => root.render(<ThreadList threads={threads} currentId="" onChanged={() => {}} onRenamed={() => {}} onDeleteRequest={() => {}} onEditEnvironment={() => {}} />));
  await act(async () => void host.querySelector("[data-testid=thread-row]")!.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })));
  await act(async () => [...document.querySelectorAll<HTMLElement>("[role=menuitem]")].find((item) => item.textContent?.trim() === "Rename")!.click());
}

beforeEach(() => {
  saved = [];
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", async (_url: string, init?: RequestInit) => {
    if (init?.method !== "POST") return Response.json({ groups: [], statuses: {} });
    saved.push((JSON.parse(String(init.body)) as { title: string }).title);
    return Response.json({ thread_id: "t1", title: saved.at(-1) });
  });
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

it("starts a rename from the whole name, not the one cut for the sidebar", async () => {
  await rename(LONG);
  expect(box()!.value).toBe(LONG);
});

it.each([
  ["Enter", () => press("Enter")],
  ["a click elsewhere", () => act(async () => void box()!.dispatchEvent(new FocusEvent("focusout", { bubbles: true })))],
])("saves nothing when the name was left as it was (%s)", async (_how, leave) => {
  for (const name of [LONG, "First line\nof a message that has no title", ""]) {
    await rename(name);
    await leave();
    expect(box()).toBeNull();
  }
  expect(saved).toEqual([]);
});

it("saves exactly the name that was typed", async () => {
  await rename(LONG);
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(box(), `${LONG}, checked`);
    box()!.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await press("Enter");
  expect(saved).toEqual([`${LONG}, checked`]);
});
