// @vitest-environment jsdom
import { act, useState } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { CommandInfo } from "../types/session";
import { useCommandMenu } from "./useCommandMenu";

const clear = { name: "clear", description: "Clear this conversation" };
const compact = { name: "compact", description: "Compact this conversation" };
const branch = { name: "branch", description: "Branch this conversation" };

function MenuHarness({ commands }: { commands: CommandInfo[] }) {
  const [text, setText] = useState("");
  const menu = useCommandMenu(commands, text);
  return (
    <>
      <input value={text} onChange={(event) => {
        setText(event.target.value);
        menu.update(event.target.value);
      }} />
      <button onClick={menu.hide}>Dismiss</button>
      <button onClick={() => menu.move(1)}>Next</button>
      {menu.open && (
        <div role="listbox">
          {menu.matches.map((command, i) => (
            <div key={command.name} role="option" aria-selected={i === menu.index}>{command.name}</div>
          ))}
        </div>
      )}
    </>
  );
}

let container: HTMLDivElement;
let root: ReturnType<typeof createRoot>;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

function refresh(commands: CommandInfo[]) {
  act(() => root.render(<MenuHarness commands={commands} />));
}

function type(value: string) {
  const input = container.querySelector("input")!;
  const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
  act(() => {
    setValue.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

function options() {
  return Array.from(container.querySelectorAll('[role="option"]'), (option) => option.textContent);
}

it("does not reopen dismissed suggestions when a pending refresh finishes", () => {
  refresh([clear, compact]);
  type("/");
  expect(options()).toEqual(["clear", "compact"]);

  act(() => container.querySelector("button")!.click());
  expect(options()).toEqual([]);

  refresh([branch, compact, clear]);
  expect(options()).toEqual([]);
  expect(container.querySelector("input")!.value).toBe("/");

  type("");
  type("/");
  expect(options()).toEqual(["branch", "compact", "clear"]);
});

it("populates suggestions when the initial command list arrives", () => {
  refresh([]);
  type("/");
  expect(options()).toEqual([]);

  refresh([clear, compact]);
  expect(options()).toEqual(["clear", "compact"]);
});

it("keeps the highlighted command when an open menu refreshes into a new order", () => {
  refresh([clear, compact]);
  type("/");
  act(() => container.querySelectorAll("button")[1].click());
  const selected = () => container.querySelector('[role="option"][aria-selected="true"]')?.textContent;
  expect(selected()).toBe("compact");

  refresh([compact, clear, branch]);
  expect(options()).toEqual(["compact", "clear", "branch"]);
  expect(selected()).toBe("compact");
});

it("finds qualified commands by either prefix and drops disabled copies on refresh", () => {
  const one = { name: "one:onboarding", description: "Sales" };
  const two = { name: "two:onboarding", description: "Support" };
  refresh([clear, one, two]);
  type("/onb");
  expect(options()).toEqual([one.name, two.name]);
  type("/two:o");
  expect(options()).toEqual([two.name]);
  type("/ONB");
  refresh([clear, one]);
  expect(options()).toEqual([one.name]);
});
