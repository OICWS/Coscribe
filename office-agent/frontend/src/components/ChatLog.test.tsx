// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import ReactMarkdown from "react-markdown";
import { expect, it, vi } from "vitest";
import type { LogItem } from "../state/reducer";

vi.mock("react-markdown", { spy: true });

it.each([5, 50])("keeps %i settled replies parsed across 64 streaming updates", async (count) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {} }));
  vi.stubGlobal("fetch", async () => ({ ok: true }));
  const container = document.createElement("div");
  const root = createRoot(container);
  const scroll = Object.getOwnPropertyDescriptor(Element.prototype, "scrollIntoView");
  Element.prototype.scrollIntoView = vi.fn();
  try {
    const { ChatLog } = await import("./ChatLog");
    const history: LogItem[] = [];
    for (let i = 0; i < count; i++) {
      history.push(
        { kind: "user", id: "q" + i, turnIndex: i, text: "Question" },
        { kind: "agent", id: "a" + i, text: "Answer " + i + " about report.xlsx", streaming: false },
      );
    }
    history.push({ kind: "user", id: "next", turnIndex: count, text: "Continue" });
    const render = (text: string, path = "old/report.xlsx") => {
      root.render(<ChatLog
        items={[
          { kind: "tool", id: "write", toolName: "WriteFile", arguments: { path }, result: "ok" },
          ...history,
          { kind: "agent", id: "live", text, streaming: true },
        ]}
        olderItems={[]} olderStatus="none" turnInFlight
        onApprove={vi.fn()} onLoadOlder={vi.fn()} onPptxShapePicked={vi.fn()}
        onReviewTaskDraft={vi.fn()} onDismissTaskDraft={vi.fn()}
      />);
    };
    const parser = vi.mocked(ReactMarkdown);
    parser.mockClear();
    await act(async () => render("Live"));
    await act(async () => { await vi.dynamicImportSettled(); });
    expect(parser.mock.calls.filter(([props]) => props.children?.startsWith("Answer"))).toHaveLength(count);
    parser.mockClear();
    const updates = Array.from({ length: 64 }, (_, i) => "Live " + (i + 1));
    for (const text of updates) await act(async () => render(text));
    expect(parser.mock.calls.map(([props]) => props.children)).toEqual(updates.map((text) => expect.stringContaining(text)));
    expect(container.textContent).toContain("Live 64");
    parser.mockClear();
    await act(async () => render("Live 64", "new/report.xlsx"));
    expect(parser.mock.calls.some(([props]) => props.children?.startsWith("Answer"))).toBe(true);
  } finally {
    await act(async () => root.unmount());
    if (scroll) Object.defineProperty(Element.prototype, "scrollIntoView", scroll);
    else Reflect.deleteProperty(Element.prototype, "scrollIntoView");
    vi.unstubAllGlobals();
  }
}, 30000);
