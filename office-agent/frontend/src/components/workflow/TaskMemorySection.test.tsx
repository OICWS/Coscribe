// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { getTaskMemory, setTaskMemory } from "../../lib/rest";
import type { ScheduledTask } from "../../types/settings";
import { TaskMemorySection } from "./TaskMemorySection";

vi.mock("../../lib/rest", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../lib/rest")>()),
  getTaskMemory: vi.fn(),
  setTaskMemory: vi.fn(),
}));

const task = {
  trigger_id: "t1",
  workflow: { memory: [{ name: "seen", label: "Seen", type: "list", initial: ["Initial invoice"] }] },
} as unknown as ScheduledTask;

afterEach(() => vi.unstubAllGlobals());

async function opened(value: unknown) {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const kept = { memory: { seen: { value, by: "you", at: "2026-12-22T00:00:00" } } } as unknown as Awaited<
    ReturnType<typeof getTaskMemory>
  >;
  vi.mocked(getTaskMemory).mockResolvedValue(kept);
  const save = vi.mocked(setTaskMemory).mockReset().mockResolvedValue(kept);
  const node = document.createElement("div");
  await act(async () => createRoot(node).render(<TaskMemorySection task={task} refresh="" />));
  const click = (name: string) =>
    act(async () => [...node.querySelectorAll("button")].find((b) => b.textContent === name)!.click());
  await click("Edit");
  return { node, save, click };
}

it.each([[[]], [[127, "127", true, "memo\ncontinued", { id: 2 }]]])("saving %j unchanged sends nothing", async (value) => {
  const { node, save, click } = await opened(value);
  await click("Save");
  expect(save).not.toHaveBeenCalled();
  expect(node.querySelector("textarea")).toBeNull();
});

it("an emptied list is kept empty, and only Clear forgets it", async () => {
  const { node, save, click } = await opened(["a"]);
  const box = node.querySelector("textarea")!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(box, "");
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await click("Save");
  expect(save).toHaveBeenLastCalledWith("t1", "seen", []);
  await click("Clear");
  expect(save).toHaveBeenLastCalledWith("t1", "seen", null);
});
