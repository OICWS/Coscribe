// @vitest-environment jsdom
import { act, type ComponentProps } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "../../lib/i18n";
vi.hoisted(() => { window.matchMedia ??= (query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList; });
import "../../lib/modalDialog.test.setup";
import { useNotesLink } from "./useNotesLink";
import { WorkspaceMemoryPanel } from "./WorkspaceNotesDialog";

const index = { file: "MEMORY.md", revision: "r1", trusted: true, text: "汉".repeat(4500) };
const entry = { ...index, description: "Index", bytes: 13_500, modified: "2026-05-01T01:01:01Z" };
const view = { workspace: "folder", revision: "s1", goal: "Write", writable: true, auto: false, files: [entry] };
const topic = { file: "word.md", revision: "w2", text: "<!-- exact comment -->\n![img](https://test.invalid)", trusted: false };
const api = "/api/threads/a%2Fb/memory";
const request = vi.fn<typeof fetch>();
const onClose = vi.fn();
const onDraft = vi.fn();
let root: ReturnType<typeof createRoot>;
let opener: HTMLButtonElement;
const closeRef = { current: null as (() => void) | null };

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", request.mockReset());
  onDraft.mockClear();
  onClose.mockClear();
  opener = document.body.appendChild(document.createElement("button"));
  opener.focus();
  root = createRoot(document.body.appendChild(document.createElement("div")));
});

afterEach(async () => {
  await act(async () => root.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
  setLocale("en");
});

const render = (props: Partial<ComponentProps<typeof WorkspaceMemoryPanel>> = {}) => act(async () => {
  root.render(<WorkspaceMemoryPanel threadId="a/b" workspaceName="Test" folder="/synthetic/Test" scope="test" closeRef={closeRef} onClose={onClose} onDraft={onDraft} {...props}/>);
});
const body = () => document.body.textContent;
const panel = () => document.querySelector<HTMLElement>('section[aria-label="Memory"],section[aria-label="记忆"]')!;
const dialog = () => Array.from(document.querySelectorAll("dialog")).at(-1) ?? panel();
const find = (name: string) => Array.from(dialog().querySelectorAll("button")).find(el =>
  el.getAttribute("aria-label") === name || el.textContent?.trim() === name);
const click = (name: string) => act(async () => { if (name === "Close workspace") closeRef.current?.(); else find(name)!.click(); });
const edit = (selector: string, value: string) => act(async () => {
  const el = dialog().querySelector<HTMLInputElement | HTMLTextAreaElement>(selector)!;
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value")!.set!.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
const lastBody = () => JSON.parse(String(request.mock.calls.at(-1)![1]?.body));
const respond = (...items: unknown[]) => {
  for (const item of items) request.mockResolvedValueOnce(typeof item === "number" ? new Response(null, { status: item }) : Response.json(item));
};

it("scopes deep links to this workspace, shows exactly what will be trusted and approves the displayed revision only", async () => {
  respond(view, topic, { ...topic, trusted: true }, view);
  await render({ initialFile: topic.file, initialRevision: "w1" });
  expect(request.mock.calls.map(([path]) => path)).toEqual([api, api + "/files/word.md?workspace=folder"]);
  expect(body()).toContain("has changed since Coscribe read it");
  expect(body()).toContain("<!-- exact comment -->");
  expect(document.querySelector("img")).toBeNull();
  await click("Use this file");
  expect(request.mock.calls[2][1]?.method).toBe("PUT");
  expect(JSON.parse(String(request.mock.calls[2][1]?.body))).toEqual({ workspace: "folder", expected_revision: "w2", text: topic.text });
  expect(find("Use this file")).toBeUndefined();
  expect(document.querySelector("img")).toBeNull();
});

it("preserves unsaved edits on conflicts, then saves a separate copy without overwriting", async () => {
  respond(view, topic, 409, { ...topic, file: "new.md", revision: "w3", trusted: true, text: "Edited" }, view);
  await render({ initialFile: topic.file });
  await click("Edit");
  await edit("textarea", "Edited");
  await click("Save");
  expect(lastBody()).toEqual({ workspace: "folder", expected_revision: "w2", text: "Edited" });
  expect(dialog().querySelector("textarea")?.value).toBe("Edited");
  expect(body()).toContain("changed elsewhere");
  await click("Save as a new file");
  await edit("input", "new");
  await click("Save");
  expect(request.mock.calls[3][0]).toBe(api + "/files/new.md");
  expect(JSON.parse(String(request.mock.calls[3][1]?.body))).toEqual({ workspace: "folder", expected_revision: null, text: "Edited" });
  expect(body()).toContain("new.md");
  expect(body()).not.toContain("changed elsewhere");
});

it("saves goal and auto memory separately with the currently confirmed settings revision", async () => {
  respond(view, { ...view, goal: "Read", revision: "s2" }, { ...view, goal: "Read", revision: "s3", auto: true });
  await render();
  await edit("textarea", "Read");
  expect(find("Auto memory")?.disabled).toBe(true);
  await click("Save");
  expect(lastBody()).toEqual({ workspace: "folder", expected_revision: "s1", goal: "Read", auto: false });
  await click("Auto memory");
  expect(lastBody()).toEqual({ workspace: "folder", expected_revision: "s2", goal: "Read", auto: true });
  expect(find("Auto memory")?.getAttribute("aria-checked")).toBe("true");
});

it("respects read-only permissions and escapes the file before closing the dock", async () => {
  respond({ ...view, writable: false }, topic);
  await render({ initialFile: topic.file });
  expect(panel()).toBeTruthy();
  expect(document.querySelector("dialog")).toBeNull();
  expect(find("Use this file")).toBeUndefined();
  expect(find("Edit")).toBeUndefined();
  expect(find("Delete")).toBeUndefined();
  const escape = () => act(async () => { dialog().dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })); });
  await escape();
  expect(find("Auto memory")?.disabled).toBe(true);
  expect(dialog().querySelector("textarea")?.readOnly).toBe(true);
  expect(find("Add file")).toBeUndefined();
  expect(onClose).not.toHaveBeenCalled();
  await escape();
  expect(onClose).toHaveBeenCalledOnce();
  await act(async () => root.render(null));
});

