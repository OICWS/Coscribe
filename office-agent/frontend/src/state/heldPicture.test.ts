import { afterEach, expect, it } from "vitest";
import { setLocale } from "../lib/i18n";
import { chatReducer, initialChatState } from "./reducer";

afterEach(() => setLocale("en"));

const held = { type: "picture_held", path: ".coscribe/uploads/images/plan.png", rule: "Read(**/*.png)" } as const;

it("says in the chat which picture stayed back and why, while the reply goes on", () => {
  const next = chatReducer({ ...initialChatState, turnInFlight: true }, held);
  expect(next.turnInFlight).toBe(true);
  expect(next.items).toMatchObject([
    { kind: "system", text: "plan.png wasn’t sent to the model. This workspace’s settings don’t let it be read (Read(**/*.png))." },
  ]);
});

it("says it in Chinese", () => {
  setLocale("zh-CN");
  expect(chatReducer(initialChatState, held).items).toMatchObject([
    { text: "没有把 plan.png 发给模型：这个工作区的设置不允许读取它（Read(**/*.png)）。" },
  ]);
});
