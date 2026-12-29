import { formatNumber } from "../../lib/i18n";
import { resultsText } from "../../lib/resultsCopy";
import { useState } from "react";
import type { StepRecord, WorkflowStep } from "../../types/workflow";
import type { WorkflowPause, WorkflowPermission } from "../../types/wire.gen";
import { AgentCallRequest } from "./AgentActivity";
import { primaryButton, secondaryButton } from "../../lib/formStyles";
import { AskCard, type AnswerValues, WaitCard } from "./PauseCards";

/** A step waiting for the person: an approval step, a folder or site the
 * run wasn't allowed, one call that needs an OK (an agent's, or one a workspace rule asks about), values an ask step needs, or
 * whether a run that used its tokens goes on; or a wait step waiting for a time or a file. */
export function WaitingCard({
  step,
  record,
  onAnswer,
}: {
  step: WorkflowStep;
  record: StepRecord | undefined;
  onAnswer: (approved: boolean, note: string, values?: AnswerValues) => Promise<string | null>;
}) {
  const pause = record?.pause ?? null;
  // A wait goes on by itself: it isn't asking the person for anything.
  const tone = pause?.kind === "wait" ? "var(--kind-wait)" : "var(--warning)";
  return (
    <div
      className="flex flex-col gap-3 rounded-xl border px-4 py-3.5"
      style={{
        borderColor: `color-mix(in srgb, ${tone} 40%, transparent)`,
        backgroundColor: `color-mix(in srgb, ${tone} 7%, var(--bg))`,
      }}
    >
      <div className="flex flex-wrap items-baseline gap-x-2.5">
        <span className="text-sm font-medium">{step.title}</span>
        <span className="text-[13px] font-medium" style={{ color: tone }}>
          {pause?.kind === "wait" ? resultsText("waiting") : resultsText("waitingForYou")}
        </span>
      </div>
      {pause?.kind === "ask" ? (
        <AskCard record={record} pause={pause} onAnswer={onAnswer} />
      ) : pause?.kind === "wait" ? (
        <WaitCard pause={pause} onAnswer={onAnswer} />
      ) : pause?.kind === "tokens" ? (
        <TokensBody pause={pause} onAnswer={onAnswer} />
      ) : (
        <ApprovalBody step={step} record={record} onAnswer={onAnswer} />
      )}
    </div>
  );
}

const PERMISSION_WORDS: Record<WorkflowPermission["kind"], { asks: string; then: string; yes: string; no: string }> = {
  folder: {
    get asks() { return resultsText("itNeedsToChangeAFolder"); },
    get then() { return resultsText("allowingAddsItToThisWorkflow"); },
    get yes() { return resultsText("allowAndContinue"); },
    get no() { return resultsText("donTAllow"); },
  },
  site: {
    get asks() { return resultsText("itNeedsToOpenAWebsite"); },
    get then() { return resultsText("allowingAddsItToThisWorkflow478"); },
    get yes() { return resultsText("allowAndContinue"); },
    get no() { return resultsText("donTAllow"); },
  },
  // `then` comes from the run: what the site asks for (a sign-in, a code, a captcha).
  sign_in: { get asks() { return resultsText("theSiteNeedsYou"); }, then: "", get yes() { return resultsText("doneContinue"); }, get no() { return resultsText("stopTheRun"); } },
};

/** An approval step, a folder or site the run wasn't allowed, the person's sign-in, or a call that an
 * agent makes or a workspace rule asks about. */
function ApprovalBody({
  step,
  record,
  onAnswer,
}: {
  step: WorkflowStep;
  record: StepRecord | undefined;
  onAnswer: (approved: boolean, note: string) => Promise<string | null>;
}) {
  const permission = record?.permission ?? null;
  const call = record?.agent?.pending;
  const said = typeof record?.output === "string" ? record.output : undefined;
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const answer = async (approved: boolean) => {
    setBusy(true);
    setError(await onAnswer(approved, note.trim()));
    setBusy(false);
  };
  return (
    <>
      {permission ? (
        <div className="flex flex-col gap-1" data-testid="permission-request">
          <p className="text-sm font-medium">{PERMISSION_WORDS[permission.kind].asks}</p>
          <p className="break-all text-sm">{permission.target}</p>
          <p className="text-[13px] text-[var(--muted)]">
            {permission.kind === "sign_in" ? permission.message : PERMISSION_WORDS[permission.kind].then}
          </p>
        </div>
      ) : (
        <>
          {call && <AgentCallRequest call={call} step={step} why={said} />}
          {!call && said && <p className="whitespace-pre-wrap text-sm leading-relaxed">{said}</p>}
          <label className="flex flex-col gap-1.5">
            <span className="text-xs text-[var(--muted)]">
              {call && step.kind === "agent" ? resultsText("noteOptionalTheAgentReadsIt") : resultsText("noteOptionalSavedWithThisRun")}
            </span>
            <input
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="rounded-md border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1.5 text-sm outline-none hover:border-[var(--border-hover)] focus:border-[var(--border-hover)]"
            />
          </label>
        </>
      )}
      <div className="flex flex-wrap gap-2">
        <button type="button" disabled={busy} className={`${primaryButton} whitespace-nowrap`} onClick={() => answer(true)}>
          {permission ? PERMISSION_WORDS[permission.kind].yes : call ? resultsText("allowAndContinue") : resultsText("approveAndContinue")}
        </button>
        <button type="button" disabled={busy} className={`${secondaryButton} whitespace-nowrap`} onClick={() => answer(false)}>
          {permission ? PERMISSION_WORDS[permission.kind].no : call ? resultsText("donTAllow") : resultsText("decline")}
        </button>
      </div>
      {error && (
        <p role="alert" className="text-[13px] text-[var(--danger)]">
          {error}
        </p>
      )}
    </>
  );
}

function amount(tokens: number): string {
  return formatNumber(tokens, { notation: "compact", maximumFractionDigits: 1 });
}

/** An agent step, or the whole run, used the tokens it may use without asking (decision 0043). */
function TokensBody({
  pause,
  onAnswer,
}: {
  pause: WorkflowPause;
  onAnswer: (approved: boolean, note: string) => Promise<string | null>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const answer = async (approved: boolean) => {
    setBusy(true);
    setError(await onAnswer(approved, ""));
    setBusy(false);
  };
  const used = amount(pause.used ?? 0);
  return (
    <div className="flex flex-col gap-3" data-testid="tokens-request">
      <div className="flex flex-col gap-1">
        <p className="text-sm font-medium">
          {pause.scope === "step"
            ? resultsText("theAgentHasUsedTokens", { v1: used })
            : resultsText("thisRunHasUsedTokens", { v1: used })}
        </p>
        <p className="text-[13px] text-[var(--muted)]">
          {pause.scope === "step"
            ? resultsText("continueToLetItUseAs")
            : resultsText("continueToLetTheRunUse")}
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="button" disabled={busy} className={`${primaryButton} whitespace-nowrap`} onClick={() => answer(true)}>
          {resultsText("continue")}
        </button>
        <button type="button" disabled={busy} className={`${secondaryButton} whitespace-nowrap`} onClick={() => answer(false)}>
          {resultsText("stop")}
        </button>
      </div>
      {error && (
        <p role="alert" className="text-[13px] text-[var(--danger)]">
          {error}
        </p>
      )}
    </div>
  );
}
