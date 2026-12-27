import { describe, expect, it } from "vitest";
import type { ScheduledTask, ScheduleKind, ScheduleRule } from "../types/settings";
import type { TaskDraft } from "../types/wire";
import { initialSchedule, scheduleChanges, schedulePayload } from "./scheduleForm";

const blank: ScheduleRule = { kind: "manual", at: "", weekday: null, day_of_month: null, start_date: null };

// One saved rule per kind, each with every field that kind can hold. A new kind fails to compile here
// until it has one.
const RULES: Record<ScheduleKind, Partial<ScheduleRule>[]> = {
  manual: [{}],
  once: [{ at: "2027-04-25T10:15" }],
  hourly: [{ at: "00:45" }, { at: "00:00", start_date: "2027-03-01" }],
  daily: [{ at: "16:30", start_date: "2027-03-01" }],
  weekdays: [{ at: "07:05", start_date: "2027-03-01" }],
  weekly: [{ at: "09:00", weekday: 4, start_date: "2027-03-01" }],
  monthly: [{ at: "09:00", day_of_month: 31, start_date: "2027-01-15" }, { at: "09:00", day_of_month: 1 }],
  every: [{ minutes: 25 }],
  folder: [{ folder: "C:\\Invoices", pattern: "*.pdf", input: "file" }],
  connector: [{ minutes: 60, tool: "mail__list", args: { label: "in" }, inputs_from: { topic: "subject" }, per_hour: 7, trust_unmarked: true }],
  webhook: [{ inputs_from: { topic: "name" }, per_hour: 9 }],
};
const CASES = Object.entries(RULES).flatMap(([kind, rules]) => rules.map((rule) => ({ ...blank, ...rule, kind: kind as ScheduleKind })));
const taskOf = (schedule: ScheduleRule) => ({ schedule }) as ScheduledTask;

/** What the server makes of a payload, laid over the rule it had. */
function stored(rule: ScheduleRule, payload: ReturnType<typeof scheduleChanges>): ScheduleRule {
  const { watch, ...rest } = payload;
  return { ...rule, ...rest, ...watch } as ScheduleRule;
}

describe.each(CASES)("a $kind schedule at '$at'", (rule) => {
  it("is not touched by an edit of something else", () => {
    expect(scheduleChanges(initialSchedule(taskOf(rule), undefined), taskOf(rule), ["file"])).toEqual({});
  });

  it("keeps every field when it is sent again and opened again", () => {
    const again = stored(rule, schedulePayload(initialSchedule(taskOf(rule), undefined), ["file"]));
    expect(again).toEqual(rule);
    expect(initialSchedule(taskOf(again), undefined)).toEqual(initialSchedule(taskOf(rule), undefined));
  });
});

const DRAFTS: Partial<TaskDraft>[] = [
  { kind: "manual" },
  { kind: "once", at: "2027-04-25T10:15" },
  { kind: "hourly", at: "00:45", start_date: "2027-03-01" },
  { kind: "daily", at: "16:30", start_date: "2027-03-01" },
  { kind: "weekdays", at: "07:05", start_date: "2027-03-01" },
  { kind: "weekly", at: "09:00", weekday: 4, start_date: "2027-03-01" },
  { kind: "monthly", at: "09:00", day_of_month: 31, start_date: "2027-01-15" },
];

it.each(DRAFTS)("a drafted $kind schedule is saved with every field it was drafted with", (draft) => {
  expect(schedulePayload(initialSchedule(null, draft as TaskDraft), [])).toMatchObject(draft);
});

it("changes the kept start and minute only when the person does", () => {
  const rule = { ...blank, kind: "hourly" as const, at: "00:45", start_date: "2027-03-01" };
  const form = initialSchedule(taskOf(rule), undefined);
  expect(scheduleChanges({ ...form, minute: "10" }, taskOf(rule), [])).toEqual({ kind: "hourly", at: "00:10", start_date: "2027-03-01" });
  expect(scheduleChanges({ ...form, startDate: "" }, taskOf(rule), [])).toEqual({ kind: "hourly", at: "00:45", start_date: null });
});
