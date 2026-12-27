// @vitest-environment jsdom
import { act, type ReactElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ScheduledTask } from "../types/settings";
import "../lib/modalDialog.test.setup";

window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
const { TaskNotesSection } = await import("./TaskNotesSection");
const { TaskOverviewLine } = await import("./workflow");

/** One request held until the test answers it. */
interface Call {
  method: string;
  body: Record<string, string>;
  answer: (text: string) => Promise<void>;
  fail: () => Promise<void>;
}

let calls: Call[];
let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
let field: string;

const task = (id: string, runs: { finished_at: string }[] = []) =>
  ({ trigger_id: id, notes_enabled: true, runs, version: 1 }) as unknown as ScheduledTask;

// Every editor of a text the server keeps. A new one goes in this list.
const EDITORS: { name: string; field: string; read: string; box: () => HTMLInputElement | HTMLTextAreaElement | null; open: () => Promise<void>; save: () => Promise<void>; at: (id: string, seen: number) => ReactElement }[] = [
  {
    name: "a task's notes",
    field: "notes",
    read: "GET",
    box: () => host.querySelector("textarea"),
    open: async () => {},
    save: () => act(async () => void host.querySelector("textarea")!.dispatchEvent(new FocusEvent("focusout", { bubbles: true }))),
    at: (id, seen) => <TaskNotesSection task={task(id, seen > 1 ? [{ finished_at: String(seen) }] : [])} onChanged={() => {}} />,
  },
  {
    name: "a task's description",
    field: "text",
    read: "POST",
    box: () => host.querySelector("input"),
    open: () => press(/Change|Write one/),
    save: () => act(async () => host.querySelector("form")!.requestSubmit()),
    at: (id, seen) => <TaskOverviewLine triggerId={id} version={seen} />,
  },
];

const press = (label: RegExp) =>
  act(async () => [...host.querySelectorAll("button")].find((button) => label.test(button.textContent ?? ""))!.click());
const typeIn = (box: HTMLInputElement | HTMLTextAreaElement, text: string) =>
  act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(box), "value")!.set!.call(box, text);
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });

