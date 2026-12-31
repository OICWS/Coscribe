// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale, type UiLanguage } from "../../lib/i18n";
import type { WorkspaceNotes } from "../../types/session";
import { FolderNotes } from "./FolderNotes";

const waiting: WorkspaceNotes = {
  notes: false, skills: [], skills_left_out: [], settings: true, connectors: [], variables: {}, trusted: false,
  rules: { deny: [], ask: [], allow: [] }, rules_changed: false, rules_ending: { deny: [], ask: [] },
  revision: "r1",
};
const onAccept = vi.fn(async (_revision: string) => true);
let host: HTMLDivElement;
let root: Root;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  setLocale("en");
  vi.unstubAllGlobals();
});

function show(locale: UiLanguage, notes: Partial<WorkspaceNotes>) {
  setLocale(locale);
  act(() => root.render(<FolderNotes notes={{ ...waiting, ...notes }} onAccept={onAccept} />));
}
const line = () => host.querySelector("p")!.textContent;
const button = () => host.querySelector("button")!.textContent;
const groups = () => Object.fromEntries([...host.querySelectorAll("dl > div")].map((group) => [
  group.querySelector("dt")!.textContent, [...group.querySelectorAll("dd span")].map((item) => item.textContent),
]));

it.each([
  ["en", { skills: ["Report"], trusted: true }, "Uses 1 skill and settings from .coscribe", "Not used: Minutes, Brief. This folder has more than 500 skill files"],
  ["en", { settings: false, trusted: true }, null, "Not used: Minutes, Brief."],
  ["en", { settings: false }, "This folder brings its own 2 skills", "Not used: Minutes, Brief."],
  ["zh-CN", { skills: ["Report"], trusted: true }, "使用 .coscribe 中的1 项技能和设置", "未启用：Minutes、Brief。这个文件夹的技能文件超过 500 个"],
  ["zh-CN", { settings: false }, "这个文件夹自带2 项技能", "未启用：Minutes、Brief。"],
] as const)("says which skills aren't used and why (%s, %j)", (locale, notes, first, reason) => {
  show(locale, { ...(notes as Partial<WorkspaceNotes>), skills_left_out: ["Minutes", "Brief"] });
  if (first) expect(line()).toBe(first);
  else expect(line()).toContain(reason);
  expect(host.textContent).toContain(reason);
});

it("says nothing about unused skills when there are none", () => {
  show("en", { trusted: true });
  expect(host.querySelectorAll("p")).toHaveLength(1);
});

const several = { notes: true, skills: ["Report", "Minutes"], connectors: ["crm"] };
it.each([
  ["en", {}, "This folder brings its own settings"],
  ["en", { notes: true, settings: false }, "This folder brings its own notes"],
  ["en", several, "This folder brings its own notes, 2 skills, settings and 1 connector"],
  ["en", { settings: false, rules_changed: true }, "This folder’s settings were removed"],
  ["en", { settings: false, rules_changed: true, notes: true }, "This folder brings its own notes"],
  ["en", { trusted: true }, "Uses settings from .coscribe"],
  ["zh-CN", {}, "这个文件夹自带设置"],
  ["zh-CN", { notes: true, settings: false }, "这个文件夹自带备注"],
  ["zh-CN", several, "这个文件夹自带备注、2 项技能、设置和1 个插件"],
  ["zh-CN", { settings: false, rules_changed: true }, "这个文件夹的设置已被移除"],
  ["zh-CN", { settings: false, rules_changed: true, notes: true }, "这个文件夹自带备注"],
  ["zh-CN", { trusted: true }, "使用 .coscribe 中的设置"],
] as const)("names what a folder brings in one sentence (%s, %j)", (locale, notes, text) => {
  show(locale, notes as Partial<WorkspaceNotes>);
  expect(line()).toBe(text);
});

it.each([
  ["en", "Use them", "they apply only once you say so"],
  ["zh-CN", "允许使用", "你同意后才会生效"],
] as const)("asks to use what a folder brings (%s)", (locale, action, text) => {
  show(locale, { rules: { deny: ["Write"], ask: [], allow: [] } });
  expect(button()).toBe(action);
  expect(host.textContent).toContain(text);
  expect(Object.values(groups())).toEqual([["Write"]]);
});

it.each([
  ["en", "Confirm", "Check them and confirm again.", {
    "Blocking rules that end when you confirm": ["Write"],
    "Ask-first rules that end when you confirm": ["Edit in reports/"],
    "Always asks first": ["Write"],
  }],
  ["zh-CN", "确认", "这个文件夹的规则已被改动或移除，请重新确认。", {
    "确认后失效的禁止规则": ["Write"],
    "确认后失效的询问规则": ["在 reports/ 中使用 Edit"],
    "始终先询问": ["Write"],
  }],
] as const)("asks to confirm changed rules and names those that end (%s)", (locale, action, text, expected) => {
  show(locale, {
    rules_changed: true, rules_ending: { deny: ["Write"], ask: ["Edit(reports/*)"] },
    rules: { deny: [], ask: ["Write"], allow: [] },
  });
  expect(button()).toBe(action);
  expect(host.textContent).toContain(text);
  expect(groups()).toEqual(expected);
});

it.each([
  ["en", {}, "Check what it holds now and answer again."],
  ["en", { rules_changed: true }, "Check what it holds now and answer again."],
  ["zh-CN", { rules_changed: true }, "请核对现在的内容，再确认一次。"],
] as const)("answers for what is on screen and asks again when the folder holds something else (%s, %j)", async (locale, notes, text) => {
  onAccept.mockResolvedValueOnce(false);
  show(locale, notes);
  await act(async () => host.querySelector("button")!.click());
  expect(onAccept).toHaveBeenLastCalledWith("r1");
  show(locale, { ...notes, revision: "r2" });
  expect(host.querySelector("[role=alert]")!.textContent).toContain(text);
  await act(async () => host.querySelector("button")!.click());
  expect(onAccept).toHaveBeenLastCalledWith("r2");
  expect(host.querySelector("[role=alert]")).toBeNull();
});
