// @vitest-environment jsdom
import { act, useState } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { getSlideParts } from "../../lib/slideEditing";
import { SlideGroupTarget } from "./SlideGroupTarget";

const row = {
  key: "svg:row", parent: null, kind: "group", members: [0], actions: [], refusal: "read_only",
  world_box: [20, 30, 500, 300], transform: [1, 0, 0, 1, 0, 0],
};
const icon = {
  ...row, kind: "icon", parent: row.key, actions: ["move", "delete", "tint"], refusal: null,
  world_box: [164, 120, 40, 40], local_box: [164, 120, 40, 40],
};
const tree = [row, { ...icon, key: "svg:left" }, { ...icon, key: "svg:right" }];
const selection = { tree, width: 1280, height: 720, revision: "c".repeat(64) };
const key = (key: string) => act(() => {
  document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
});
const click = (label: string) => act(async () => {
  const button = [...document.querySelectorAll("button")].find(
    b => b.getAttribute("aria-label") === label || b.textContent?.trim() === label,
  );
  expect(button).toBeDefined();
  button!.click();
});

let unmount: () => void;
afterEach(() => {
  unmount?.();
  vi.unstubAllGlobals();
});

async function renderTarget() {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const request = vi.fn().mockResolvedValueOnce(Response.json({ kind: "page", version: "v", selection }))
    .mockResolvedValueOnce(Response.json({ version: "saved", problems: [] }));
  vi.stubGlobal("fetch", request);
  const page = await getSlideParts("thread", "file", 0, "v", { width: 1920, height: 1080 });
  const groups = page.groups!;
  const saved = vi.fn();
  function View() {
    const [node, select] = useState<ReturnType<typeof groups.hit>>(groups.hit(0, 260, 210));
    return node && <SlideGroupTarget groups={groups} node={node} zoom={0.5} width={960} colours={["#124578"]}
      select={select} saved={saved} failed={e => { throw e; }} />;
  }
  const container = document.body.appendChild(document.createElement("div"));
  const root = createRoot(container);
  unmount = () => { act(() => root.unmount()); container.remove(); };
  await act(async () => root.render(<View />));
  return { request, saved };
}

it("highlights the exact child and keeps parent and cancellation out of the write path", async () => {
  const { request } = await renderTarget();
  key("Delete");
  expect(document.querySelector('[role="dialog"]')).toBeNull();
  key("Enter");
  expect(document.activeElement?.getAttribute("aria-label")).toBe("Icon · right");
  expect((document.activeElement as HTMLElement).style.width).toBe("30px");
  key("ArrowDown");
  expect(document.activeElement?.getAttribute("aria-label")).toBe("Icon · left");
  key("Delete");
  await click("Cancel");
  key("Escape");
  expect(document.activeElement?.getAttribute("aria-label")).toBe("Group · row");
  expect(request).toHaveBeenCalledTimes(1);
});

it.each(["tint", "delete"])("targets the covered sibling for %s", async action => {
  const { request, saved } = await renderTarget();
  await click("Layers");
  await click("Icon · left");
  if (action === "delete") {
    await click("Delete icon");
    await click("Confirm delete");
  } else {
    await click("Icon colour");
    await click("#124578");
  }
  expect(JSON.parse(request.mock.calls[1][1].body)).toMatchObject({
    key: "svg:left", revision: selection.revision, action, ...(action === "tint" ? { color: "#124578" } : {}),
  });
  expect(saved).toHaveBeenCalledOnce();
});

it("leaves history and zoom shortcuts to the panel while handling child navigation", async () => {
  await renderTarget();
  const panel = vi.fn();
  document.addEventListener("keydown", panel);
  try {
    key("Enter");
    expect(panel).not.toHaveBeenCalled();
    for (const shortcut of [
      { key: "z", ctrlKey: true }, { key: "y", ctrlKey: true },
      { key: "z", metaKey: true, shiftKey: true }, { key: "+", ctrlKey: true },
    ]) {
      document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { ...shortcut, bubbles: true }));
    }
    expect(panel).toHaveBeenCalledTimes(4);
  } finally {
    document.removeEventListener("keydown", panel);
  }
});
