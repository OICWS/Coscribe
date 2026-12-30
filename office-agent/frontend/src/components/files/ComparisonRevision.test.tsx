// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { useOpenFile, ViewerAdopted, useViewerContent } from "../../lib/useOpenFile";
import * as workspace from "../../lib/workspaceFiles";
import { FilesPanel } from "./FilesPanel";

vi.mock("../dock", async () => ({ ...await import("../dock/TabContextMenu"), PinIcon: () => null, useDockPanel: () => ({ tabbed: true, hidden: false }) }));
const revisions: Record<string, string> = { "a.pdf": "aaa", "b.docx": "bbb" };
vi.mock("./FilePreview", () => ({
  FilePreview({ threadId, path }: { threadId: string; path: string }) {
    useViewerContent(threadId, path, revisions[path], revisions[path]);
    return <span data-preview={path} />;
  },
}));

const scrollIntoView = HTMLElement.prototype.scrollIntoView;
afterEach(() => {
  HTMLElement.prototype.scrollIntoView = scrollIntoView;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("restores the selected comparison revision without reloading either preview", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  HTMLElement.prototype.scrollIntoView = vi.fn();
  const disk = { ...revisions };
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const path = new URL(url, "http://localhost").searchParams.get("path")!;
    return Response.json({ path, revision: disk[path] });
  }));
  vi.spyOn(workspace, "getRoots").mockResolvedValue([{ name: "Workspace", path: "/work" }]);
  vi.spyOn(workspace, "listFolder").mockResolvedValue({
    entries: Object.keys(revisions).map(name => ({ name, dir: false, size: 64 })), truncated: false,
  });
  let opened!: ReturnType<typeof useOpenFile>;
  function Probe() {
    opened = useOpenFile("thread", undefined, true);
    return <ViewerAdopted.Provider value={opened.renewPreview}>
      <FilesPanel threadId="thread" refreshKey="1" onView={() => false} onPreview={opened.preview} />
    </ViewerAdopted.Provider>;
  }
  const host = document.createElement("div");
  const root = createRoot(host);
  const click = async (label: string) => act(async () => {
    host.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`)!.click();
  });
  try {
    await act(async () => root.render(<Probe />));
    for (const name of Object.keys(revisions)) {
      await act(async () => {
        host.querySelector(`button[title="${name}"]`)!.dispatchEvent(new MouseEvent("dblclick", { bubbles: true }));
      });
    }
    await click("Compare files");
    const pdf = host.querySelector('[data-preview="a.pdf"]');
    expect(pdf).not.toBeNull();
    for (const path of Object.keys(revisions)) {
      await click("Select " + path);
      expect(opened.problem).toBeUndefined();
      expect(opened.file).toMatchObject({ path, revision: revisions[path] });
    }
    expect(host.querySelector('[data-preview="a.pdf"]')).toBe(pdf);
    disk["a.pdf"] = "ccc";
    await click("Select a.pdf");
    expect(opened.file).toBeUndefined();
    expect(opened.problem).toMatch(/stale/);
  } finally {
    act(() => root.unmount());
  }
});
