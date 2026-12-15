import { afterEach, expect, it, vi } from "vitest";
import { slideWriter } from "./SlideRecovery";

afterEach(() => vi.unstubAllGlobals());

it("keeps a closed object's draft when another object on the same slide is saved", () => {
  const saved = new Map<string, string>();
  vi.stubGlobal("fetch", async (_url: string, init: RequestInit) => {
    const { id, edits } = JSON.parse(String(init.body));
    if (edits.length) saved.set(id, edits[0].text);
    else saved.delete(id);
    return Response.json({ accepted: true });
  });
  const writer = slideWriter("thread", "imported.pptx", vi.fn());
  writer("v1", { index: 0, target: 7, text: "first" });
  writer("v1", { index: 0, target: 7, text: "first revised" });
  const acknowledge = writer("v1", { index: 0, target: 8, text: "second" });
  acknowledge();
  expect([...saved.values()]).toEqual(["first revised"]);
});
