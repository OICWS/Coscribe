// @vitest-environment jsdom
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import { afterEach, expect, it } from "vitest";
import { setLocale } from "../lib/i18n";
import type { useCommandMenu } from "../lib/useCommandMenu";
import type { CommandInfo } from "../types/session";
import { CommandMenu } from "./CommandMenu";

function shown(command: CommandInfo): string {
  const menu = { matches: [command], index: 0, tipTop: 0, listRef: { current: null }, itemRef: () => () => {}, placeTip() {}, setIndex() {} };
  const container = document.createElement("div");
  const root = createRoot(container);
  flushSync(() => root.render(<CommandMenu menu={menu as unknown as ReturnType<typeof useCommandMenu>} onPick={() => {}} />));
  const text = container.textContent ?? "";
  flushSync(() => root.unmount());
  return text;
}

afterEach(() => setLocale("en"));

it("explains the app's own commands in the interface language", async () => {
  const clear: CommandInfo = { name: "clear", description: "from the server", source: "app" };
  expect(shown(clear)).toContain("Archive this conversation");
  await setLocale("zh-CN");
  expect(shown(clear)).toContain("归档此对话");
});

it("leaves a skill's description as its author wrote it, also under a command's name", async () => {
  await setLocale("zh-CN");
  expect(shown({ name: "clear", description: "My own skill" })).toContain("My own skill");
});
