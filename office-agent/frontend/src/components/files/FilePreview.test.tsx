// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { FilePreview } from "./FilePreview";

afterEach(() => vi.unstubAllGlobals());

it.each([["sales.csv", ","], ["sales.tsv", "\t"]])("shows the later, wider records in %s without inventing heading names", async (path, separator) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const text = [["Sales", "Units"], ["North", "14", '"$1,450"'], ["South"]].map(fields => fields.join(separator)).join("\r\n");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(text)));
  const container = document.createElement("div");
  const root = createRoot(container);
  try {
    await act(async () => root.render(<FilePreview threadId="test" file={{ root: 0, path }} kind="csv"
      source={false} wrap={false} refreshKey="" fallback={null} />));
    const contents = (selector: string) => Array.from(container.querySelectorAll(selector), cell => cell.textContent);
    expect(contents("thead th")).toEqual(["Sales", "Units"]);
    expect(contents("tbody tr:first-child td")).toEqual(["North", "14", "$1,450"]);
    expect(contents("tbody tr:last-child td")).toEqual(["South", ""]);
  } finally {
    act(() => root.unmount());
  }
});

// Bug 370: only the server reads a Chinese system's CSV as the app does, so the panel asks it to.
it("asks for a table's text converted, and offers another program for bytes that are no text", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const fetched = vi.fn()
    .mockResolvedValueOnce(new Response("仓库,数量\r\n苏州,27", { headers: { "X-Decoded-From": "gb18030", "content-length": String(3 * 1024 * 1024) } }))
    .mockResolvedValueOnce(new Response("{}", { status: 415 }));
  vi.stubGlobal("fetch", fetched);
  const container = document.createElement("div");
  const root = createRoot(container);
  const show = (path: string) => act(async () => root.render(<FilePreview key={path} threadId="test" file={{ root: 0, path }} kind="csv"
    source={false} wrap={false} refreshKey="" fallback={<b>No preview</b>} />));
  try {
    await show("stock.csv");
    expect(fetched.mock.calls[0][0]).toBe("/api/threads/test/workspace/0/raw/stock.csv?decoded=true");
    // The converted text may pass the limit its file was under.
    expect(Array.from(container.querySelectorAll("tbody td"), (cell) => cell.textContent)).toEqual(["苏州", "27"]);
    await show("broken.csv");
    expect(container.textContent).toBe("No preview");
  } finally {
    act(() => root.unmount());
  }
});
