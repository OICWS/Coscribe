import { useSentText } from "../../lib/useSentText";
import { copy } from "./copy";
import { useState } from "react";
import { ArrowUpIcon } from "../icons";
import { ToggleRow } from "../ToggleSwitch";

const quickActions = () => (["makeItShorter", "makeItSimpler", "fixSpellingAndGrammar"] as const)
  .map((key) => ({ text: copy(key), command: copy(key, {}, "en") }));

/** What coscribe is asked about the selected words: they are quoted, then what to do with them. */
export function AskBox({ onAsk, onClose }: { onAsk: (instruction: string) => void; onClose: () => void }) {
  const [text, setText] = useState("");
  const send = (instruction: string) => {
    if (!instruction.trim()) return;
    onAsk(instruction.trim());
    onClose();
  };
  return (
    <div className="w-[min(480px,90vw)] rounded-xl border border-[var(--border)] bg-[var(--bg)] px-3 pb-3 pt-2 shadow-[0_8px_28px_rgba(0,0,0,0.12)]" onMouseDown={(e) => e.stopPropagation()}>
      <div className="flex items-center gap-2">
        <span className="shrink-0 rounded-md bg-[color-mix(in_srgb,var(--accent)_14%,transparent)] px-1.5 py-0.5 text-sm text-[var(--accent)]">@Coscribe</span>
        <input
          autoFocus
          aria-label={copy("tellCoscribeWhatToChange")}
          placeholder={copy("tellCoscribeWhatToChange")}
          value={text}
          className="h-9 min-w-0 flex-1 bg-transparent text-sm outline-none"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing) return;
            if (e.key === "Enter") send(text);
            if (e.key === "Escape") onClose();
          }}
        />
      </div>
      <div className="flex justify-end">
        <button type="button" aria-label={copy("send")} title={copy("send")} disabled={!text.trim()} className="rounded-md p-1 text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)] disabled:opacity-40 disabled:hover:bg-transparent" onClick={() => send(text)}>
          <ArrowUpIcon className="h-4 w-4" />
        </button>
      </div>
      <div className="mt-1 flex flex-wrap gap-1.5">
        {quickActions().map((label) => (
          <button key={label.command} type="button" className="whitespace-nowrap rounded-lg border border-[var(--border)] px-2.5 py-1 text-sm hover:bg-[var(--card-bg)]" onClick={() => send(label.command)}>
            {label.text}
          </button>
        ))}
      </div>
    </div>
  );
}

/** A comment on the selected words: its text, and whether it goes to coscribe now or waits to be sent with others. */
export function Composer({ canSend, onComment, onClose }: { canSend: boolean; onComment: (text: string, send: boolean) => Promise<boolean>; onClose: () => void }) {
  const comment = useSentText();
  const [send, setSend] = useState(false);
  const submit = () => {
    void comment.send((text) => onComment(text, send && canSend)).then((done) => done && onClose());
  };
  return (
    <div className="w-[min(340px,90vw)] rounded-xl border border-[var(--border)] bg-[var(--bg)] p-3 shadow-[0_8px_28px_rgba(0,0,0,0.12)]" onMouseDown={(e) => e.stopPropagation()}>
      <textarea
        autoFocus
        aria-label={copy("comment")}
        placeholder={copy("addAComment")}
        rows={3}
        value={comment.text}
        className="w-full resize-none bg-transparent text-sm outline-none"
        onChange={(e) => comment.setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.nativeEvent.isComposing) return;
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            submit();
          }
          if (e.key === "Escape") onClose();
        }}
      />
      <div className="mt-2 flex items-center gap-2">
        {canSend && (
          <ToggleRow className="items-center text-xs text-[var(--muted)]" label={copy("sendToCoscribe")} on={send} onChange={setSend} />
        )}
        <div className="flex-1" />
        <button type="button" className="rounded-md px-2 py-1 text-xs hover:bg-[var(--card-bg)]" onClick={onClose}>
          {copy("cancel")}
        </button>
        <button
          type="button"
          disabled={!comment.text.trim() || comment.sending}
          className="rounded-md bg-[var(--primary)] px-2.5 py-1 text-xs text-[var(--primary-fg)] hover:bg-[var(--primary-hover)] disabled:opacity-40"
          onClick={submit}
        >
          {copy("comment")}
        </button>
      </div>
    </div>
  );
}
