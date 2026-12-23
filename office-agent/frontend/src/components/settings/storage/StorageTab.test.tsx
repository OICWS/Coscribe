// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { StorageTab } from "./StorageTab";

const MB = 1024 * 1024;
type Answer = Response | Promise<Response>;

let container: HTMLElement;
let root: Root;
let asked: string[];
let answers: Record<string, (body: unknown) => Answer>;

const place = (id: string, group: string, exists = true) => ({ id, group, exists, folder: exists ? `C:\\state\\${id}` : null });
const size = (bytes: number, more = {}) => Response.json({ size: bytes, files: bytes ? 1 : 0, unreadable: false, linked: false, ...more });
const row = (name: string) => document.querySelector<HTMLElement>(`[data-setting-label="${name}"]`)!;
const button = (text: string, within: ParentNode = document) =>
  [...within.querySelectorAll("button")].find((b) => b.textContent === text || b.getAttribute("aria-label") === text)!;
const click = (target: HTMLElement) => act(async () => target.click());

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  asked = [];
  answers = {
    "/api/storage": () => Response.json({
      places: [place("script_output", "clear"), place("previews", "clear", false), place("skills", "elsewhere"), place("keys", "shown"), place("uploads", "yours"), place("docs", "yours"), place("libreoffice", "reinstall", false)],
    }),
    "/api/storage/script_output/size": () => size(2 * MB),
    "/api/storage/skills/size": () => size(1.5 * MB, { unreadable: true }),
    "/api/storage/keys/size": () => size(100, { linked: true }),
    "/api/storage/uploads/size": () => size(MB),
    "/api/storage/docs/size": () => size(2 * MB),
  };
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const key = init?.method ? `${init.method} ${path}` : path;
    asked.push(key);
    const answer = answers[key];
    return answer ? answer(init?.body ? JSON.parse(init.body as string) : null) : new Response(null, { status: 404 });
  });
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

const show = (props: Partial<Parameters<typeof StorageTab>[0]> = {}) =>
  act(async () => root.render(<StorageTab onNavigate={vi.fn()} onOpenSetting={vi.fn()} {...props} />));

it("adds the places up one after another and says what it could not count", async () => {
  let first!: (response: Response) => void;
  answers["/api/storage/script_output/size"] = () => new Promise((resolve) => (first = resolve));
  await show();
  expect(asked).toEqual(["/api/storage", "/api/storage/script_output/size"]);
  expect(container.textContent).toContain("Adding up…");

  await act(async () => first(size(2 * MB)));
  expect(asked.slice(2)).toEqual(["/api/storage/skills/size", "/api/storage/keys/size", "/api/storage/uploads/size", "/api/storage/docs/size"]);
  expect(container.querySelector('[data-testid="storage-total"]')?.textContent).toBe("6.5 MB");
  expect(container.textContent).not.toContain("Adding up…");
  expect(row("Script output").textContent).toContain("2 MB");
  expect(row("Plugins").textContent).toContain("Part of this could not be read");
  expect(row("Keys and sign-ins").textContent).toContain("a link to another folder");
  // Listed though it is empty, and nothing to clear. A download that isn't here is not listed.
  expect(row("Page previews").textContent).toContain("Empty");
  expect(button("Clear · Page previews").disabled).toBe(true);
  expect(row("LibreOffice")).toBeNull();
});

it("clears only after a yes, says what was freed and measures the place again", async () => {
  answers["POST /api/storage/script_output/clear"] = () => {
    answers["/api/storage/script_output/size"] = () => size(0);
    return Response.json({ freed: 2 * MB, files: 1, left: 2 });
  };
  await show();
  await click(button("Clear · Script output"));
  await click(button("Cancel"));
  expect(asked).not.toContain("POST /api/storage/script_output/clear");

  await click(button("Clear · Script output"));
  await click(button("Clear", document.querySelector('[role="alertdialog"], [role="dialog"]')!));
  expect(row("Script output").querySelector('[role="status"]')?.textContent).toBe("2 MB freed. 2 files are in use and stayed.");
  expect(row("Script output").textContent).toContain("Empty");
  expect(container.querySelector('[data-testid="storage-total"]')?.textContent).toBe("4.5 MB");
});

it("says why nothing was cleared", async () => {
  answers["POST /api/storage/script_output/clear"] = () => Response.json({ error: "at_work" }, { status: 409 });
  await show();
  await click(button("Clear · Script output"));
  await click(button("Clear", document.querySelector('[role="alertdialog"], [role="dialog"]')!));
  expect(row("Script output").querySelector('[role="status"]')?.textContent).toContain("nothing was cleared");
});

it("opens the page a place is managed on", async () => {
  const onOpenSetting = vi.fn();
  await show({ onOpenSetting });
  await click(button("Manage · Plugins"));
  expect(onOpenSetting).toHaveBeenCalledWith("skills");
});

it("moves only the chosen uploads, with the conversations that use each named first", async () => {
  const file = (name: string, more = {}) => ({ path: `C:\\Work\\.coscribe\\uploads\\${name}`, name, workspace: "C:\\Work", size: MB, modified: 5, chats: [], tasks: [], ...more });
  let moved: unknown;
  answers["/api/threads"] = () => Response.json([{ thread_id: "a", preview: "Budget (Attached files, now in the workspace: .coscribe/uploads/used.xlsx)" }]);
  answers["/api/storage-uploads"] = () => Response.json({ files: [file("used.xlsx", { chats: ["a"], tasks: ["Weekly report"] }), file("old.xlsx")] });
  answers["POST /api/storage-uploads/recycle"] = (body) => {
    moved = body;
    answers["/api/storage/uploads/size"] = () => size(0);
    answers["/api/storage/docs/size"] = () => size(0);
    return Response.json({ freed: MB, files: 1, left: 0 });
  };
  await show();
  await click(button("Choose files…"));
  const dialog = document.querySelector<HTMLElement>('[role="dialog"]')!;
  expect(dialog.textContent).toContain("Used in Budget, scheduled task Weekly report");
  expect(button("Move 0 files to the Recycle Bin", dialog).disabled).toBe(true);

  await click(button("Select unused", dialog));
  await click(button("Move 1 file to the Recycle Bin", dialog));
  expect(moved).toEqual({ files: [{ path: file("old.xlsx").path, size: MB, modified: 5 }] });
  expect(dialog.textContent).toContain("1 file moved, 1 MB.");
  // A Doc's versions went with it.
  expect(container.querySelector('[data-testid="storage-total"]')?.textContent).toBe("3.5 MB");
});

it("takes a place that is gone out of the total", async () => {
  await show();
  answers["/api/storage"] = () => Response.json({ places: [place("skills", "elsewhere")] });
  await click(button("Refresh"));
  expect(container.querySelector('[data-testid="storage-total"]')?.textContent).toBe("1.5 MB");
});
