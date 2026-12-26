// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "../../lib/i18n";
vi.hoisted(() => { window.matchMedia ??= (query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList; });
import "../../lib/modalDialog.test.setup";
import { previewRule, readRule, type RuleDraft, type WorkspaceRule } from "./workspaceRuleModel";
import { WorkspaceRuleScope, WorkspaceRulesEntry, WorkspaceSettingsDialog } from "./WorkspaceRules";

const path = "/api/threads/a%2Fb/rules";
const first: WorkspaceRule = { id: "1", rule: "Edit(drafts/**)", verdict: "ask", description: "Drafts", editable: true };
const initial = { workspace: "folder", revision: "r1", editable: true, windows: false, rules: [first] };
const onClose = vi.fn();
const api = vi.fn<typeof fetch>();
let root: ReturnType<typeof createRoot>;
const scroll = Object.getOwnPropertyDescriptor(Element.prototype, "scrollIntoView");

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  api.mockReset();
  vi.stubGlobal("fetch", (input: string, init?: RequestInit) => input.endsWith("/memory")
    ? Promise.resolve(Response.json({ workspace: "folder", revision: "m", writable: true, goal: "", auto: false, files: [] }))
    : api(input, init));
  onClose.mockClear();
  Element.prototype.scrollIntoView = vi.fn();
  root = createRoot(document.body.appendChild(document.createElement("div")));
});

afterEach(async () => {
  await act(async () => root.unmount());
  document.body.replaceChildren();
  if (scroll) Object.defineProperty(Element.prototype, "scrollIntoView", scroll);
  else Reflect.deleteProperty(Element.prototype, "scrollIntoView");
  vi.unstubAllGlobals();
  setLocale("en");
});

const mount = (...responses: (typeof initial | number)[]) => act(async () => {
  for (const value of responses) api.mockResolvedValueOnce(typeof value === "number"
    ? new Response(null, { status: value }) : Response.json(value));
  root.render(<WorkspaceSettingsDialog threadId="a/b" workspaceName="Team" folder="/synthetic/Team" onClose={onClose} />);
});
const getDialog = () => [...document.querySelectorAll("dialog")].at(-1)!;
const button = (name: string) => [...getDialog().querySelectorAll("button")].find(el =>
  el.getAttribute("aria-label") === name || el.textContent?.trim().startsWith(name));
const click = (name: string) => act(async () => { button(name)!.click(); });
const select = async (name: string, choice: string) => {
  await click(name);
  await act(async () => {
    const items = [...document.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"]')];
    items.find(item => item.textContent === choice)!.click();
  });
};
const fill = (value: string, selector = "input:not([type=radio])") => act(async () => {
  const input = getDialog().querySelector<HTMLInputElement>(selector)!;
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input), "value")!.set!.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
});
const escape = () => act(async () => {
  getDialog().dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, cancelable: true, key: "Escape" }));
});
const lastBody = () => JSON.parse(String(api.mock.calls.at(-1)![1]?.body));

it("keeps the WorkspaceRules import unambiguous on case-insensitive disks", () => {
  const files = Object.keys(import.meta.glob("./*.{ts,tsx}"));
  expect(files.filter(file => /^\.\/WorkspaceRules\.tsx?$/i.test(file))).toEqual(["./WorkspaceRules.tsx"]);
});

it("requires an explicit action and scope, previews a folder and updates the rule count from the response", async () => {
  await mount({ ...initial, rules: [] }, { ...initial, revision: "r2" });
  expect(api.mock.calls[0][0]).toBe(path);
  await click("Add a rule");
  expect(getDialog().querySelector<HTMLInputElement>("input:checked")?.value).toBe("ask");
  await fill("Drafts", "textarea");
  expect(button("Save")?.disabled).toBe(true);
  await select("Choose an action", "Edit or write files");
  expect(getDialog().textContent).toContain("Write and MultiEdit");
  expect(button("Save")?.disabled).toBe(true);
  await select("Choose a scope", "A folder and its subfolders");
  expect(button("Save")?.disabled).toBe(true);
  await fill("drafts");
  expect(getDialog().querySelector("code")?.textContent).toBe("Edit(drafts/**)");
  await click("Save");
  expect(lastBody()).toEqual({ workspace: "folder", expected_revision: "r1", id: null, description: "Drafts",
    rule: "Edit(drafts/**)", verdict: "ask" });
  expect(api.mock.calls.at(-1)?.[1]?.method).toBe("PUT");
  expect(getDialog().querySelector("h2")?.textContent).toBe("Rules 1");
  expect(button("Drafts")).toBeDefined();
});

