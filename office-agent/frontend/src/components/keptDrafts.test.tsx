// @vitest-environment jsdom
import { act, type ReactElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ScheduledTask } from "../types/settings";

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