beforeEach(() => {
  calls = [];
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", (_url: string, init?: RequestInit) =>
    new Promise<Response>((resolve) => {
      calls.push({
        method: init?.method ?? "GET",
        body: init?.body ? JSON.parse(String(init.body)) : {},
        answer: (text) => act(async () => resolve(Response.json({ [field]: text }))),
        fail: () => act(async () => resolve(new Response("", { status: 503 }))),
      });
    }));
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

describe("workspace memory across conversation switches", () => {
  const closeRef = { current: null as (() => void) | null };
  const dialog = () => [...document.querySelectorAll("dialog[open]")].at(-1) ?? document.querySelector<HTMLElement>('section[aria-label="Memory"]')!;
  const box = () => dialog().querySelector("textarea")!;
  const click = (label: string) => act(async () => {
    if (label === "Close workspace") closeRef.current?.();
    else [...dialog().querySelectorAll("button")].find(el => el.textContent?.trim() === label || el.getAttribute("aria-label") === label)!.click();
  });
  async function open(thread: string, workspace: string, revision: string, put: (url: string, body: unknown) => Promise<Response>, writable = true) {
    const { WorkspaceMemoryPanel } = await import("./environment/WorkspaceNotesDialog");
    await act(async () => root.render(null));
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
      if (init?.method === "PUT") return put(url, JSON.parse(String(init.body)));
      return Promise.resolve(Response.json(url.endsWith("/memory")
        ? { workspace, revision, writable, goal: "Stored", auto: false, files: [{ file: "word.md", revision, trusted: true, description: "Topic", bytes: 11, modified: "2026-05-01T01:01:01Z" }] }
        : { file: "word.md", revision, trusted: true, text: "Stored text" }));
    });
    await act(async () => root.render(
      <WorkspaceMemoryPanel threadId={thread} workspaceName="Project" folder="/synthetic/project" scope={thread + workspace} closeRef={closeRef} onDraft={vi.fn()} onClose={vi.fn()}
        initialFile={thread === "link" ? "word.md" : undefined} />,
    ));
  }

  it("keeps the unsaved goal and a failed file edit with their original revisions until discarded", async () => {
    const put = vi.fn().mockResolvedValue(new Response(null, { status: 409 }));
    await open("first", "team", "v1", put);
    await typeIn(box(), "Draft goal");
    await open("link", "team", "v1", put);
    expect(dialog().textContent).toContain("Open reference: word.md");
    expect(box().value).toBe("Draft goal");
    await click("Cancel reference");
    await act(async () => (dialog().querySelector('[title="word.md"]') as HTMLElement).click());
    await click("Edit");
    await typeIn(box(), "Draft text");
    await click("Save");
    expect(dialog().textContent).toContain("changed elsewhere");
    await open("other", "different", "v2", put);
    expect(box().value).toBe("Stored");
    await open("again", "team", "v2", put);
    expect(box().value).toBe("Draft text");
    expect(put).toHaveBeenCalledOnce();
    await click("Save");
    expect(put).toHaveBeenLastCalledWith("/api/threads/again/memory/files/word.md",
      { workspace: "team", expected_revision: "v1", text: "Draft text" });
    await click("Cancel");
    await click("Discard changes");
    expect(box().value).toBe("Draft goal");
    await click("Auto memory");
    expect(put).toHaveBeenCalledTimes(2);
    // The goal was written on v1 and v2 is stored: it is saved only after a look at both.
    expect(dialog().textContent).toContain("This is the goal saved now");
    await click("Keep my text");
    await click("Save");
    expect(put).toHaveBeenLastCalledWith("/api/threads/again/memory",
      { workspace: "team", expected_revision: "v2", goal: "Draft goal", auto: false });
    await open("retry", "team", "v2", put);
    expect(box().value).toBe("Draft goal");
    await click("Cancel");
    await open("clean", "team", "v2", put);
    expect(box().value).toBe("Stored");
  });

  it("keeps a goal when the old dialog's save fails late and forgets it on confirmed close", async () => {
    let respond!: (response: Response) => void;
    const put = vi.fn(() => new Promise<Response>(resolve => { respond = resolve; }));
    await open("old", "pending", "g1", put);
    await typeIn(box(), "Unsaved goal");
    await click("Save");
    await open("new", "pending", "g2", put);
    await act(async () => respond(new Response(null, { status: 503 })));
    expect(box().value).toBe("Unsaved goal");
    await click("Close workspace");
    await click("Discard changes");
    await open("clean", "pending", "g2", put);
    expect(box().value).toBe("Stored");
    expect(put).toHaveBeenCalledOnce();
  });

  it("lets people copy or discard their drafts, but not save if the workspace became read-only", async () => {
    const put = vi.fn();
    await open("first", "protected", "g1", put);
    await typeIn(box(), "Draft goal");
    await click("Add file");
    await typeIn(box(), "Draft note");
    await typeIn(dialog().querySelector("input")!, "private");
    await open("readonly", "protected", "g1", put, false);
    expect(box().value).toBe("Draft note");
    expect(box().readOnly).toBe(true);
    expect(dialog().querySelector("input")?.readOnly).toBe(true);
    await click("Save");
    await click("Cancel");
    await click("Discard changes");
    expect(box().value).toBe("Draft goal");
    expect(box().readOnly).toBe(true);
    await click("Save");
    await click("Cancel");
    await open("again", "protected", "g1", put);
    expect(box().value).toBe("Stored");
    expect(put).not.toHaveBeenCalled();
  });

  it("keeps a new file name and body through an unmount and clears them after a successful retry", async () => {
    const put = vi.fn()
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(Response.json({ file: "style.md", text: "Text", trusted: true, revision: "w2" }));
    await open("new", "project", "w1", put);
    await click("Add file");
    await typeIn(dialog().querySelector("input")!, "style");
    await typeIn(box(), "Text");
    await open("other", "project", "w1", put);
    expect(dialog().querySelector("input")?.value).toBe("style");
    expect(box().value).toBe("Text");
    await click("Save");
    await open("retry", "project", "w1", put);
    expect(dialog().querySelector("input")?.value).toBe("style");
    expect(box().value).toBe("Text");
    await click("Save");
    expect(put).toHaveBeenLastCalledWith("/api/threads/retry/memory/files/style.md",
      { workspace: "project", expected_revision: null, text: "Text" });
    await open("done", "project", "w1", put);
    expect(box().value).toBe("Stored");
  });
});

let nextTask = 0;

