/** Appearance choices live in the server's .env, since the desktop app serves this page from a new
 * port each launch and browser storage doesn't survive that. A copy in
 * localStorage only spares the first frame a wrong theme. */

import { useSyncExternalStore } from "react";
import type { ConfigResponse } from "../types/settings";
import { setThemeSource } from "./electron";
import { getConfig, updateConfig } from "./rest";

export type ThemeChoice = "system" | "light" | "dark";
/** "default" is the saved value for an explicit Figtree choice. */
export type InterfaceFontChoice = "inter" | "default" | "system" | "dyslexic" | "simplified-chinese";
export type MotionChoice = "system" | "reduced";
/** Simple draws a turn as its reply and, while it runs, one status line (simpleView.ts). */
type ConversationViewChoice = "detailed" | "simple";

export interface Appearance {
  theme: ThemeChoice;
  interfaceFont: InterfaceFontChoice;
  motion: MotionChoice;
  conversationView: ConversationViewChoice;
  panelLayout: "flexible" | "tabbed";
}

const OPTIONS: { [K in keyof Appearance]: readonly Appearance[K][] } = {
  theme: ["system", "light", "dark"],
  interfaceFont: ["inter", "default", "system", "dyslexic", "simplified-chinese"],
  motion: ["system", "reduced"],
  conversationView: ["detailed", "simple"],
  panelLayout: ["flexible", "tabbed"],
};

const CONFIG_KEYS: { [K in keyof Appearance]: keyof ConfigResponse } = {
  theme: "COSCRIBE_THEME",
  interfaceFont: "COSCRIBE_INTERFACE_FONT",
  motion: "COSCRIBE_MOTION",
  conversationView: "COSCRIBE_CONVERSATION_VIEW",
  panelLayout: "COSCRIBE_PANEL_LAYOUT",
};

const DEFAULTS: Appearance = {
  theme: "system",
  interfaceFont: "inter",
  motion: "system",
  conversationView: "detailed",
  panelLayout: "flexible",
};
const HINT_KEY = "coscribe-appearance";

function valid(raw: Partial<Record<keyof Appearance, unknown>>): Partial<Appearance> {
  const out: Partial<Appearance> = {};
  for (const key of Object.keys(OPTIONS) as (keyof Appearance)[]) {
    const value = raw[key];
    if ((OPTIONS[key] as readonly unknown[]).includes(value)) (out as Record<string, unknown>)[key] = value;
  }
  return out;
}

function readHint(): Appearance {
  try {
    return { ...DEFAULTS, ...valid(JSON.parse(localStorage.getItem(HINT_KEY) ?? "{}")) };
  } catch {
    return { ...DEFAULTS };
  }
}

function saveHint(): void {
  try {
    localStorage.setItem(HINT_KEY, JSON.stringify(current));
  } catch {
    // Only a first-paint nicety.
  }
}

let current: Appearance = readHint();
const listeners = new Set<() => void>();
const darkQuery = window.matchMedia("(prefers-color-scheme: dark)");
const reduceQuery = window.matchMedia("(prefers-reduced-motion: reduce)");

function apply(): void {
  const root = document.documentElement;
  root.dataset.theme = current.theme === "system" ? (darkQuery.matches ? "dark" : "light") : current.theme;
  root.dataset.motion = current.motion === "reduced" || reduceQuery.matches ? "reduced" : "full";
  const preferredLocale = new Intl.Locale(navigator.language).maximize();
  const prefersSimplifiedChinese = preferredLocale.language === "zh" && preferredLocale.script === "Hans";
  root.dataset.interfaceFont = current.interfaceFont === "default" && prefersSimplifiedChinese
    ? "simplified-chinese" : current.interfaceFont;
  // Native menus and dialogs follow along.
  setThemeSource(current.theme);
  for (const listener of listeners) listener();
}

/** Applies what's known now, follows the system while "system" is chosen,
 * then settles on the saved choice. Called once, before the first render. */
export function startAppearance(): void {
  apply();
  darkQuery.addEventListener("change", apply);
  reduceQuery.addEventListener("change", apply);
  getConfig()
    .then((saved) => {
      current = {
        ...DEFAULTS,
        ...valid({
          theme: saved[CONFIG_KEYS.theme],
          interfaceFont: saved[CONFIG_KEYS.interfaceFont],
          motion: saved[CONFIG_KEYS.motion],
          conversationView: saved[CONFIG_KEYS.conversationView],
          panelLayout: saved[CONFIG_KEYS.panelLayout],
        }),
      };
      saveHint();
      apply();
    })
    .catch(() => {});
}

/** Takes effect at once, and is saved in the background. */
export async function setAppearance<K extends keyof Appearance>(key: K, value: Appearance[K]): Promise<void> {
  current = { ...current, [key]: value };
  saveHint();
  apply();
  await updateConfig({ [CONFIG_KEYS[key]]: value });
}

export function useAppearance(): Appearance {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => current,
  );
}
