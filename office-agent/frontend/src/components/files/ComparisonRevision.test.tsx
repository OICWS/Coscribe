// @vitest-environment jsdom
import { act, useState } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { useOpenFile, ViewerAdopted, useViewerContent } from "../../lib/useOpenFile";
import * as workspace from "../../lib/workspaceFiles";
import { FilesPanel } from "./FilesPanel";
import { useConversationPanels } from "../dock/conversationPanels";
import type { DockActions } from "../dock/DockControls";
import type { PanelId } from "../../lib/dockLayout";
import { useToolbar } from "../../lib/toolbarItems";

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

it("restores the adopted file context when revisiting retained Files and Viewer tabs", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  HTMLElement.prototype.scrollIntoView = vi.fn();
  window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
  const { SidePanelTabs } = await import("../dock/SidePanelTabs");
  const { ViewerPanel } = await import("../ViewerPanel");
  await import("./WordPreview");
  vi.stubGlobal("crypto", { subtle: { digest: async () => new Uint8Array([0xaa, 0xbb]).buffer } });
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL() { return "about:blank"; }
    static revokeObjectURL() {}
  });
  const disk = { ...revisions };
  const fetch = vi.fn(async (url: string) => {
    if (url.endsWith("/raw/a.pdf")) return new Response("synthetic pdf bytes");
    const path = new URL(url, "http://localhost").searchParams.get("path")!;
    return Response.json({ path, revision: disk[path] });
  });
  vi.stubGlobal("fetch", fetch);
  vi.spyOn(workspace, "getRoots").mockResolvedValue([{ name: "Workspace", path: "/work" }]);
  vi.spyOn(workspace, "listFolder").mockResolvedValue({
    entries: Object.keys(revisions).map(name => ({ name, dir: false, size: 64 })), truncated: false,
  });

  let opened!: ReturnType<typeof useOpenFile>;
  function Probe() {
    const { openPanels, setPanelOpen, sidePanel } = useConversationPanels("thread", true);
    const [path, setPath] = useState<string>();
    const viewer = openPanels.includes("viewer") ? path : undefined;
    opened = useOpenFile("thread", viewer, openPanels.includes("files"));
    const toolbar = useToolbar(() => {});
    const select = (id: PanelId) => {
      if (id === "viewer" || id === "files") opened.selectPanel(id);
      setPanelOpen(id, true);
    };
    const tabs = sidePanel(openPanels, select, 0, 0, toolbar);
    const actions: DockActions = { filled: null, panelCount: openPanels.length, edgeOf: () => null, move: () => {}, fill: () => {}, arrange: () => {}, close: id => setPanelOpen(id, false), setMenuOpen: () => {} };
    const view = (file: string) => { setPath(file); setPanelOpen("viewer", true); return true; };
    return <>
      <button onClick={() => select("files")}>Open Files</button>
      <button onClick={() => view("b.docx")}>Open Word document</button>
      <button onClick={() => select("side")}>Open Side chat</button>
      <SidePanelTabs tabs={tabs} actions={actions} />
      {openPanels.includes("files") && <section hidden={tabs.active !== "files"}>
        <ViewerAdopted.Provider value={opened.renewPreview}>
          <FilesPanel threadId="thread" refreshKey="1" onView={view} onPreview={opened.preview} />
        </ViewerAdopted.Provider>
      </section>}
      {viewer && <section hidden={tabs.active !== "viewer"}>
        <ViewerAdopted.Provider value={opened.adopt}>
          <ViewerPanel threadId="thread" path={viewer} refreshKey="1" />
        </ViewerAdopted.Provider>
      </section>}
    </>;
  }
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  const click = async (selector: string) => act(async () => host.querySelector<HTMLButtonElement>(selector)!.click());
  const clickText = async (text: string) => act(async () => [...host.querySelectorAll("button")].find(button => button.textContent === text)!.click());
  try {
    await act(async () => root.render(<Probe />));
    await clickText("Open Files");
    await act(async () => host.querySelector('button[title="a.pdf"]')!.dispatchEvent(new MouseEvent("dblclick", { bubbles: true })));
    expect(opened.file).toMatchObject({ path: "a.pdf", revision: "aabb" });
    const pdf = host.querySelector('iframe[title="a.pdf"]');
    expect(pdf).not.toBeNull();

    await clickText("Open Word document");
    await vi.waitFor(async () => {
      await act(async () => {});
      expect(opened.file).toMatchObject({ path: "b.docx", revision: "bbb" });
    });
    const word = host.querySelector('[data-preview="b.docx"]');
    expect(word).not.toBeNull();

    await click('button[role="tab"][aria-label="Files"]');
    expect(opened.problem).toBeUndefined();
    expect(opened.file).toMatchObject({ path: "a.pdf", revision: "aabb" });
    expect(host.querySelector('iframe[title="a.pdf"]')).toBe(pdf);
    await click('button[role="tab"][aria-label="Viewer"]');
    expect(opened.file).toMatchObject({ path: "b.docx", revision: "bbb" });
    expect(host.querySelector('[data-preview="b.docx"]')).toBe(word);
    await clickText("Open Side chat");
    expect(opened.file).toMatchObject({ path: "b.docx", revision: "bbb" });
    await click('button[role="tab"][aria-label="Files"]');
    expect(opened.file).toMatchObject({ path: "a.pdf", revision: "aabb" });

    await click('button[role="tab"][aria-label="Viewer"]');
    await click('button[aria-label="Close Viewer"]');
    expect(opened.file).toMatchObject({ path: "a.pdf", revision: "aabb" });
    expect(host.querySelector('iframe[title="a.pdf"]')).toBe(pdf);
    await clickText("Open Word document");
    expect(opened.file).toMatchObject({ path: "b.docx", revision: "bbb" });

    // Returning to the retained preview must not adopt bytes it never displayed.
    await click('button[role="tab"][aria-label="Viewer"]');
    disk["a.pdf"] = "changed-on-disk";
    await click('button[role="tab"][aria-label="Files"]');
    expect(opened.file).toBeUndefined();
    expect(opened.problem).toMatch(/stale/);
    expect(host.querySelector('iframe[title="a.pdf"]')).toBe(pdf);
    await click('button[aria-label="Close Files"]');
    expect(opened.file).toMatchObject({ path: "b.docx", revision: "bbb" });
    await click('button[aria-label="Close Viewer"]');
    expect(opened.file).toBeUndefined();
    expect(opened.problem).toBeUndefined();
  } finally {
    act(() => root.unmount());
    host.remove();
  }
});