it("never widens a malformed scope and blocks Windows uppercase paths, duplicates and unsupported actions", async () => {
  await mount({ ...initial, workspace: "windows", windows: true });
  await click("Add a rule");
  await select("Choose an action", "Edit or write files");
  await select("Choose a scope", "A folder and its subfolders");
  for (const value of ["Drafts", "drafts", "../drafts", "docs/**", "docs/*", ".coscribe", "a/CON.txt", "a//b"]) {
    await fill(value);
    expect(button("Save")?.disabled).toBe(true);
  }
  await fill("资料/报告");
  expect(button("Save")?.disabled).toBe(false);
  expect(getDialog().querySelector("code")?.textContent).toBe("Edit(资料/报告/**)");
  expect(api).toHaveBeenCalledOnce();
  for (const rule of ["Read", "RunPython", "Edit(docs/*)", "Write()", "Edit(**)", "*"]) {
    expect(readRule({ ...first, rule })).toBeNull();
  }
  const draft: RuleDraft = { action: "Write", path: "docs/Test.md", scope: "file", description: "", verdict: "allow" };
  expect(previewRule(draft)).toBe("Write(docs/Test.md)");
  expect(previewRule(draft, true)).toBeNull();
  const long = Array.from({ length: 5 }, () => "a".repeat(99)).join("/");
  expect(previewRule({ ...draft, scope: "folder", path: long })).toBeNull();
  expect(previewRule({ ...draft, scope: "file", path: long })).toBe(`Write(${long})`);
});

it("requires explicit all-files selection, shows external access limits and keeps the exact draft on a stale revision", async () => {
  await mount(initial, 409);
  await click("Add a rule");
  await select("Choose an action", "Write a file");
  await select("Choose a scope", "All accessible files");
  await act(async () => { getDialog().querySelector<HTMLInputElement>('input[value="allow"]')!.click(); });
  expect(getDialog().textContent).toContain("outside this workspace");
  expect(getDialog().textContent).toContain("external actions");
  await fill("Some prose about just one file", "textarea");
  expect(getDialog().querySelector("code")?.textContent).toBe("Write");
  await click("Save");
  expect(lastBody()).toMatchObject({ expected_revision: "r1", rule: "Write", verdict: "allow" });
  expect(getDialog().querySelector("textarea")?.value).toBe("Some prose about just one file");
  expect(getDialog().querySelector('[role="alert"]')?.textContent).toContain("changed elsewhere");
  await escape();
  expect(getDialog().textContent).toContain("Discard unsaved");
  await escape();
  expect(getDialog().querySelector("textarea")?.value).toBe("Some prose about just one file");
  await click("Cancel");
  await click("Discard changes");
  expect(document.querySelectorAll("dialog")).toHaveLength(1);
  expect(onClose).not.toHaveBeenCalled();
});

