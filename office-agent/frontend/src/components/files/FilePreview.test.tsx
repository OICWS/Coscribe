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
