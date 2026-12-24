import { afterEach, expect, it, vi } from "vitest";
import { setLocale } from "./i18n";
import { saveSlideSource } from "./slideEditing";

afterEach(() => {
  vi.unstubAllGlobals();
  setLocale("en");
});

const refuse = (body: object) => {
  vi.stubGlobal("fetch", async () => Response.json(body, { status: 400 }));
  return saveSlideSource("thread", "talk.pptx", 0, "", "v1").catch((e: Error) => e.message);
};

it("words a refused save in the app language and keeps a reason it does not know in the server's words", async () => {
  const error = "Change not saved. Check the picture on slide 2 and try again.";
  expect(await refuse({ error, reason: "slide_picture", slide: 2 })).toBe(error);
  setLocale("zh-CN");
  expect(await refuse({ error, reason: "slide_picture", slide: 2 })).toBe("更改未保存。请检查第 2 张幻灯片上的图片，然后重试。");
  expect(await refuse({ error, reason: "slide_canvas" })).toBe("更改未保存。请将这张幻灯片的尺寸调整为与演示文稿一致，然后重试。");
  expect(await refuse({ error, reason: "slide_render", slide: 1 })).toBe("更改未保存。请检查第 1 张幻灯片的内容，或用 PowerPoint 修改。");
  expect(await refuse({ error: "Unknown", reason: "toString" })).toBe("Unknown");
});