it("requires confirmation and the exact revision to delete a topic", async () => {
  respond(view, topic, { ok: true });
  await render({ initialFile: topic.file });
  await click("Delete");
  expect(document.activeElement).toBe(find("Cancel"));
  await click("Cancel");
  expect(request).toHaveBeenCalledTimes(2);
  await click("Delete");
  await click("Delete");
  expect(request.mock.calls[2][1]?.method).toBe("DELETE");
  expect(lastBody()).toEqual({ workspace: "folder", expected_revision: "w2" });
  expect(find("Add file")).toBeDefined();
});

it("uses UTF-8 bytes for the warning, then prepares an editable request with no write or send", async () => {
  respond(view, index);
  await render({ initialFile: index.file });
  expect(find("Delete")).toBeUndefined();
  await click("Draft request to Coscribe");
  expect(dialog().querySelector("textarea")?.value).toContain("13,500 of 16,384 bytes");
  expect(onDraft).not.toHaveBeenCalled();
  expect(find("Draft request to Coscribe")?.disabled).toBe(true);
  await click("Move request to chat for review");
  expect(onDraft).toHaveBeenCalledWith(expect.stringContaining("12,288"));
  expect(onClose).toHaveBeenCalledOnce();
  expect(request).toHaveBeenCalledTimes(2);
});

it("keeps local archiving separate from the conversation, confirms and handles nothing eligible", async () => {
  respond(view, index, 422, { ...index, revision: "r2", text: "See archive.md" }, view);
  await render({ initialFile: index.file, canDraft: false });
  expect(find("Draft request to Coscribe")?.disabled).toBe(true);
  expect(body()).toContain("Finish your draft");
  await click("Archive finished work");
  expect(request).toHaveBeenCalledTimes(2);
  await click("Archive finished work");
  expect(request.mock.calls[2][0]).toBe(api + "/archive");
  expect(request.mock.calls[2][1]?.method).toBe("POST");
  expect(lastBody()).toEqual({ workspace: "folder", expected_revision: "r1" });
  expect(body()).toContain("Nothing could be moved safely");
  await click("Archive finished work");
  await click("Archive finished work");
  expect(body()).toContain("See archive.md");
  expect(find("Archive finished work")).toBeUndefined();
  expect(onDraft).not.toHaveBeenCalled();
});

it("requires approval before archiving and confirmation to discard typed changes", async () => {
  respond(view, { ...index, trusted: false });
  await render({ initialFile: index.file });
  expect(find("Archive finished work")).toBeUndefined();
  await click("Edit");
  await edit("textarea", "Unsaved");
  await click("Close workspace");
  await click("Cancel");
  expect(dialog().querySelector("textarea")?.value).toBe("Unsaved");
  await click("Close workspace");
  await click("Discard changes");
  expect(onClose).toHaveBeenCalledOnce();
  expect(request).toHaveBeenCalledTimes(2);
});

