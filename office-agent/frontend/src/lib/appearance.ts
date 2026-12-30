/** Settings > General > Appearance: theme, interface font, motion and conversation view. Applied
 * as attributes on <html> (index.css keys its tokens off them) and saved
 * to the server's .env, since the desktop app serves this page from a new
 * port each launch and browser storage doesn't survive that. A copy in
 * localStorage only spares the first frame a wrong theme. */

import { useSyncExternalStore } from "react";
import { setLocale, type UiLanguage } from "./i18n";
import { setThemeSource, setUiLanguage } from "./electron";
import { getConfig, updateConfig } from "./rest";

export type ThemeChoice = "system" | "light" | "dark";
export type InterfaceFontChoice = "inter" | "default" | "system";
export type MotionChoice = "system" | "reduced";
/** Simple draws a turn as its reply and, while it runs, one status line (simpleView.ts). */
type ConversationViewChoice = "detailed" | "simple";

export interface Appearance {
  uiLanguage: UiLanguage;
  theme: ThemeChoice;
  panelLayout: "flexible" | "tabbed";
  interfaceFont: InterfaceFontChoice;
  motion: MotionChoice;
  conversationView: ConversationViewChoice;
}

const OPTIONS: { [K in keyof Appearance]: readonly Appearance[K][] } = {
  uiLanguage: ["en", "zh-CN"],
  theme: ["system", "light", "dark"],
  panelLayout: ["flexible", "tabbed"],
  interfaceFont: ["inter", "default", "system"],
  motion: ["system", "reduced"],
  conversationView: ["detailed", "simple"],
};

const CONFIG_KEYS: { [K in keyof Appearance]: string } = {
  uiLanguage: "COSCRIBE_UI_LANGUAGE",
  theme: "COSCRIBE_THEME",
  panelLayout: "COSCRIBE_PANEL_LAYOUT",
  interfaceFont: "COSCRIBE_INTERFACE_FONT",
  motion: "COSCRIBE_MOTION",
  conversationView: "COSCRIBE_CONVERSATION_VIEW",
};

const DEFAULTS: Appearance = { uiLanguage: "en", theme: "system", panelLayout: "flexible", interfaceFont: "inter", motion: "system", conversationView: "detailed" };
const HINT_KEY = "coscribe-appearance";

function valid(raw: Partial<Record<keyof Appearance, unknown>>): Partial<Appearance> {
  const out: Partial<Appearance> = {};
  for (const key of Object.keys(OPTIONS) as (keyof Appearance)[]) {
    const value = key === "interfaceFont" && raw[key] === "segoe-ui" ? "system" : raw[key];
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
    // Other windows read the hint as a change notification. Only publish committed choices.
    localStorage.setItem(HINT_KEY, JSON.stringify({ ...current, uiLanguage: savedLanguage }));
  } catch {
    // Only a first-paint nicety.
  }
}

let current: Appearance = readHint();
let savedLanguage = current.uiLanguage;
let languageRevision = 0;
let languageWrite = Promise.resolve();
const listeners = new Set<() => void>();
const darkQuery = window.matchMedia("(prefers-color-scheme: dark)");
const reduceQuery = window.matchMedia("(prefers-reduced-motion: reduce)");

function apply(): void {
  const root = document.documentElement;
  root.lang = current.uiLanguage;
  setLocale(current.uiLanguage);
  root.dataset.theme = current.theme === "system" ? (darkQuery.matches ? "dark" : "light") : current.theme;
  root.dataset.motion = current.motion === "reduced" || reduceQuery.matches ? "reduced" : "full";
  const preferredLocale = new Intl.Locale(navigator.language).maximize();
  // Han glyphs are shared by several scripts. Prefer the Simplified Chinese forms for
  // either app language, unless the system specifies a different East Asian locale.
  const otherCjk = ["ja", "ko"].includes(preferredLocale.language) ||
    (preferredLocale.language === "zh" && preferredLocale.script === "Hant");
  root.toggleAttribute("data-simplified-chinese", current.uiLanguage === "zh-CN" || !otherCjk);
  root.dataset.interfaceFont = current.interfaceFont;
  // Native menus and dialogs follow along.
  setThemeSource(current.theme);
  for (const listener of listeners) listener();
}

/** Applies what's known now, follows the system while "system" is chosen,
 * then settles on the saved choice. Called once, before the first render. */
export function startAppearance(detached = false): void {
  apply();
  darkQuery.addEventListener("change", apply);
  reduceQuery.addEventListener("change", apply);
  // Detached panel windows share the hint but have their own React roots.
  window.addEventListener("storage", (event) => {
    if (event.key !== HINT_KEY) return;
    const { uiLanguage } = readHint();
    if (uiLanguage === current.uiLanguage) return;
    languageRevision++;
    savedLanguage = uiLanguage;
    current = { ...current, uiLanguage };
    apply();
  });
  const revision = languageRevision;
  getConfig()
    .then((config) => {
      const saved = config as unknown as Record<string, unknown>;
      const selected = current.uiLanguage;
      current = {
        ...DEFAULTS,
        ...valid({
          uiLanguage: config.COSCRIBE_UI_LANGUAGE,
          theme: saved[CONFIG_KEYS.theme],
          panelLayout: saved[CONFIG_KEYS.panelLayout],
          interfaceFont: saved[CONFIG_KEYS.interfaceFont],
          motion: saved[CONFIG_KEYS.motion],
          conversationView: saved[CONFIG_KEYS.conversationView],
        }),
      };
      // An early choice takes precedence over a delayed startup response.
      if (revision !== languageRevision) current.uiLanguage = selected;
      else {
        savedLanguage = current.uiLanguage;
        if (!detached) setUiLanguage(current.uiLanguage);
      }
      if (!detached) saveHint();
      apply();
    })
    .catch(() => {});
}

/** Takes effect at once, and is saved in the background. */
export async function setAppearance<K extends keyof Appearance>(key: K, value: Appearance[K]): Promise<void> {
  current = { ...current, [key]: value };
  saveHint();
  apply();
  if (key !== "uiLanguage") {
    await updateConfig({ [CONFIG_KEYS[key]]: value });
    return;
  }
  const lang = current.uiLanguage;
  setUiLanguage(lang);
  const revision = ++languageRevision;
  // Preserve click order even if a second selection arrives before the first POST completes.
  const write = languageWrite.then(async () => {
    const { rejected } = await updateConfig({ [CONFIG_KEYS.uiLanguage]: lang });
    if (rejected[CONFIG_KEYS.uiLanguage]) throw new Error(rejected[CONFIG_KEYS.uiLanguage]);
    savedLanguage = lang;
    saveHint();
  });
  languageWrite = write.catch(() => {
    if (revision !== languageRevision) return;
    current = { ...current, uiLanguage: savedLanguage };
    saveHint();
    apply();
    setUiLanguage(savedLanguage);
  });
  await write;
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
