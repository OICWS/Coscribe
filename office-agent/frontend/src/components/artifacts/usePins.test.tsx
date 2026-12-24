// @vitest-environment jsdom
import { act, type ReactElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { usePins } from "./usePins";

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const show = (element: ReactElement) => act(async () => root.render(element));

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

it("a pin made in another window stays when this one pins too", async () => {
  localStorage.clear();
  let here!: ReturnType<typeof usePins>;
  let there!: ReturnType<typeof usePins>;
  function Pages() {
    here = usePins();
    there = usePins();
    return null;
  }
  await show(<Pages />);
  await act(async () => here.toggle("budget"));
  await act(async () => there.toggle("orders"));
  await show(<p />);
  await show(<Pages />);
  expect([...here.pins].sort()).toEqual(["budget", "orders"]);
});