it("creates an index with an explicit null revision, enforces the byte limit and lets the user clear the last note", async () => {
  respond({ ...view, files: [] }, index, view, { ...index, text: "", revision: "r2" }, view);
  await render();
  await click("Create MEMORY.md");
  expect(dialog().querySelector("input")?.value).toBe("MEMORY.md");
  await edit("textarea", "汉".repeat(5462));
  expect(find("Save")?.disabled).toBe(true);
  await edit("textarea", index.text);
  await click("Save");
  expect(request.mock.calls[1][0]).toBe(api + "/files/MEMORY.md");
  expect(JSON.parse(String(request.mock.calls[1][1]?.body)).expected_revision).toBeNull();
  await click("Edit");
  await edit("textarea", "");
  await click("Save");
  expect(JSON.parse(String(request.mock.calls[3][1]?.body))).toEqual({ workspace: "folder", expected_revision: "r1", text: "" });
});

it("rejects paths before a request, including forged links, and accepts a short Chinese file name", async () => {
  setLocale("zh-CN");
  respond(view);
  await render({ initialFile: "../word.md" });
  expect(body()).toContain("无法打开这个文件");
  await click("添加文件");
  await edit("input", "../name");
  await edit("textarea", "中文内容");
  expect(find("保存")?.disabled).toBe(true);
  expect(body()).toContain("不含文件夹路径");
  await edit("input", "项目");
  expect(find("保存")?.disabled).toBe(false);
  expect(request).toHaveBeenCalledTimes(1);
});

const key = (name: string, shiftKey = false) => act(async () => {
  document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key: name, shiftKey, bubbles: true, cancelable: true }));
});

it("keeps confirmation modal and returns the still-unsaved text when cancelled", async () => {
  respond({ ...view, workspace: "another folder" });
  await render();
  await edit("textarea", "Read");
  panel().querySelector("textarea")!.focus();
  const editor = document.activeElement;
  await click("Close workspace");
  expect(document.querySelectorAll("dialog[open]")).toHaveLength(1);
  expect(document.activeElement).toBe(find("Cancel"));
  await key("Tab", true);
  expect(document.activeElement).toBe(find("Discard changes"));
  await key("Tab");
  expect(document.activeElement).toBe(find("Cancel"));
  await act(async () => { dialog().dispatchEvent(new Event("cancel", { cancelable: true })); });
  expect(document.querySelectorAll("dialog")).toHaveLength(0);
  expect(document.activeElement).toBe(editor);
  expect(panel().querySelector("textarea")?.value).toBe("Read");
  expect(onClose).not.toHaveBeenCalled();
});

it("shows the goal another window saved beside the refused one, and saves only what was chosen", async () => {
  const mine = { ...view, workspace: "two windows" };
  const theirs = { ...mine, goal: "Theirs", revision: "s2" };
  respond(mine, 409, theirs, { ...theirs, goal: "Mine", revision: "s3" });
  await render();
  await edit("textarea", "Mine");
  await click("Save");
  expect(dialog().querySelector("textarea")?.value).toBe("Mine");
  expect(dialog().querySelector('[role="group"]')?.textContent).toContain("Theirs");
  expect(find("Save")).toBeUndefined();
  // Choosing one's own text writes nothing yet.
  await click("Keep my text");
  expect(request).toHaveBeenCalledTimes(3);
  await click("Save");
  expect(lastBody()).toEqual({ workspace: "two windows", expected_revision: "s2", goal: "Mine", auto: false });
  expect(find("Keep my text")).toBeUndefined();

  respond(409, { ...theirs, revision: "s4" });
  await edit("textarea", "Mine again");
  await click("Save");
  await click("Use the saved goal");
  expect(dialog().querySelector("textarea")?.value).toBe("Theirs");
  expect(body()).not.toContain("changed elsewhere");
  expect(request).toHaveBeenCalledTimes(6);
});

it("closes the dialog when the conversation moves to another workspace, without a new picker", async () => {
  let link!: ReturnType<typeof useNotesLink>;
  function Picker({ scope }: { scope: string }) {
    link = useNotesLink(scope);
    return <button>{link.dialog ? "open" : "closed"}</button>;
  }
  await act(async () => root.render(<Picker scope="one" />));
  const picker = document.querySelector("div button")!;
  await act(async () => link.setDialog({}));
  expect(picker.textContent).toBe("open");
  await act(async () => root.render(<Picker scope="two" />));
  expect(picker.textContent).toBe("closed");
  expect(picker.isConnected).toBe(true);
});