it("opens the editor before committing a verdict and confirms removal using the latest revision and stable ID", async () => {
  await mount(initial, { ...initial, revision: "r2", rules: [{ ...first, verdict: "deny" }] },
    { ...initial, revision: "r3", rules: [] });
  await click("Drafts");
  await select("Asks you first", "Won’t do this");
  expect(api).toHaveBeenCalledOnce();
  expect(getDialog().querySelector<HTMLInputElement>("input:checked")?.value).toBe("deny");
  await click("Save");
  expect(lastBody()).toEqual({ workspace: "folder", expected_revision: "r1", id: "1", description: "Drafts",
    rule: "Edit(drafts/**)", verdict: "deny" });
  await click("Remove rule");
  expect(getDialog().textContent).toContain("Edit(drafts/**)");
  await escape();
  expect(api).toHaveBeenCalledTimes(2);
  await click("Remove rule");
  await click("Remove");
  expect(lastBody()).toEqual({ workspace: "folder", expected_revision: "r2", id: "1" });
  expect(api.mock.calls.at(-1)?.[1]?.method).toBe("DELETE");
  expect(getDialog().querySelector("h2")?.textContent).toBe("Rules 0");
  expect(onClose).not.toHaveBeenCalled();
});

it("never offers edits for unapproved settings or unfamiliar syntax even with an editable flag", async () => {
  await mount({ ...initial, editable: false });
  expect(button("Add a rule")).toBeUndefined();
  await click("Drafts");
  expect(button("Edit rule")).toBeUndefined();
  expect(button("Remove rule")).toBeUndefined();
  expect(getDialog().textContent).toContain("read-only");
  expect(api).toHaveBeenCalledOnce();
});

it("leaves the source expression visible on an unsupported rule and doesn't offer a misleading editor", async () => {
  setLocale("zh-CN");
  await mount({ ...initial, rules: [{ ...first, rule: "github_*" }] });
  await click("Drafts");
  expect(getDialog().textContent).toContain("github_*");
  expect(getDialog().textContent).toContain("只能查看");
  expect(button("编辑规则")).toBeUndefined();
});

it("does not promise to enforce existing Read entries on ungated calls", async () => {
  await mount({ ...initial, rules: [{ ...first, rule: "Read", verdict: "deny", editable: false }] });
  await click("Drafts");
  expect(getDialog().textContent).toContain("Reading and searching skip this approval step");
  expect(getDialog().textContent).not.toContain("Won’t do this");
  expect(button("Edit rule")).toBeUndefined();
});

it("explains invalid rules and access revocation without dropping a draft or changing other rows", async () => {
  await mount({ ...initial, workspace: "revoked" }, 422, 403);
  await click("Drafts");
  await click("Edit rule");
  await select("A folder and its subfolders", "One file");
  await fill("drafts/new.md");
  await click("Save");
  expect(getDialog().textContent).toContain("Check the path");
  expect(lastBody().rule).toBe("Edit(drafts/new.md)");
  await click("Save");
  expect(getDialog().textContent).toContain("Check your access");
  expect(getDialog().querySelector<HTMLInputElement>("input:not([type=radio])")?.value).toBe("drafts/new.md");
});

it("retries loading and returns focus when the rule editor closes", async () => {
  await mount(503, initial);
  await click("Try again");
  await click("Add a rule");
  expect(document.activeElement).toBe(getDialog().querySelector("textarea"));
  await escape();
  expect(document.querySelectorAll("dialog")).toHaveLength(1);
  expect(button("Add a rule")).toBeDefined();
  expect(onClose).not.toHaveBeenCalled();
  expect(api).toHaveBeenCalledTimes(2);
});

it("reopens a conflicting new rule with the same conditions and saves only after reviewing the latest list", async () => {
  const folder = { ...initial, workspace: "conflict", rules: [] };
  const latest = { ...initial, workspace: "conflict", revision: "r2" };
  await mount(folder, 409, latest, { ...latest, revision: "r3" });
  await click("Add a rule");
  await fill("New files", "textarea");
  await select("Choose an action", "Write a file");
  await select("Choose a scope", "One file");
  await fill("new.md");
  await click("Save");
  await click("Reopen Rules");
  expect(button("Drafts")).toBeDefined();
  await click("Add a rule");
  expect(getDialog().querySelector("textarea")?.value).toBe("New files");
  expect(getDialog().querySelector("code")?.textContent).toBe("Write(new.md)");
  expect(api).toHaveBeenCalledTimes(3);
  await click("Save");
  expect(lastBody()).toEqual({ workspace: "conflict", expected_revision: "r2", id: null,
    description: "New files", verdict: "ask", rule: "Write(new.md)" });
  await click("Add a rule");
  expect(getDialog().querySelector("textarea")?.value).toBe("");
});

