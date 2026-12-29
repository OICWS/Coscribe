// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, onTestFinished, vi } from "vitest";
import { setLocale } from "../../../lib/i18n";
import { getConnectorToolDetail } from "../../../lib/rest";
import { ToolPolicies } from "./ToolPolicies";

vi.mock("../../../lib/rest", () => ({ getConnectorToolDetail: vi.fn() }));

function render() {
  setLocale("en");
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  const original = Element.prototype.scrollIntoView;
  Element.prototype.scrollIntoView = () => {};
  const save = vi.fn().mockResolvedValue(undefined);
  const tool = { name: "a_create", title: "Create", description: "New issue", read_only: false, policy: "ask" } as const;
  const tools = [tool, { ...tool, name: "a_delete", title: "Delete", description: "", policy: "allow" as const }, { ...tool, name: "a_read", title: "Read", read_only: true }];
  act(() => root.render(<ToolPolicies server="a" tools={tools} onChange={save} />));
  onTestFinished(() => {
    act(() => root.unmount());
    host.remove();
    Element.prototype.scrollIntoView = original;
    vi.unstubAllGlobals();
    vi.resetAllMocks();
  });
  const button = (name: string) => host.querySelector<HTMLButtonElement>(`button[aria-label="${name}"]`)!;
  const pick = async (name: string, index: number) => {
    act(() => button(name).click());
    await act(async () => document.querySelectorAll<HTMLButtonElement>("[role=menuitemradio]")[index].click());
  };
  return { host, button, pick, save };
}

it("scopes group edits to the matching tools in that group, without fetching any schemas", async () => {
  const { host, pick, save, button } = render();
  expect(button("Write/delete tools permission").textContent).toBe("Mixed");
  const search = host.querySelector("input")!;
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(search, "ISSUE");
    search.dispatchEvent(new Event("input", { bubbles: true }));
  });
  expect(host.textContent).not.toContain("Delete");
  await pick("Write/delete tools · Applies to 1 matching tool permission", 2);
  expect(save).toHaveBeenCalledWith({ a_create: "block" });
  await pick("Read permission", 0);
  expect(save).toHaveBeenLastCalledWith({ a_read: "allow" });
  expect(getConnectorToolDetail).not.toHaveBeenCalled();
});

it("keeps the saved policy on failure and permits retry", async () => {
  const { host, save, pick, button } = render();
  save.mockRejectedValueOnce(new Error());
  await pick("Create permission", 2);
  expect(host.querySelector("[role=alert]")).toBeTruthy();
  expect(button("Create permission").textContent).toBe("Needs approval");
  await pick("Create permission", 2);
  expect(host.querySelector("[role=alert]")).toBeNull();
});

it("loads one tool on expansion, renders provider data as text and handles absent schemas", async () => {
  const { host, button } = render();
  const description = "<img>\n\nSecond paragraph.";
  const detail = { name: "create", description, input_schema: {
    properties: { draft: { type: "boolean", description: "Draft flag", default: false }, head: { type: "string" } },
    required: ["head"], additionalProperties: false, description: "x".repeat(10000),
  } };
  vi.mocked(getConnectorToolDetail).mockResolvedValueOnce(detail).mockResolvedValueOnce({ ...detail, input_schema: null });
  expect(getConnectorToolDetail).not.toHaveBeenCalled();
  await act(async () => button("Create").click());
  expect(getConnectorToolDetail).toHaveBeenCalledWith("a", "a_create");
  expect(host.querySelector("img")).toBeNull();
  for (const part of [description, "Draft flag", "Default false", "required", "optional", "boolean"]) expect(host.textContent).toContain(part);
  expect(host.querySelector("details")?.open).toBe(false);
  expect(JSON.parse(host.querySelector("pre")!.textContent!)).toEqual(detail.input_schema);
  act(() => button("a_create").click());
  expect(host.querySelector("pre")).toBeNull();
  await act(async () => button("Delete").click());
  expect(host.textContent).toContain("No schema provided");
  expect(button("Delete permission").disabled).toBe(false);
});