describe.each(EDITORS)("$name", (editor) => {
  let id: string;
  const show = (seen = 1) => act(async () => root.render(editor.at(id, seen)));
  const writes = () => calls.filter((call) => call.method === "PUT");
  const reads = () => calls.filter((call) => call.method === editor.read);
  beforeEach(() => {
    field = editor.field;
    id = `t${nextTask++}`;
  });

  it("offers nothing to change before the stored text is there, and retries a failed read", async () => {
    await show();
    expect(editor.box()?.disabled ?? true).toBe(true);
    await reads()[0].fail();
    expect(editor.box()?.disabled ?? true).toBe(true);
    expect(host.textContent).toContain("Couldn’t load");
    await press(/Try again/);
    await reads()[1].answer("stored");
    await editor.open();
    expect(editor.box()!.value).toBe("stored");
    expect(writes()).toEqual([]);
  });

  it("keeps what is typed when a later read answers", async () => {
    await show();
    await reads()[0].answer("stored");
    await editor.open();
    await show(2);
    await typeIn(editor.box()!, "typed");
    await reads()[1].answer("from the server");
    expect(editor.box()!.value).toBe("typed");
  });

  it("keeps what is typed while a save is on its way, and saves it next", async () => {
    await show();
    await reads()[0].answer("stored");
    await editor.open();
    await typeIn(editor.box()!, "first");
    await editor.save();
    await typeIn(editor.box()!, "first and second");
    await editor.save();
    await writes()[0].answer("first");
    expect(editor.box()!.value).toBe("first and second");
    await writes()[1].answer("first and second");
    expect(writes().map((call) => call.body[editor.field])).toEqual(["first", "first and second"]);
  });

  it("keeps the text of a failed save, also over a reopened page, and sends it again", async () => {
    await show();
    await reads()[0].answer("stored");
    await editor.open();
    await typeIn(editor.box()!, "typed");
    await editor.save();
    await writes()[0].fail();
    expect(editor.box()!.value).toBe("typed");
    expect(host.textContent).toContain("Not saved. Your text is still here.");

    await act(async () => root.render(null));
    await show();
    await reads()[1].answer("stored");
    expect(editor.box()!.value).toBe("typed");
    await editor.save();
    await writes()[1].answer("typed");
    expect(host.textContent).not.toContain("Not saved");
    expect(writes()[1].body[editor.field]).toBe("typed");
  });

  it("keeps a second unsaved text after a reopened page saved the first", async () => {
    const reopen = async () => {
      await act(async () => root.render(null));
      await show();
      await reads().at(-1)!.answer("stored");
    };
    await show();
    await reads()[0].answer("stored");
    await editor.open();
    await typeIn(editor.box()!, "first");
    await reopen();
    if (!editor.box()) await editor.open();
    await editor.save();
    await writes()[0].answer("first");
    if (!editor.box()) await press(/Change/);
    await typeIn(editor.box()!, "second");
    await reopen();
    if (!editor.box()) await editor.open();
    expect(editor.box()!.value).toBe("second");
  });

  it("ignores a read that started before a save", async () => {
    await show();
    await reads()[0].answer("stored");
    await editor.open();
    await show(2);
    await typeIn(editor.box()!, "typed");
    await editor.save();
    await writes()[0].answer("typed");
    await reads()[1].answer("stored");
    expect(editor.box()?.value ?? host.textContent).toContain("typed");
  });
});

// Unlike a note, the rule's description and its structured conditions must travel together.
it("recovers a failed rule edit only in its workspace and retries against the reopened revision", async () => {
  const { WorkspaceSettingsDialog } = await import("./environment");
  const row = { id: "target", description: "Stored", verdict: "ask", rule: "Edit(old/**)", editable: true };
  const saved = { ...row, description: "Typed", rule: "Edit(reports/**)", verdict: "deny" };
  const put = vi.fn()
    .mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockResolvedValueOnce(Response.json({ workspace: "team", revision: "r3", editable: true, rules: [saved] }));
  const click = (label: string) => act(async () => {
    [...document.querySelectorAll("button")].find(el => el.textContent?.trim().startsWith(label))!.click();
  });
  const editor = () => [...document.querySelectorAll("dialog")].at(-1)!;
  const open = async (workspace: string, revision: string) => {
    await act(async () => root.render(null));
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
      if (init?.method === "PUT") return put(JSON.parse(String(init.body)));
      return Promise.resolve(Response.json(url.endsWith("/rules")
        ? { workspace, revision, editable: true, rules: [row] }
        : { workspace, revision, writable: false, goal: "", auto: false, files: [] }));
    });
    await act(async () => root.render(
      <WorkspaceSettingsDialog threadId="chat" workspaceName={workspace} folder="/synthetic/rules" onClose={vi.fn()} />,
    ));
    await click("Stored");
    await click("Edit rule");
  };
  await open("team", "r1");
  await typeIn(editor().querySelector("textarea")!, "Typed");
  await typeIn(editor().querySelector<HTMLInputElement>("input:not([type=radio])")!, "reports");
  await act(async () => editor().querySelector<HTMLInputElement>('input[value="deny"]')!.click());
  await click("Save");
  expect(editor().textContent).toContain("Couldn’t save the rule");
  await open("another", "r1");
  expect(editor().querySelector("textarea")!.value).toBe("Stored");
  await open("team", "r2");
  expect(editor().querySelector("textarea")!.value).toBe("Typed");
  expect(editor().querySelector("code")!.textContent).toBe("Edit(reports/**)");
  expect(editor().querySelector<HTMLInputElement>("input:checked")!.value).toBe("deny");
  expect(put).toHaveBeenCalledOnce();
  await click("Save");
  expect(put).toHaveBeenLastCalledWith({
    workspace: "team", expected_revision: "r2", id: "target", description: "Typed", verdict: "deny", rule: "Edit(reports/**)",
  });
  await open("team", "r4");
  expect(editor().querySelector("textarea")!.value).toBe("Stored");
});