it("keeps a conflicting edit when closed, never applying it to a replacement rule or a new one", async () => {
  const folder = { ...initial, workspace: "replaced" };
  const other = { ...folder, revision: "r2", rules: [{ ...first, id: "other" }] };
  await mount(folder, 409, other);
  await click("Drafts");
  await click("Edit rule");
  await fill("Do not lose", "textarea");
  await click("Save");
  await click("Close rule editor");
  await click("Drafts");
  await click("Edit rule");
  expect(getDialog().querySelector("textarea")?.value).toBe(first.description);
  await click("Cancel");
  await act(async () => { getDialog().querySelector<HTMLButtonElement>('section[aria-label="Rules"] button')!.click(); });
  await click("Add a rule");
  expect(getDialog().querySelector("textarea")?.value).toBe("");
  await act(async () => root.render(null));
  await mount({ ...folder, revision: "r3" });
  await click("Drafts");
  await click("Edit rule");
  expect(getDialog().querySelector("textarea")?.value).toBe("Do not lose");
  await click("Cancel");
  await click("Discard changes");
  await click("Edit rule");
  expect(getDialog().querySelector("textarea")?.value).toBe(first.description);
});

it("opens a choice inside the rule editor's modal, where Escape closes only the choice", async () => {
  await mount({ ...initial, workspace: "layers" });
  await click("Add a rule");
  expect(document.querySelectorAll("dialog[open]")).toHaveLength(2);
  await click("Choose an action");
  const menu = getDialog().querySelector('[role="menu"]')!;
  expect(menu.contains(document.activeElement)).toBe(true);
  await act(async () => {
    document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, cancelable: true, key: "Escape" }));
  });
  expect(document.querySelector('[role="menu"]')).toBeNull();
  expect(document.querySelectorAll("dialog")).toHaveLength(2);
  expect(document.activeElement).toBe(button("Choose an action"));
});

it("promises a behavior only for the actions it knows go through approval", async () => {
  const rules = ["Write(a.md)", "Read", "ReadDocumentReview", "Bash(git push)"]
    .map((rule, id): WorkspaceRule => ({ id: String(id), rule, verdict: "deny", description: "", editable: id === 0 }));
  await mount({ ...initial, workspace: "kinds", rules });
  const shown = rules.map(({ rule }) => button(rule)!.textContent);
  expect(shown[0]).toContain("Won’t do this");
  expect(shown[1]).toContain("Reading and searching skip this approval step");
  for (const text of shown.slice(2)) {
    expect(text).toContain("Configured as deny. It only affects actions");
    expect(text).not.toContain("Won’t do this");
  }
});

it("never opens or reads another workspace's rules from the active conversation", async () => {
  const scope = { threadId: "a/b", environment: "team", folder: "/synthetic/Team", ready: true };
  const render = (id: string, dirty = false) => act(async () => root.render(
    <WorkspaceRuleScope value={scope}><WorkspaceRulesEntry id={id} name={id} dirty={dirty} /></WorkspaceRuleScope>
  ));
  await render("other");
  expect(document.body.textContent).toContain("Switch a conversation to this workspace");
  expect(document.querySelector("button")).toBeNull();
  expect(api).not.toHaveBeenCalled();
  await render("team", true);
  expect(document.body.textContent).toContain("Save workspace settings first");
  expect(api).not.toHaveBeenCalled();
  api.mockResolvedValueOnce(Response.json(initial));
  await render("team");
  await act(async () => document.querySelector("button")!.click());
  expect(api.mock.calls[0][0]).toBe(path);
  expect(getDialog().textContent).toContain("/synthetic/Team");
  expect(getDialog().textContent).not.toContain("Initial goal");
  await render("other");
  expect(document.querySelector("dialog")).toBeNull();
  expect(api).toHaveBeenCalledOnce();
});
