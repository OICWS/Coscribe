// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { useOpenFile, ViewerAdopted, useViewerContent } from "../../lib/useOpenFile";
import * as workspace from "../../lib/workspaceFiles";
import { FilesPanel } from "./FilesPanel";

vi.mock("../dock", async () => ({ ...await import("../dock/TabContextMenu"), PinIcon: () => null, useDockPanel: () => ({ tabbed: true, hidden: false }) }));
const revisions: Record<string, string> = { "a.pdf": "aabb", "b.docx": "bbb" };
vi.mock("./WordPreview", () => ({
  default: function WordPreview({ threadId, path }: { threadId: string; path: string }) {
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

it("selects the loaded PDF revision on frame focus and rejects a stale preview on re-selection", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  HTMLElement.prototype.scrollIntoView = vi.fn();
  let finish!: (response: Response) => void;
  const pending = new Promise<Response>(resolve => { finish = resolve; });
  vi.stubGlobal("crypto", { subtle: { digest: async () => new Uint8Array([0xaa, 0xbb]).buffer } });
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL() { return "about:blank"; }
    static revokeObjectURL() {}
  });
  const disk = { ...revisions };
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url.endsWith("/raw/a.pdf")) return pending.then(response => response.clone());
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
  document.body.append(host);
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
    expect(host.querySelector("iframe")).toBeNull();
    await act(async () => finish(new Response("pdf")));
    const pdf = host.querySelector("iframe")!;
    expect(opened.file).toMatchObject({ path: "b.docx", revision: "bbb" });
    await act(async () => { pdf.contentWindow!.dispatchEvent(new Event("focus")); });
    expect(opened.problem).toBeUndefined();
    expect(opened.file).toMatchObject({ path: "a.pdf", revision: "aabb" });
    await click("Select b.docx");
    expect(opened.file).toMatchObject({ path: "b.docx", revision: "bbb" });
    expect(host.querySelector("iframe")).toBe(pdf);
    disk["a.pdf"] = "ccc";
    await click("Select a.pdf");
    expect(opened.file).toBeUndefined();
    expect(opened.problem).toMatch(/stale/);
  } finally {
    act(() => root.unmount());
    host.remove();
  }
});
