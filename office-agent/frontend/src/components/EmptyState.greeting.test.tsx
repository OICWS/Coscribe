// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import * as rest from "../lib/rest";
import type { ConfigResponse } from "../types/settings";

it("greets a later new conversation at once instead of waiting for the name again", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let answer!: (config: ConfigResponse) => void;
  vi.spyOn(rest, "getConfig").mockImplementation(() => new Promise((resolve) => { answer = resolve; }));
  const { HomeGreeting } = await import("./EmptyState");
  const container = document.createElement("div");
  const root = createRoot(container);

  act(() => root.render(<HomeGreeting key="first" />));
  expect(container.querySelector("h1")?.textContent).toBe("");
  await act(async () => answer({ COSCRIBE_USER_NAME: "Collins" } as ConfigResponse));
  expect(container.querySelector("h1")?.textContent).not.toBe("");

  act(() => root.render(<HomeGreeting key="second" />));
  // The second heading has its line in the first render, before the config request returns.
  expect(container.querySelector("h1")?.textContent).not.toBe("");

  // A name changed in Settings reaches the first new conversation after the change.
  act(() => root.render(<HomeGreeting key="third" />));
  const greetings = await import("../lib/greetings");
  const pick = vi.spyOn(greetings, "chooseGreeting");
  await act(async () => answer({ COSCRIBE_USER_NAME: "Ada" } as ConfigResponse));
  expect(pick).toHaveBeenLastCalledWith(expect.any(Date), "Ada", expect.any(Function), expect.any(String));
  act(() => root.unmount());
});

it("fills a heading that mounted while an earlier one was still waiting for the name", async () => {
  vi.resetModules();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const answers: ((config: ConfigResponse) => void)[] = [];
  const restModule = await import("../lib/rest");
  vi.spyOn(restModule, "getConfig").mockImplementation(() => new Promise((resolve) => { answers.push(resolve); }));
  const { HomeGreeting } = await import("./EmptyState");
  const container = document.createElement("div");
  const root = createRoot(container);

  act(() => root.render(<HomeGreeting key="left" />));
  act(() => root.render(<HomeGreeting key="back" />));
  await act(async () => answers[0]({ COSCRIBE_USER_NAME: "Collins" } as ConfigResponse));
  await act(async () => answers[1]({ COSCRIBE_USER_NAME: "Collins" } as ConfigResponse));
  expect(container.querySelector("h1")?.textContent).not.toBe("");
  act(() => root.unmount());
});
