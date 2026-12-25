import { describeArgs, type FieldLine } from "./toolFieldLines";

function Lines({ lines }: { lines: FieldLine[] }) {
  return (
    <>
      {lines.map((line, index) => (
        <div key={index} className="leading-relaxed">
          <div className="flex items-baseline gap-1.5">
            {line.name !== null && <span className="shrink-0 font-mono text-xs text-[var(--muted)]">{line.name}:</span>}
            {line.value !== null && <span className="min-w-0 whitespace-pre-wrap break-words">{line.value}</span>}
          </div>
          {line.children.length > 0 && (
            <div className="ml-3 border-l border-[var(--border)] pl-2.5">
              <Lines lines={line.children} />
            </div>
          )}
        </div>
      ))}
    </>
  );
}

/** A call's arguments as "name: value" lines; nothing when there are none. */
export function ArgLines({ args }: { args: Record<string, unknown> }) {
  const lines = describeArgs(args);
  if (lines.length === 0) return null;
  return (
    <div className="max-h-48 overflow-y-auto text-sm">
      <Lines lines={lines} />
    </div>
  );
}

/** A command as a terminal line in a white box: the text a script or shell
 * command runs, `$` before it, long lines wrapped. */
export function CommandBox({ command }: { command: string }) {
  return (
    <pre
      className="max-h-64 overflow-y-auto whitespace-pre-wrap break-words rounded-md border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5 font-mono text-xs leading-normal"
    >
      <span aria-hidden="true" className="select-none text-[var(--muted)]">$ </span>
      {command}
    </pre>
  );
}
