import { formatDate } from "./i18n";
import { taskText } from "./scheduleCopy";
import { connectorOfTool } from "./toolLabels";
import type { ScheduleKind, ScheduleRule } from "../types/settings";

const WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"] as const;

/** "HH:MM" (24h, however the backend stores `at`) -> "9:00 AM". */
function formatTimeOfDay(at: string): string {
  const [hourStr, minuteStr] = at.split(":");
  const hour = Number(hourStr);
  const minute = Number(minuteStr);
  if (Number.isNaN(hour) || Number.isNaN(minute)) return at;
  return formatDate(new Date(2000, 0, 1, hour, minute), { hour: "numeric", minute: "2-digit" });
}

function ordinal(day: number): string {
  const teen = day % 100 >= 11 && day % 100 <= 13;
  const suffix = teen ? "th" : (["th", "st", "nd", "rd"] as const)[day % 10] ?? "th";
  return taskText(suffix, { day });
}

export function everyWords(minutes: number): string {
  if (minutes >= 60 && minutes % 60 === 0) return taskText("hours", { count: minutes / 60 });
  return taskText("minutes", { count: minutes });
}

/** The last part of a folder path, which is what a person recognizes it by. */
function folderName(folder: string): string {
  return folder.split(/[\\/]/).filter(Boolean).pop() ?? folder;
}

/** Short, single-word badge for a tight space (sidebar row, portal card
 * corner) -- just the schedule kind, title-cased. */
export function scheduleKindLabel(kind: ScheduleKind): string {
  if (kind === "once") return taskText("once");
  if (kind === "every") return taskText("repeats");
  if (kind === "folder") return taskText("onNewFile");
  if (kind === "connector") return taskText("onNewItem");
  if (kind === "webhook") return taskText("onEvent");
  return taskText(kind);
}

/** Full sentence description, e.g. "Monthly on the 19th at 9:00 AM" --
 * the portal card's pill and the task page's "Repeats" value. */
export function describeSchedule(schedule: ScheduleRule): string {
  switch (schedule.kind) {
    case "manual":
      return taskText("manual");
    case "once":
      return taskText("onceAt", { v1: formatDate(new Date(schedule.at), { dateStyle: "short", timeStyle: "short" }) });
    case "hourly":
      return taskText("hourlyAt", { v1: schedule.at.split(":")[1] ?? "00" });
    case "daily":
      return taskText("dailyAt", { v1: formatTimeOfDay(schedule.at) });
    case "weekdays":
      return taskText("weekdaysAt", { v1: formatTimeOfDay(schedule.at) });
    case "weekly":
      return taskText("weeklyOnAt", { v1: taskText(WEEKDAYS[schedule.weekday ?? 0] ?? "monday"), v2: formatTimeOfDay(schedule.at) });
    case "monthly":
      return taskText("monthlyOnTheAt", { v1: ordinal(schedule.day_of_month ?? 1), v2: formatTimeOfDay(schedule.at) });
    case "every":
      return taskText("every", { v1: everyWords(schedule.minutes ?? 0) });
    case "folder":
      return taskText("whenAFileArrivesIn", { v1: schedule.pattern && schedule.pattern !== "*" ? `${schedule.pattern} ` : "", v2: folderName(schedule.folder ?? "") });
    case "connector":
      return describeConnectorCheck(schedule);
    case "webhook":
      return taskText("whenAProgramOnThisComputer");
    default:
      return schedule.kind;
  }
}

/** What a connector task asks, by its first argument with a value: "label:invoices". */
function askedFor(args: Record<string, unknown> | undefined): string {
  const first = Object.values(args ?? {}).find((value) => typeof value === "string" && value.trim());
  return typeof first === "string" ? ` (${first.length > 40 ? `${first.slice(0, 39)}…` : first})` : "";
}

/** "When Gmail has something new (label:invoices) · checks every 10 minutes" (decision 0039). */
function describeConnectorCheck(schedule: ScheduleRule): string {
  const connector = connectorOfTool(schedule.tool ?? "");
  return taskText("whenHasSomethingNew", { v1: connector || taskText("aConnector"), v2: askedFor(schedule.args), v3: everyWords(schedule.minutes ?? 0) });
}
