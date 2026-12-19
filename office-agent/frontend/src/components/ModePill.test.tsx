// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { setLocale } from "../lib/i18n";
import * as rest from "../lib/rest";
import type { ConfigResponse } from "../types/settings";
import { ModePill } from "./ModePill";

afterEach(() => {
  setLocale("en");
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

it("explains the five modes in Chinese without changing their shortcuts or commands", async () => {
  setLocale("zh-CN");
  const menu = await openMenu("true", false);
  try {
    const choices = menu.items("menuitemradio");
    expect(choices).toHaveLength(5);
    expect(choices[0]).toMatch(/^帮我判断推荐.*拦截高风险操作/);
    expect(choices[1]).toMatch(/^每次询问.*命令/);
    expect(choices[2]).toMatch(/^自动接受编辑默认.*删除工作区文件/);
    expect(choices[3]).toMatch(/^先出方案.*确认方案/);
    expect(choices[4]).toMatch(/^完全访问权限.*工作区和沙盒限制/);
    await menu.press("5");
    expect(menu.sendRaw).toHaveBeenCalledWith("/bypass");
  } finally {
    menu.cleanup();
  }
});

it("opens the opt-in setting in Chinese without enabling Bypass", async () => {
  setLocale("zh-CN");
  const menu = await openMenu("false", true);
  try {
    expect(menu.items("menuitemradio")).toHaveLength(4);
    expect(menu.items("menuitem")).toEqual(["前往设置，允许使用完全访问权限"]);
    await menu.press("5");
    expect(menu.sendRaw).not.toHaveBeenCalled();
  } finally {
    menu.cleanup();
  }
});
