import { afterEach, expect, it, vi } from "vitest";
import type { ScheduledTask } from "../types/settings";
import { initialSchedule, schedulePayload } from "./scheduleForm";

afterEach(() => vi.useRealTimers());

function saved(day: number, start?: string) {
  return { schedule: { kind: "monthly", at: "09:00", day_of_month: day, start_date: start } } as ScheduledTask;
}

it.each([
  ["2026-04-20T12:00:00", 31, "2026-05-31"],
  ["2026-01-31T12:00:00", 31, "2026-01-31"],
  ["2026-01-31T12:00:00", 30, "2026-03-30"],
  ["2028-02-20T12:00:00", 29, "2028-02-29"],
  ["2026-12-30T12:00:00", 23, "2027-01-23"],
] as const)("preserves the original date fields of an existing monthly task on %s", (now, day, date) => {
  vi.useFakeTimers(); vi.setSystemTime(new Date(now));
  const form = initialSchedule(saved(day), undefined);
  expect(form.date).toBe(date);
  expect(schedulePayload({ ...form, time: "16:00" }, [])).toEqual({ kind: "monthly", at: "16:00" });
});

it("preserves an independent stored start date but saves a deliberate new day", () => {
  const form = initialSchedule(saved(31, "2026-01-15"), undefined);
  expect(form.date).toBe("2026-01-15");
  expect(schedulePayload(form, [])).toEqual({ kind: "monthly", at: "09:00" });
  expect(schedulePayload({ ...form, date: "2026-04-24" }, [])).toMatchObject({ day_of_month: 24, start_date: "2026-04-24" });
});

it("a new monthly task still sends its selected starting day", () => {
  const form = initialSchedule(null, undefined);
  expect(schedulePayload({ ...form, kind: "monthly", date: "2026-04-24" }, []))
    .toMatchObject({ day_of_month: 24, start_date: "2026-04-24" });
});
