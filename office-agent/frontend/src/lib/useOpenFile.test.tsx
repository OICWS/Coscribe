// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { chatReducer, historyToItems, initialChatState } from "../state/reducer";
import { useOpenFile } from "./useOpenFile";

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
  await act(async () => selection.preview("a", null));
  expect(selection.file?.type).toBe("xlsx");
  await act(async () => root.render(<Probe thread="a" />));
  expect(selection.file).toBeUndefined();
  expect(selection.problem).toBeUndefined();
  await act(async () => root.render(<Probe thread="b" />));
  await act(async () => selection.preview("a", pdf.path));
  expect(selection.file).toBeUndefined();
  expect(fetch).toHaveBeenCalledTimes(2);
  act(() => root.unmount());
});
