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

it("warns about a failed current draft without surfacing obsolete failures after retry", async () => {
  const calls: ((response: Response) => void)[] = [];
  vi.stubGlobal("fetch", () => new Promise<Response>(resolve => calls.push(resolve)));
  const report = vi.fn();
  const writer = slideWriter("thread", "retry.pptx", report);
  const edit = { index: 1, text: "first" };
  writer("v1", edit);
  writer("v1", { ...edit, text: "newer" });
  calls[1](new Response(null, { status: 500 }));
  await vi.waitFor(() => expect(report).toHaveBeenCalledWith(
    "Could not keep a private slide draft. Keep this panel open.",
  ));
  const saved = writer("v1", { ...edit, text: "retry" });
  saved();
  calls[3](Response.json({ accepted: true }));
  calls[0](new Response(null, { status: 500 }));
  calls[2](new Response(null, { status: 500 }));
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(report).toHaveBeenCalledTimes(1);
});
