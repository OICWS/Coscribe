// @vitest-environment jsdom
import { act } from "react";
import SpreadsheetPreview from "../components/SpreadsheetPreview";
import { useSlideDeck } from "../components/slides/useSlideDeck";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { chatReducer, historyToItems, initialChatState } from "../state/reducer";
import { useOpenFile, useViewerContent, ViewerAdopted } from "./useOpenFile";

afterEach(() => vi.unstubAllGlobals());

it("keeps the selected PDF on this message, ignores late reads and clears a closed viewer", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const pdf = { path: "/dock-checklist.pdf", type: "pdf", revision: "abc" };
  let finish!: (response: Response) => void;
  const late = new Promise<Response>((resolve) => { finish = resolve; });
  const fetch = vi.fn().mockReturnValueOnce(late).mockResolvedValue({ ok: true, json: () => pdf });
  vi.stubGlobal("fetch", fetch);
  let selection!: ReturnType<typeof useOpenFile>;
  function Probe({ thread, viewer }: { thread: string; viewer?: string }) {
    selection = useOpenFile(thread, viewer, true);
    return null;
  }
  const root = createRoot(document.createElement("div"));
  await act(async () => root.render(<Probe thread="a" viewer="Rollup.xlsx" />));
  expect(selection.problem).toMatch(/Checking/);
  expect(fetch).not.toHaveBeenCalled();
  await act(async () => selection.adopt("a", "Rollup.xlsx", "1"));
  await act(async () => selection.preview("a", "dock-checklist.pdf"));
  await act(async () => finish(Response.json({ path: "/Rollup.xlsx", type: "xlsx", revision: "1" })));
  expect(selection.file).toEqual(pdf);
  expect(fetch.mock.calls[1][0]).toBe("/api/threads/a/open-file?path=dock-checklist.pdf");
  const text = "Printed footer page number";
  const sent = chatReducer(initialChatState, { type: "local_user_message", text, instant: false, openFile: selection.file });
  const replay = historyToItems([{ kind: "user", text, open_file: pdf }]);
  for (const item of [sent.items[0], replay[0]]) expect(item).toMatchObject({ text, openFile: pdf });
  const stopped = chatReducer(sent, { type: "agent_message", text: "[stopped]", unrecorded: true });
  expect(stopped.items[0]).toMatchObject({ text, turnIndex: -1 });
  const stale = chatReducer(sent, { type: "error", message: "stale", stale_open_file: true });
  expect(stale.items[0]).toMatchObject({ text, turnIndex: -1 });
  const retry = chatReducer(stale, { type: "local_user_message", text, instant: false });
  expect(retry.items[1]).toMatchObject({ text, turnIndex: 0 });
  const revised = { ...pdf, revision: "after agent save" };
  fetch.mockResolvedValueOnce(Response.json(revised));
  await act(async () => selection.onPanelAction({ type: "adopted", threadId: "a", path: "dock-checklist.pdf", inline: true }));
  expect(selection.file).toEqual(revised);
  await act(async () => selection.preview("a", null));
  expect(selection.file?.type).toBe("xlsx");
  await act(async () => root.render(<Probe thread="a" />));
  expect(selection.file).toBeUndefined();
  expect(selection.problem).toBeUndefined();
  await act(async () => root.render(<Probe thread="b" />));
  await act(async () => selection.preview("a", pdf.path));
  expect(selection.file).toBeUndefined();
  expect(fetch).toHaveBeenCalledTimes(3);
  act(() => root.unmount());
});

