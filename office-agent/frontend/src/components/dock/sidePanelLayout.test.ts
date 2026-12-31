import { describe, expect, it } from "vitest";
import { changePanel, moveTab } from "./conversationPanels";
import { sidePanelLayout } from "./sidePanelLayout";

describe("tabbed panels", () => {
  const area = { x: 272, y: 0, w: 1008, h: 720 };
  const empty = { order: [], recent: [], collapsed: false, picker: false };

  it("keeps tab order independent of selection and falls back to the most recent open tab", () => {
    const first = changePanel(empty, "browser", true);
    const both = changePanel(first, "task", true);
    const selected = changePanel(both, "browser", true);
    expect(selected.order).toEqual(["browser", "task"]);
    expect(selected.recent).toEqual(["browser", "task"]);
    const closed = changePanel(selected, "browser", false);
    expect(closed.recent).toEqual(["task"]);
    expect(closed.order).toEqual(["task"]);
  });

  it("leaves a collapsed panel and its selection alone when automation opens the browser", () => {
    const hidden = changePanel({ ...changePanel(empty, "files", true), collapsed: true }, "browser", true, false);
    expect(hidden).toMatchObject({ recent: ["files"], order: ["files", "browser"], collapsed: true });
    expect(changePanel(hidden, "browser", true)).toMatchObject({ recent: ["browser", "files"], collapsed: false });
  });

  it("moves only visible neighbours and keeps implicit selection and history intact", () => {
    const state = changePanel(changePanel(changePanel(empty, "task", true, false), "files", true, false), "side", true, false);
    const moved = moveTab(state, ["task", "side"], "side", -1);
    expect(moved.order).toEqual(["side", "files", "task"]);
    expect(moved.recent).toEqual(["task"]);
    expect(moveTab(moved, ["side", "task"], "side", -1)).toBe(moved);
    expect(moveTab(moved, ["side", "task"], "files", 1)).toBe(moved);
    const selected = changePanel(moved, "side", true);
    expect(moveTab(selected, ["side", "task"], "task", -1).recent).toEqual(["side", "task"]);
  });

  it("accounts for the rail, preserves chat space, and fills only the workspace", () => {
    expect(sidePanelLayout(area, 440, false).chat.w).toBe(552);
    expect(sidePanelLayout(area, 800, false).chat.w).toBe(320);
    const full = sidePanelLayout(area, 440, true);
    expect(full.panel).toEqual({ x: 280, y: 56, w: 992, h: 656 });
    expect(full.gutter).toBeNull();
  });

  it("overlays chat only when both minimum widths no longer fit", () => {
    expect(sidePanelLayout({ ...area, w: 616 }, 440, false).gutter).not.toBeNull();
    const narrow = sidePanelLayout({ ...area, w: 615 }, 440, false);
    expect(narrow.chat.w).toBe(615);
    expect(narrow.gutter).toBeNull();
    expect(sidePanelLayout({ ...area, w: 230 }, 440, false).panel.w).toBe(214);
  });
});

describe("tab group placement", () => {
  const area = { x: 260, y: 0, w: 1000, h: 720 };

  it.each(["left", "right", "top", "bottom"] as const)("reserves the chat and rail at %s", (edge) => {
    const { strip, gutter, chat, panel } = sidePanelLayout(area, 360, false, edge);
    expect(gutter).not.toBeNull();
    expect(strip.x).toBeGreaterThanOrEqual(area.x);
    expect(panel.y + panel.h).toBe(strip.y + strip.h);
    if (edge === "left") expect(strip.x + strip.w + 8).toBe(chat.x);
    if (edge === "right") expect(chat.x + chat.w + 8).toBe(strip.x);
    if (edge === "top") expect(strip.y + strip.h + 8).toBe(chat.y);
    if (edge === "bottom") expect(chat.y + chat.h + 8).toBe(strip.y);
    expect(sidePanelLayout(area, 360, true, edge).panel).toEqual(sidePanelLayout(area, 440, true).panel);
  });

  it("keeps the composer usable at maximum height and overlays on short screens", () => {
    expect(sidePanelLayout(area, 900, false, "bottom").chat.h).toBe(240);
    const short = { ...area, h: 340 };
    expect(sidePanelLayout(short, 360, false, "top")).toMatchObject({ chat: short, gutter: null });
  });
});
