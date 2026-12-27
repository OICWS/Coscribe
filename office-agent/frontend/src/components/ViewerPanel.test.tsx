// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { setLocale } from "../lib/i18n";
import { PANEL_TITLES } from "../lib/dockLayout";

vi.mock("./SpreadsheetPreview", () => ({
  default: ({ refreshKey }: { refreshKey: string }) => <span data-testid="sheet-preview">{refreshKey}</span>,
}));
vi.mock("./files", async (importOriginal) => ({
  ...await importOriginal<typeof import("./files")>(),
  loadWordPreview: async () => ({ default: () => null }),
}));

window.matchMedia ??= (query) => ({
  matches: false,
  media: query,
  onchange: null,
  addListener() {},
  removeListener() {},
  addEventListener() {},
  removeEventListener() {},
  dispatchEvent: () => true,
});

const { PanelDock } = await import("./dock");
const { ViewerPanel } = await import("./ViewerPanel");

it.each(["xlsx", "docx"])("gives the %s viewer the same expand and close controls as Slides", async (extension) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    disconnect() {}
  });
  vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 404 })));
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(1400);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(800);

  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  const onClose = vi.fn();
  const show = (path: string) => act(async () => root.render(
    <PanelDock key={path} visible={["viewer"]} titles={PANEL_TITLES} leftInset={0}
      chat={<span data-testid="chat" />} onClose={onClose}
      render={() => <ViewerPanel path={path} threadId="chat" refreshKey="0" />}
    />,
  ));
  const button = (label: string, from: ParentNode = container) =>
    from.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`);

  try {
    await show("slides.pptx");
    const expand = button("Expand Viewer")?.getAttribute("aria-label");
    const close = button("Close Viewer")?.getAttribute("aria-label");
    expect(expand).toBe("Expand Viewer");
    expect(close).toBe("Close Viewer");

    const path = `office.${extension}`;
    await show(path);
    const header = container.querySelector(`[title="${path}"]`)!.parentElement!;
    expect(header.hasAttribute("data-dock-header")).toBe(true);
    // What can be done to the file is in the menu under its name, as in Slides; no separate link.
    expect(header.textContent).not.toContain("Open in");
    const name = header.querySelector<HTMLButtonElement>('button[aria-haspopup="menu"]')!;
    // The panel shows what kind of file it is, so its title has no extension.
    expect(name.textContent).toBe("office");
    vi.spyOn(name, "getBoundingClientRect").mockReturnValue(new DOMRect(300, 10, 80, 24));
    await act(async () => name.click());
    // The menu starts under the name's left edge, wide enough for its entries under a short name.
    const menu = document.querySelector<HTMLElement>('[role="menu"]')!;
    expect(menu.style.left).toBe("300px");
    expect(parseFloat(menu.style.width)).toBeGreaterThan(80);
    const items = [...document.querySelectorAll('[role="menu"] [role="menuitem"]')].map((item) => item.textContent);
    expect(items).toEqual([`Open in ${extension === "xlsx" ? "Excel" : "Word"}`, "Show in folder"]);
    const expandButton = button(expand!, header);
    const closeButton = button(close!, header);
    expect(expandButton).not.toBeNull();
    expect(closeButton).not.toBeNull();

    act(() => expandButton!.click());
    expect(button("Restore Viewer", header)).not.toBeNull();
    expect(container.querySelector('[data-testid="chat"]')?.parentElement?.hidden).toBe(true);

    act(() => closeButton!.click());
    expect(onClose).toHaveBeenCalledExactlyOnceWith("viewer");
  } finally {
    act(() => root.unmount());
    container.remove();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    localStorage.removeItem("coscribe.panelLayout");
  }
});

it.each([
  ["WriteCells", "sheet.xlsx", "Sheet!C2 formula"],
  ["InsertDocumentText", "memo.docx", "body paragraph 3"],
])("renders the %s receipt in the open viewer and drops it after refusal", async (toolName, path, field) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div");
  const root = createRoot(host);
  const show = (result: unknown, isError = false, refreshKey = "revision-a") => act(async () => root.render(
    <ViewerPanel path={path} threadId="chat" refreshKey={refreshKey}
      items={[{ toolName, arguments: { path }, result, isError }]} />,
  ));
  try {
    const scope = "Last save · later file changes not checked";
    const save = { path, receipt: { requested: [field], allowed_consequences: [], collateral: [] } };
    await show(undefined);
    expect(host.textContent).not.toContain(scope);
    await show(save);
    expect(host.textContent).toContain(scope);
    expect(host.textContent).toContain(`Saved · ${field}`);
    if (path.endsWith(".xlsx")) {
      const preview = () => host.querySelector('[data-testid="sheet-preview"]')?.textContent;
      expect(preview()).toBe("revision-a");
      await show(save, false, "revision-b");
      expect(preview()).toBe("revision-b");
      expect(host.textContent).toContain(scope);
      expect(host.textContent).toContain(`Saved · ${field}`);
      await show({ path, receipt: { requested: [field], new_errors: ["Sheet!B1 #DIV/0!"] } });
      expect(host.textContent).toContain(`Saved · ${field}`);
      expect(host.textContent).toContain("New formula error · Sheet!B1 #DIV/0!");
      expect(host.textContent).not.toContain("Save refused");
    }
    await show({ path, receipt: { requested: [field], unverified: ["Fonts"] } });
    expect(host.textContent).toContain("Not verified · Fonts");
    await show("Version changed", true);
    expect(host.textContent).toContain("Save refused");
    expect(host.textContent).not.toContain("Saved ·");
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});

it("shows only the published copy's losses in the viewer and clears the warnings on refusal", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div");
  const root = createRoot(host);
  const original = "Trend.xlsx";
  const copy = "Trend (coscribe).xlsx";
  const receipt = {
    requested: ["sheet May"], collateral: ["extension May!trend"],
    output_sha256: "a".repeat(64), source_sha256: "b".repeat(64),
  };
  const result = { path: copy, saved_as_copy: true, lost_in_copy: ["Sparkline Group"], receipt };
  const item = { toolName: "EditSpreadsheet", arguments: { path: original }, result };
  const show = (path: string, failed = false) => act(async () => root.render(
    <ViewerPanel path={path} threadId="chat" refreshKey="same" items={[{ ...item, isError: failed }]} />,
  ));
  const title = () => host.querySelector('[role="status"]')?.getAttribute("title");
  try {
    await show(original);
    expect(title()).toBeUndefined();
    await show(copy);
    expect(title()).toBe("Saved a copy · sheet May · Missing from copy · Sparkline Group");
    setLocale("zh-CN");
    await show(copy);
    expect(title()).toBe("已另存副本 · sheet May · 副本未保留 · Sparkline Group");
    await show(copy, true);
    expect(title()).toBe("保存被拒绝");
    expect(host.textContent).not.toContain("Sparkline Group");
  } finally {
    setLocale("en");
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});

it("updates and clears the detached viewer receipt without keeping a previous thread's warnings", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const { PanelWindow } = await import("./dock");
  let receive!: (state: unknown) => void;
  const stop = vi.fn();
  vi.stubGlobal("coscribeDesktop", { onPanelWindowState: (cb: typeof receive) => { receive = cb; return stop; } });
  const host = document.createElement("div");
  const root = createRoot(host);
  const show = (threadId: string, path: string | null, receipt: unknown) => act(async () =>
    receive({ panel: "viewer", threadId, path, refreshKey: "same", receipt }));
  const status = () => host.querySelector('[role="status"]')?.getAttribute("title");
  const copy = { copy: true, requested: ["cell Data!A1"], errors: ["Data!B1 #DIV/0!"], unverified: ["Layout"], lost: ["Validation"], related: ["Note"] };
  try {
    await act(async () => root.render(<PanelWindow panel="viewer" />));
    await show("one", "Rates.xlsx", copy);
    expect(status()).toBe("Saved a copy · cell Data!A1 · New formula error · Data!B1 #DIV/0! · Not verified · Layout · Missing from copy · Validation · Note");
    setLocale("zh-CN");
    await act(async () => root.render(<PanelWindow panel="viewer" />));
    expect(status()).toContain("已另存副本 · cell Data!A1 · 新的公式错误 · Data!B1 #DIV/0! · 未验证 · Layout · 副本未保留 · Validation");
    await show("one", "Rates.xlsx", "saveRefused");
    expect(status()).toBe("保存被拒绝");
    await show("two", "Rates.xlsx", null);
    expect(status()).toBeUndefined();
    await show("two", "Report.docx", { ...copy, copy: false, requested: ["paragraph 2"], errors: [], lost: [] });
    expect(status()).toBe("已保存 · paragraph 2 · 未验证 · Layout · Note");
    await show("two", null, null);
    expect(status()).toBeUndefined();
  } finally {
    setLocale("en");
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
  expect(stop).toHaveBeenCalledTimes(1);
});

it("relays receipt changes on a stable revision while keeping task state and cleaning up both listeners", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const { usePanelWindows } = await import("../lib/panelWindows");
  const { deliveryEvidence } = await import("../lib/taskDeliverables");
  const stopAction = vi.fn(), stopClosed = vi.fn(), onAction = vi.fn(), onClosed = vi.fn();
  const send = vi.fn();
  let action!: (payload: unknown) => void;
  let close!: (payload: unknown) => void;
  vi.stubGlobal("coscribeDesktop", {
    openPanelWindow: vi.fn(), listPanelWindows: async () => ["viewer", "task", "memory", "unknown"],
    onPanelWindowAction: (cb: typeof action) => { action = cb; return stopAction; },
    onPanelWindowClosed: (cb: typeof close) => { close = cb; return stopClosed; },
    sendPanelWindowState: send,
  });
  const root = createRoot(document.createElement("div"));
  const threadId = "active";
  function Host({ refused }: { refused: boolean }) {
    usePanelWindows({ titles: PANEL_TITLES, threadId, onAction, onClosed, states: {
      viewer: { panel: "viewer", threadId, path: "Review.xlsx", refreshKey: "same", receipt: refused ? "saveRefused" : null },
      task: { panel: "task", threadId, title: "Review", task: null, run: null, workflowSteps: null, refreshSignal: "a", delivery: deliveryEvidence([]), busy: true, canSaveAsWorkflow: true },
      browser: { panel: "browser", threadId },
      background: { panel: "background", threadId, refreshKey: 1, focusTaskId: null },
      plan: { panel: "plan", threadId, tasks: [], plan: null, planId: null, busy: true, comments: [], review: null },
      files: { panel: "files", threadId, refreshKey: "same" },
      side: { panel: "side", threadId },
    } });
    return null;
  }
  const show = (refused: boolean) => act(async () => root.render(<Host refused={refused} />));
  try {
    await show(false);
    expect(send).toHaveBeenCalledTimes(2);
    expect(send).toHaveBeenCalledWith("task", expect.objectContaining({ title: "Review", busy: true, delivery: deliveryEvidence([]) }));
    await show(true);
    expect(send).toHaveBeenLastCalledWith("viewer", expect.objectContaining({ receipt: "saveRefused" }));
    await show(false);
    expect(send).toHaveBeenLastCalledWith("viewer", expect.objectContaining({ receipt: null }));
    action({ panel: "task", action: { type: "saveAsWorkflow" } });
    expect(onAction).toHaveBeenCalledWith({ type: "saveAsWorkflow" });
    act(() => close({ panel: "viewer", dock: true }));
    expect(onClosed).toHaveBeenCalledWith("viewer", true);
    await show(true);
    expect(send).toHaveBeenCalledTimes(4);
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
  expect(stopAction).toHaveBeenCalledTimes(1);
  expect(stopClosed).toHaveBeenCalledTimes(1);
});
