// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { WorkflowInput } from "../../types/workflow";

window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
Element.prototype.scrollIntoView = () => {};
const { RunInputsDialog } = await import("./RunInputsDialog");

let root: ReturnType<typeof createRoot>;
const onRun = vi.fn();

const open = (input: Partial<WorkflowInput>) =>
  act(() => root.render(<RunInputsDialog taskName="Report" inputs={[{ name: "it", label: "It", default: null, ...input } as WorkflowInput]} onCancel={() => {}} onRun={onRun} />));
const selector = () => document.querySelector<HTMLButtonElement>('button[aria-haspopup="menu"]')!;
const run = () => document.querySelector<HTMLButtonElement>('button[type="submit"]')!;
const choices = () => [...document.querySelectorAll<HTMLButtonElement>("[role=menuitemradio]")];

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  onRun.mockClear();
  root = createRoot(document.createElement("div"));
});
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});

it.each([
  [" monthly ", ["Weekly", "Monthly"], "Monthly"],
  ["  aNnUaL ", ["Quarterly", "Annual"], "Annual"],
  ["Monthly", ["Weekly", "Monthly"], "Monthly"],
])("shows the option that the default %j runs with", (value, options, shown) => {
  open({ type: "choice", options, default: value });
  expect(selector().textContent).toBe(shown);
  act(() => selector().click());
  expect(choices().filter((item) => item.getAttribute("aria-checked") === "true").map((item) => item.textContent)).toEqual([shown]);
});

it("asks for a choice that has no default before it runs", () => {
  open({ type: "choice", options: ["Day", "Night"] });
  expect([selector().textContent, run().disabled]).toEqual(["Choose…", true]);
});

it("an optional yes or no can be set back to blank, and runs as blank", () => {
  open({ type: "yes_no", required: false, default: true });
  expect(selector().textContent).toBe("Yes");
  act(() => selector().click());
  act(() => choices().find((item) => item.textContent === "Choose…")!.click());
  expect(selector().textContent).toBe("Choose…");
  act(() => run().click());
  expect(onRun).toHaveBeenCalledWith({ it: "" });
});

it("a yes or no that a run needs offers no blank", () => {
  open({ type: "yes_no", default: false });
  act(() => selector().click());
  expect(choices().map((item) => item.textContent)).toEqual(["Yes", "No"]);
});
