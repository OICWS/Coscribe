import { createElement, Fragment, type ReactNode } from "react";
import common from "../locales/en/common.json";
import commonZh from "../locales/zh-CN/common.json";
import permissions from "../locales/en/permissions.json";
import permissionsZh from "../locales/zh-CN/permissions.json";
import settings from "../locales/en/settings.json";
import settingsZh from "../locales/zh-CN/settings.json";

const english = { ...common, ...settings, ...permissions };
const chinese = { ...commonZh, ...settingsZh, ...permissionsZh };

export type UiLanguage = "en" | "zh-CN";
export type MessageKey = keyof typeof english;
type Vars = Record<string, string | number>;
type Message = string | { one: string; other: string };

let locale: UiLanguage = "en";

// Keep the formatters off the render path of long lists.
function formatters(lang: UiLanguage) {
  return {
    plural: new Intl.PluralRules(lang),
    number: new Intl.NumberFormat(lang),
    relative: new Intl.RelativeTimeFormat(lang),
    narrow: new Intl.RelativeTimeFormat(lang, { style: "narrow" }),
  };
}

let intl = formatters(locale);

export function setLocale(lang: UiLanguage) {
  if (lang === locale) return;
  locale = lang;
  intl = formatters(lang);
}

export function formatNumber(value: number, options?: Intl.NumberFormatOptions) {
  return (options ? new Intl.NumberFormat(locale, options) : intl.number).format(value);
}

export function formatDate(value: Date, options: Intl.DateTimeFormatOptions) {
  if (Number.isNaN(value.getTime())) return "";
  return new Intl.DateTimeFormat(locale, options).format(value);
}

export function formatRelative(value: number, unit: Intl.RelativeTimeFormatUnit, style: "relative" | "narrow" = "relative") {
  return intl[style].format(value, unit);
}

type Catalog = Record<string, Message>;

function template(key: string, count: unknown, lang: UiLanguage, source: Catalog = english, translation: Partial<Catalog> = chinese): string {
  if (!Object.hasOwn(source, key)) {
    if (import.meta.env.DEV) console.warn(`Missing English translation: ${key}`);
    return key;
  }
  const translated = (lang === "en" ? source : translation)[key];
  const message = translated ?? source[key];
  if (typeof message === "string") return message;
  // An English fallback needs English plural rules even in a Chinese UI.
  const language = translated ? lang : "en";
  const rules = language === locale ? intl.plural : new Intl.PluralRules(language);
  return rules.select(Number(count)) === "one" ? message.one : message.other;
}

// Each area owns its keys. Loading a catalog does not capture the current language.
export function area<K extends string>(source: Record<K, Message>, translation: Partial<Record<NoInfer<K>, Message>>) {
  return (key: K, vars: Vars = {}, lang = locale): string =>
    template(key, vars.count, lang, source, translation).replace(/\{(\w+)\}/g, (token, name) =>
      Object.hasOwn(vars, name) ? String(vars[name]) : token);
}

export const t = area(english, chinese);

// Slots stay React nodes, so translated text can position a link without controlling its URL.
export function Trans({ id, values }: { id: MessageKey; values: Record<string, ReactNode> }) {
  return template(id, values.count, locale).split(/(\{\w+\})/).map((part, index) => {
    const name = part.slice(1, -1);
    return index % 2 && Object.hasOwn(values, name)
      ? createElement(Fragment, { key: index }, values[name]) : part;
  });
}
