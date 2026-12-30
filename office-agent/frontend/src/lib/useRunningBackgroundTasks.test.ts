import { afterEach, expect, it } from "vitest";
import { setLocale } from "./i18n";
import { backgroundTaskTitle } from "./useRunningBackgroundTasks";

afterEach(() => setLocale("en"));

it("formats the background task menu and tooltip in the current locale", () => {
  setLocale("zh-CN");
  expect(backgroundTaskTitle(0, 0)).toBe("后台任务");
  expect(backgroundTaskTitle(1, 0)).toBe("后台任务（1 项等待审批）");
  expect(backgroundTaskTitle(0, 2)).toBe("后台任务（2 项进行中）");
  expect(backgroundTaskTitle(1, 2)).toBe("后台任务（1 项等待审批，2 项进行中）");
  setLocale("en");
  expect(backgroundTaskTitle(1, 2)).toBe("Background tasks (1 waiting for approval, 2 running)");
});
