import { afterEach, expect, it, vi } from "vitest";
import { getSlideParts, SlideChangedError } from "./slideEditing";

// As in test_generated_icons.py, translate(12 8) around scale(2) puts
// the building at (76, 128) in SVG. Two symbols can share a drawing.
const identity = [1, 0, 0, 1, 0, 0];
const group = { kind: "group", members: [0], local_box: null, actions: [], refusal: "read_only" };
const icon = {
  kind: "icon", parent: "nested", members: [0], local_box: [32, 60, 40, 40], world_box: [76, 128, 80, 80],
  transform: identity, actions: ["move", "tint", "delete"], refusal: null,
};
const selection = {
  revision: "a".repeat(64), width: 1280, height: 720,
  tree: [
    { ...group, key: "row", parent: null, transform: [1, 0, 0, 1, 12, 8], world_box: [42, 38, 500, 250], members: [0, 1] },
    { ...group, key: "nested", parent: "row", transform: [2, 0, 0, 2, 0, 0], world_box: icon.world_box },
    { ...icon, key: "behind" },
    { ...icon, key: "front" },
    { ...icon, key: "locked", world_box: [160, 128, 80, 80], actions: [], refusal: "locked" },
  ],
};
const canvas = { width: 1920, height: 1080 };
const page = { kind: "page", version: "v1", selection };
const read = () => getSlideParts("chat", "my deck.pptx", 3, "v1", canvas);
afterEach(() => vi.unstubAllGlobals());

it("selects parent first, enters one level at a time and exposes covered icons in paint order", async () => {
  vi.stubGlobal("fetch", async () => Response.json(page));
  const { groups } = await read();
  const row = groups!.hit(0, 120, 200)!;
  expect(row.key).toBe("row");
  for (const zoom of [0.25, 0.5, 1]) {
    const origin = { left: 20, top: 30 };
    const event = { clientX: 20 + 120 * zoom, clientY: 30 + 200 * zoom, preventDefault: vi.fn() };
    expect(groups!.pointerDown(event, origin, zoom, 0)).toBe(row);
    expect(groups!.pointerDown(event, origin, zoom, 1)).toBeNull();
    expect(event.preventDefault).toHaveBeenCalledOnce();
  }
  expect(groups!.hit(1, 120, 200)).toBeNull(); // Separate text in the same group.
  const nested = groups!.hit(0, 120, 200, row)!;
  expect(nested.key).toBe("nested");
  expect(groups!.hit(1, 120, 200, nested)).toBeNull();
  const top = groups!.hit(0, 120, 200, nested)!;
  expect(top.key).toBe("front");
  expect(groups!.box(top)).toEqual([114, 192, 120, 120]);
  expect(groups!.children(nested).map(n => n.key)).toEqual(["behind", "front", "locked"]);
  expect(groups!.navigate(row, "Enter")).toBe(nested);
  expect(groups!.navigate(top, "ArrowDown")?.key).toBe("behind");
  expect(groups!.navigate(top, "Escape")).toBe(nested);
  expect(groups!.navigate(row, "Escape")).toBeNull();
  expect(groups!.parent(nested)).toBe(row);
  expect(groups!.parent(row)).toBeNull();
});

it("binds the selected child to the inspected revision and converts canvas motion to local SVG units", async () => {
  const request = vi.fn().mockResolvedValueOnce(Response.json(page)).mockResolvedValueOnce(Response.json({ version: "v2", key: "behind" }));
  vi.stubGlobal("fetch", request);
  const { groups } = await read();
  expect(request.mock.calls[0][0]).toBe("/api/threads/chat/slides/3/parts?path=my%20deck.pptx&include_selection=true");
  const [behind] = groups!.children(groups!.children(groups!.children(null)[0])[0]);
  await groups!.edit(behind, { action: "move", dx: 60, dy: -30 });
  const [url, init] = request.mock.calls[1];
  expect(url).toBe("/api/threads/chat/slides/3/icon");
  expect(init.method).toBe("PUT");
  expect(JSON.parse(init.body)).toEqual({
    path: "my deck.pptx", version: "v1", revision: selection.revision, key: "behind", action: "move", x: 52, y: 50,
  });
});

it("never forwards a group, locked child or stale node, and surfaces a server conflict without retry", async () => {
  const request = vi.fn().mockResolvedValueOnce(Response.json(page)).mockResolvedValueOnce(Response.json(page))
    .mockResolvedValueOnce(Response.json({ changed: "slide", error: "Slide changed" }, { status: 409 }));
  vi.stubGlobal("fetch", request);
  const { groups } = await read();
  const fresh = (await read()).groups!;
  const [row] = groups!.children(null);
  const [, front, locked] = groups!.children(groups!.children(row)[0]);
  for (const target of [row, locked]) await expect(groups!.edit(target, { action: "delete" })).rejects.toThrow();
  await expect(fresh.edit(front, { action: "delete" })).rejects.toThrow();
  expect(request).toHaveBeenCalledTimes(2);
  await expect(groups!.edit(front, { action: "tint", color: "#11AA22" })).rejects.toBeInstanceOf(SlideChangedError);
  expect(request).toHaveBeenCalledTimes(3);
});

it("keeps the existing read path for ordinary callers and no child targets for flattened sections", async () => {
  const request = vi.fn().mockResolvedValueOnce(Response.json(page)).mockResolvedValueOnce(Response.json({ ...page, kind: "section" }));
  vi.stubGlobal("fetch", request);
  expect((await getSlideParts("chat", "deck", 0)).groups).toBeNull();
  expect(request.mock.calls[0][0]).toBe("/api/threads/chat/slides/0/parts?path=deck");
  expect((await read()).groups).toBeNull();
});

it("leaves the drawing's background outside the icons available for ordinary editing", async () => {
  vi.stubGlobal("fetch", async () => Response.json(page));
  const { groups } = await read();
  expect(groups!.hit(0, 70, 80)).toBeNull();
});
