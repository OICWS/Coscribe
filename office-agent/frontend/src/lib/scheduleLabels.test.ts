import { afterEach, expect, it } from "vitest";
import { setLocale } from "./i18n";
import { describeSchedule, everyWords, scheduleKindLabel } from "./scheduleLabels";

afterEach(() => setLocale("en"));

it("switches schedule labels without changing the saved time or weekday", () => {
  const rule = { kind: "weekly", at: "14:30", weekday: 0, day_of_month: null, start_date: null } as const;
  expect(describeSchedule(rule)).toBe("Weekly on Monday at 2:30 PM");
  expect(everyWords(60)).toBe("hour");
  setLocale("zh-CN");
  expect(describeSchedule(rule)).toBe("每周一 14:30");
  expect(describeSchedule({ ...rule, kind: "monthly", day_of_month: 21 })).toBe("每月 21 日 14:30");
  expect(everyWords(60)).toBe("1 小时");
  expect(scheduleKindLabel("daily")).toBe("每天");
});
