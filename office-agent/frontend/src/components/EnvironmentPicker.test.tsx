// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, onTestFinished, vi } from "vitest";

window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
const { EnvironmentPicker } = await import("./EnvironmentPicker");

it("uses a new workspace only in the conversation that made it, however late the save is answered", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let answer!: (response: Response) => void;
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    if (init?.method === "POST") return new Promise<Response>((resolve) => { answer = resolve; });
    return Promise.resolve(Response.json(url.endsWith("/environments") ? { environments: [] } : url.endsWith("/secrets") ? { secrets: [] } : {}));
  });
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  onTestFinished(async () => {
    await act(async () => root.unmount());
    document.body.replaceChildren();
    vi.unstubAllGlobals();
  });
  const picked = vi.fn();
  // As App renders it: one picker for each conversation.
  const show = (thread: string) => act(async () => root.render(
    <EnvironmentPicker key={thread} current="default" disabled={false} onPick={(id) => picked(thread, id)} />,
  ));
  const click = (label: string) => act(async () =>
    [...document.querySelectorAll("button")].find((button) => button.textContent?.trim() === label)!.click());
  const make = async () => {
    await act(async () => host.querySelector("button")!.click());
    await click("New workspace");
    const name = document.querySelector<HTMLInputElement>('[role="dialog"] input')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(name, "Team");
      name.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await click("Create");
  };
  const save = () => act(async () => answer(Response.json({ id: "created", name: "Team" })));

  await show("a");
  await make();
  await show("b");
  expect(document.querySelector('[role="dialog"]')).toBeNull();
  await save();
  expect(picked).not.toHaveBeenCalled();

  await make();
  await save();
  expect(picked.mock.calls).toEqual([["b", "created"]]);
});
