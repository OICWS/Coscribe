import { runText } from "../../lib/runCopy";
import { goToThread } from "../../lib/nav";
import type { ScheduledRun } from "../../types/settings";

/** The way to the conversation that looked into this run -- its failure, or the steps it healed:
 * a button in the failed banner (`buttonClass`), a quiet link otherwise. */
export function InvestigationLink({
  run,
  buttonClass,
}: {
  run: ScheduledRun;
  buttonClass?: string;
}) {
  const thread = run.investigation;
  if (!thread || (run.status === "failed") !== (buttonClass !== undefined))
    return null;
  const open = () => goToThread(thread);
  if (buttonClass !== undefined) {
    return (
      <button type="button" className={buttonClass} onClick={open}>
        {runText("openInvestigation")}
      </button>
    );
  }
  return (
    <div
      className="text-[13px] text-[var(--muted)]"
      data-testid="run-investigation"
    >
      <button
        type="button"
        className="underline hover:text-[var(--fg)]"
        onClick={open}
      >
        {runText("openPastInvestigation")}
      </button>
    </div>
  );
}