it("queues the last explicit reference while a note is dirty, then opens it after a confirmed discard", async () => {
  respond({ ...view, workspace: "queued ref" }, topic);
  await render({ initialFile: topic.file, referenceKey: 1 });
  await click("Edit");
  await edit("textarea", "Unsent note");
  await render({ initialFile: index.file, initialRevision: "old", referenceKey: 2 });
  expect(body()).toContain("Open reference: MEMORY.md");
  expect(dialog().querySelector("textarea")?.value).toBe("Unsent note");
  expect(request).toHaveBeenCalledTimes(2);
  await click("Cancel reference");
  expect(body()).not.toContain("Open reference:");
  expect(dialog().querySelector("textarea")?.value).toBe("Unsent note");
  await render({ initialFile: "other.md", referenceKey: 3 });
  await render({ initialFile: index.file, initialRevision: "old", referenceKey: 4 });
  expect(body()).toContain("Open reference: MEMORY.md");
  expect(body()).not.toContain("Open reference: other.md");
  await click("Discard edits…");
  await click("Cancel");
  expect(dialog().querySelector("textarea")?.value).toBe("Unsent note");
  expect(request).toHaveBeenCalledTimes(2);
  respond(403);
  await click("Save");
  expect(dialog().querySelector("textarea")?.value).toBe("Unsent note");
  expect(body()).toContain("Open reference: MEMORY.md");
  expect(request).toHaveBeenCalledTimes(3);
  respond(index);
  await click("Discard edits…");
  await click("Discard and open");
  expect(body()).toContain("has changed since Coscribe read it");
  expect(body()).not.toContain("Open reference:");
  expect(request.mock.calls.at(-1)?.[0]).toBe(api + "/files/MEMORY.md?workspace=queued%20ref");
  expect(body()).toContain(index.text);
});

it("opens a queued reference only after saving the original note, without replacing its revision", async () => {
  const folder = { ...view, workspace: "saved ref" };
  respond(folder, topic);
  await render({ initialFile: topic.file, referenceKey: 1 });
  await click("Edit");
  await edit("textarea", "Saved note");
  await render({ initialFile: index.file, referenceKey: 2 });
  respond({ ...topic, text: "Saved note", revision: "w3", trusted: true }, folder, index);
  await click("Save");
  expect(request.mock.calls[2][1]?.method).toBe("PUT");
  expect(JSON.parse(String(request.mock.calls[2][1]?.body))).toEqual({ workspace: folder.workspace, expected_revision: "w2", text: "Saved note" });
  expect(request.mock.calls.at(-1)?.[0]).toBe(api + "/files/MEMORY.md?workspace=saved%20ref");
  expect(body()).toContain(index.text);
  expect(body()).not.toContain("Open reference:");
});

it("preserves the pending goal and independent request while resolving a reference", async () => {
  respond({ ...view, workspace: "pending goal" });
  await render();
  await edit("textarea", "Unsaved goal");
  await edit('textarea[aria-label="Tell Coscribe what to change or remove"]', "Independent request");
  await render({ initialFile: topic.file, referenceKey: 1 });
  expect(body()).toContain("Open reference: word.md");
  expect(request).toHaveBeenCalledTimes(1);
  respond(topic);
  await click("Cancel"); // Cancel the goal edit, not the pending reference.
  expect(body()).toContain(topic.text);
  expect(dialog().querySelector('textarea[aria-label="Tell Coscribe what to change or remove"]')?.textContent).toBe("Independent request");
  expect(request.mock.calls.at(-1)?.[0]).toBe(api + "/files/word.md?workspace=pending%20goal");
  // Clear the independent request through the normal confirmed close path.
  await click("Close workspace");
  await click("Discard changes");
});

it("acknowledges a handled reference across a panel remount without clearing a newer click", async () => {
  let link!: ReturnType<typeof useNotesLink>;
  function Links({ scope }: { scope: string }) {
    link = useNotesLink(scope);
    return <span>{link.dialog?.file}</span>;
  }
  await act(async () => root.render(<Links scope="one" />));
  await act(async () => link.setDialog({ file: "alpha.md" }));
  const first = link.key;
  const staleAck = link.clearReference;
  await act(async () => link.clearReference(first));
  expect(link.dialog).toBeNull();
  await act(async () => link.setDialog({ file: "alpha.md" }));
  expect(link.key).toBeGreaterThan(first);
  await act(async () => staleAck(first));
  expect(link.dialog?.file).toBe("alpha.md");
  const second = link.key;
  await act(async () => root.render(<Links scope="two" />));
  await act(async () => link.setDialog({ file: "beta.md" }));
  await act(async () => staleAck(second));
  expect(link.dialog?.file).toBe("beta.md");
  await act(async () => root.render(<Links scope="one" />));
  await act(async () => link.setDialog({ file: "alpha.md" }));
  expect(link.key).toBeGreaterThan(second);
  await act(async () => staleAck(second));
  expect(link.dialog?.file).toBe("alpha.md");
});
