// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import * as rest from "../lib/rest";
import type { ConfigResponse } from "../types/settings";
import { ModePill } from "./ModePill";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function openMenu(allowedInSettings: string | null, bypassAllowed: boolean) {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.spyOn(rest, "getConfig").mockResolvedValue({
    COSCRIBE_ALLOW_BYPASS_MODE: allowedInSettings,
    COSCRIBE_DEFAULT_PERMISSION_MODE: "accept-edits",
  } as ConfigResponse);
  const sendRaw = vi.fn();
  const openSettings = vi.fn();
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  await act(async () => root.render(
    <ModePill planMode={false} acceptEdits={false} autoMode={false} bypassMode={false}
      bypassAllowed={bypassAllowed} onOpenBypassSettings={openSettings} sendRaw={sendRaw} />,
  ));
  await act(async () => container.querySelector<HTMLButtonElement>('button[aria-haspopup="menu"]')!.click());
  const items = (role: string) =>
    [...container.querySelectorAll(`[role="${role}"]`)].map((item) => item.textContent ?? "");
  const press = (key: string) => act(() => {
    container.querySelector('[role="menu"]')!.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
  });
  const cleanup = () => { act(() => root.unmount()); container.remove(); };
  return { container, items, press, sendRaw, openSettings, cleanup };
}

it("never switches a conversation to Bypass while Settings has not allowed it", async () => {
  // A stale "allowed" from the last state message must not outrank what Settings stores now.
  const menu = await openMenu("false", true);
  try {
    expect(menu.items("menuitemradio")).toHaveLength(4);
    expect(menu.items("menuitemradio").join()).not.toContain("Bypass");
    expect(menu.items("menuitem")).toEqual(["Allow bypass permissions in Settings"]);
    await menu.press("5");
    expect(menu.sendRaw).not.toHaveBeenCalled();
    act(() => menu.container.querySelector<HTMLButtonElement>('[role="menuitem"]')!.click());
    expect(menu.openSettings).toHaveBeenCalledOnce();
    expect(menu.sendRaw).not.toHaveBeenCalled();
  } finally {
    menu.cleanup();
  }
});

it("offers Bypass as the fifth mode once Settings allows it, with no Settings row", async () => {
  const menu = await openMenu("true", false);
  try {
    const modes = menu.items("menuitemradio");
    expect(modes).toHaveLength(5);
    expect(modes[0]).toContain("Recommended");
    expect(modes[1]).toBe("ManualAsks before edits and most commands");
    expect(modes[2]).toContain("Default");
    expect(modes[4]).toContain("Bypass permissions");
    expect(menu.items("menuitem")).toEqual([]);
    await menu.press("5");
    expect(menu.sendRaw).toHaveBeenCalledWith("/bypass");
  } finally {
    menu.cleanup();
  }
});