it("pins the message to adopted content and keeps the binding through a message edit", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const path = "/North.md";
  const read = (revision: string) => ({ path, type: "markdown", revision });
  const fetch = vi.fn()
    .mockResolvedValueOnce(Response.json(read("before")))
    .mockResolvedValueOnce(Response.json(read("saved")))
    .mockResolvedValueOnce(Response.json(read("agent")))
    .mockResolvedValueOnce(Response.json(read("unseen")))
    .mockResolvedValueOnce(Response.json(read("reopened")));
  vi.stubGlobal("fetch", fetch);
  let bound!: ReturnType<typeof useOpenFile>;
  function Viewer({ version }: { version?: string }) {
    useViewerContent("a", path, version, version);
    return null;
  }
  function Probe({ version }: { version?: string }) {
    bound = useOpenFile("a", path, false);
    return <ViewerAdopted.Provider value={bound.adopt}><Viewer version={version} /></ViewerAdopted.Provider>;
  }
  const root = createRoot(document.createElement("div"));
  await act(async () => root.render(<Probe />));
  expect(bound.file).toEqual(read("before"));
  await act(async () => bound.adopt("a", path, "saved"));
  expect(bound.file).toEqual(read("saved"));
  await act(async () => root.render(<Probe />));
  await act(async () => bound.adopt("a", "/old.md"));
  expect(fetch).toHaveBeenCalledTimes(2);
  await act(async () => root.render(<Probe version="agent" />));
  await act(async () => root.render(<Probe version="agent" />));
  expect(fetch).toHaveBeenCalledTimes(3);
  expect(bound.file).toEqual(read("agent"));
  const sent = chatReducer(initialChatState, { type: "local_user_message", text: "this", instant: false, openFile: bound.file });
  const edited = chatReducer(sent, { type: "local_edit_message", turnIndex: 0, text: "summarize this" });
  expect(edited.items[0]).toMatchObject({ openFile: read("agent") });
  await act(async () => bound.adopt("a", path, "different"));
  expect(bound.file).toBeUndefined();
  expect(bound.problem).toBeTruthy();
  await act(async () => root.render(<Probe />));
  await act(async () => bound.reopen());
  expect(bound.file).toEqual(read("reopened"));
  act(() => root.unmount());
});

it.each(["xlsx", "pptx"])("does not bind unseen %s bytes after a preview response", async (type) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const path = `/Rollup.${type}`;
  const shown = "a".repeat(64);
  const saved = "b".repeat(64);
  let preview = shown;
  vi.stubGlobal("fetch", async (url: string) => {
    if (url.includes("open-file?")) return Response.json({ path, type, revision: saved });
    return Response.json({ fileRevision: preview, sheets: [], sheet: null, slides: [] });
  });
  let bound!: ReturnType<typeof useOpenFile>;
  function Slides({ refresh }: { refresh: string }) {
    useSlideDeck("a", path, refresh, 0);
    return null;
  }
  function Probe({ refresh }: { refresh: string }) {
    bound = useOpenFile("a", path, false);
    return <ViewerAdopted.Provider value={bound.adopt}>
      {type === "pptx" ? <Slides refresh={refresh} /> : <SpreadsheetPreview threadId="a" path={path} refreshKey={refresh} />}
    </ViewerAdopted.Provider>;
  }
  const root = createRoot(document.createElement("div"));
  await act(async () => root.render(<Probe refresh="first" />));
  expect(bound.file).toBeUndefined();
  expect(bound.problem).toMatch(/stale/);
  preview = saved;
  await act(async () => root.render(<Probe refresh="next" />));
  expect(bound.file).toEqual({ path, type, revision: saved });
  act(() => root.unmount());
});

it("keeps the source digest of a Word preview in a detached Files tab", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const path = "/review.docx";
  const file = { path, type: "docx", revision: "b".repeat(64) };
  const fetch = vi.fn(async () => Response.json(file));
  vi.stubGlobal("fetch", fetch);
  let bound!: ReturnType<typeof useOpenFile>;
  function Probe() {
    bound = useOpenFile("a", undefined, true);
    return null;
  }
  const root = createRoot(document.createElement("div"));
  await act(async () => root.render(<Probe />));
  await act(async () => bound.preview("a", path));
  expect(fetch).not.toHaveBeenCalled();
  const tab = { type: "adopted", threadId: "a", path, inline: true } as const;
  await act(async () => bound.onPanelAction({ ...tab, fileRevision: "a".repeat(64) }));
  expect(bound.problem).toMatch(/stale/);
  expect(bound.file).toBeUndefined();
  await act(async () => bound.onPanelAction({ ...tab, fileRevision: file.revision }));
  expect(bound.file).toEqual(file);
  act(() => root.unmount());
});
