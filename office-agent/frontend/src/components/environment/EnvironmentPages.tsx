import { msg } from "../../lib/workspaceCopy";
import { ChevronRightIcon } from "../icons";
import { fieldClass } from "../settings";

const introClass = "text-[13px] leading-relaxed text-[var(--muted)]";

/** One line of the dialog's first page: what a page holds, opened with a click. */
export function EnvironmentRow({ title, value, onOpen }: { title: string; value: string; onOpen: () => void }) {
  return (
    <button
      type="button"
      className="flex w-full items-center gap-3 rounded-lg border border-[var(--border)] px-3.5 py-2.5 text-left hover:bg-[var(--card-bg)]"
      onClick={onOpen}
    >
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="text-sm font-medium">{title}</span>
        <span className="truncate text-[13px] text-[var(--muted)]">{value}</span>
      </span>
      <ChevronRightIcon className="h-4 w-4 shrink-0 text-[var(--muted)]" />
    </button>
  );
}

export function VariablesPage({ text, onChange }: { text: string; onChange: (text: string) => void }) {
  return (
    <section className="flex flex-col gap-3">
      <textarea
        aria-label={msg("variables")}
        className={`${fieldClass} h-48 resize-y font-mono text-[13px] leading-relaxed`}
        value={text}
        placeholder={msg("sample")}
        spellCheck={false}
        autoCapitalize="off"
        autoCorrect="off"
        onChange={(e) => onChange(e.target.value)}
      />
      <p className={introClass}>
        {msg("variablesHelp")}
      </p>
    </section>
  );
}
