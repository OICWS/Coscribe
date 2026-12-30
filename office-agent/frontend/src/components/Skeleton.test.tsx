// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConversationConnection } from "./ConversationConnection";
import type { LogItem } from "../state/reducer";
import { ListSkeleton } from "./Skeleton";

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

Element.prototype.scrollIntoView ??= () => {};

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const visibleText = () => {
  const copy = container.cloneNode(true) as HTMLElement;
  copy.querySelectorAll(".sr-only").forEach((el) => el.remove());
  return copy.textContent ?? "";
};

describe("ConversationConnection", () => {
  it("draws nothing visible during an ordinary wait, so a switch doesn't flash a bar", () => {
    act(() => root.render(<ConversationConnection ready={false} status="connecting" attempt={0} onRetry={() => {}} />));
    expect(visibleText()).toBe("");
    // Screen readers and the e2e helpers still hear that the history is on its way.
    expect(container.querySelector('.sr-only[role="status"]')?.textContent).toBe("Loading conversation…");
  });

  it("offers a retry once a wait that never failed has gone on too long", () => {
    const onRetry = vi.fn();
    act(() => root.render(<ConversationConnection ready={false} status="connecting" attempt={0} onRetry={onRetry} />));
    act(() => vi.advanceTimersByTime(5000));
    expect(visibleText()).toBe("Still loading this conversation. It appears here by itself.");
    act(() => vi.advanceTimersByTime(55_000));
    expect(visibleText()).toContain("Retry conversation");
    act(() => container.querySelector("button")?.click());
    expect(onRetry).toHaveBeenCalled();
  });

  it("offers a retry at once while reconnecting", () => {
    act(() => root.render(<ConversationConnection ready={false} status="reconnecting" attempt={1} onRetry={() => {}} />));
    expect(visibleText()).toContain("The conversation hasn’t loaded.");
  });
});

describe("Skeleton", () => {
  it("keeps its place empty for a fast load, then draws its shapes", () => {
    act(() => root.render(<ListSkeleton label="Loading sessions" rows={3} />));
    const status = container.querySelector('[role="status"]');
    expect(status?.getAttribute("aria-label")).toBe("Loading sessions");
    expect(status?.children).toHaveLength(0);
    act(() => vi.advanceTimersByTime(200));
    expect(status?.children).toHaveLength(3);
  });
});

describe("ChatLog", () => {
  it("shows the conversation's skeleton only while its history is on the way", async () => {
    const { ChatLog } = await import("./ChatLog");
    const render = (loading: boolean, items: LogItem[] = []) => act(() => root.render(
      <ChatLog
        items={items} olderItems={[]} olderStatus="none" loading={loading}
        onApprove={vi.fn()} onLoadOlder={vi.fn()} onPptxShapePicked={vi.fn()}
        onReviewTaskDraft={vi.fn()} onDismissTaskDraft={vi.fn()}
      />,
    ));
    render(true);
    expect(container.querySelector('[data-testid="conversation-skeleton"]')).not.toBeNull();
    expect(container.querySelector('[data-testid="chat-log"]')).toBeNull();
    render(false);
    expect(container.querySelector('[data-testid="conversation-skeleton"]')).toBeNull();
    expect(container.querySelector('[data-testid="chat-log"]')).not.toBeNull();

    // A running turn's row can come before the history: its place above shows the rest is on its way.
    const running: LogItem = { id: "t1", kind: "tool", toolName: "BuildPresentation", arguments: { path: "deck.pptx" } };
    render(true, [running]);
    act(() => vi.advanceTimersByTime(200));
    expect(container.querySelector('[data-testid="history-skeleton"]')?.childElementCount).toBe(1);
    render(false, [{ id: "u1", kind: "user", text: "Make a deck", turnIndex: 0 }, running]);
    expect(container.querySelector('[data-testid="history-skeleton"]')).toBeNull();
  });
});
