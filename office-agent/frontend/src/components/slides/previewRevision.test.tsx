// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { useOpenFile, ViewerAdopted } from "../../lib/useOpenFile";
import SpreadsheetPreview from "../SpreadsheetPreview";
import { useSlideDeck } from "./useSlideDeck";

afterEach(() => vi.unstubAllGlobals());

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
