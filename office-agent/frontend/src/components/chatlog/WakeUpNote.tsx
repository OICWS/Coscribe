import { ClockIcon } from "../icons";
import { wakeUpLine } from "./wakeUpNote";

/** Stands in for the message a due wake-up sends: the conversation carried on by itself, and
 * the person didn't write it. */
export function WakeUpNote({ text }: { text: string }) {
  const { because, reason } = wakeUpLine(text);
  return (
    <div className="flex min-w-0 max-w-full items-center gap-2 self-start text-[13px] text-[var(--muted)]" title={reason}>
      <ClockIcon className="h-4 w-4 shrink-0" />
      <span className="truncate">
        {because}
        {reason && `: ${reason.replace(/\s+/g, " ")}`}
      </span>
    </div>
  );
}
