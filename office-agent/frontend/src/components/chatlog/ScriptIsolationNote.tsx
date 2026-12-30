import { chat } from "../../lib/chatCopy";
import { useEffect, useState } from "react";
import { getScriptIsolation } from "../../lib/rest";
import type { ScriptIsolation } from "../../types/settings";
import { HoverTip } from "./HoverTip";

const NOT_ISOLATED: Partial<Record<string, Parameters<typeof chat>[0]>> = {
  failed:
    "isolationFailed",
  unsupported:
    "windows",
};

/** What holds a script once approved, read from this computer's isolation check (Edit
 * environment > Scripts), so the card never promises a limit the run won't have. */
export function ScriptIsolationNote() {
  const [status, setStatus] = useState<ScriptIsolation | null>(null);
  useEffect(() => {
    let cancelled = false;
    getScriptIsolation()
      .then((result) => !cancelled && setStatus(result))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);
  const warning = status ? NOT_ISOLATED[status.state] : undefined;
  if (warning) {
    return (
      <HoverTip label={chat(warning)} align="start">
        <span className="cursor-default rounded-full border border-[var(--warning)] px-2 py-0.5 font-medium text-[var(--fg)]">
          {chat("notIsolated")}
        </span>
      </HoverTip>
    );
  }
  return (
    <>
      {status?.state === "passed"
        ? chat("isolated")
        : chat("isolationCheck")}
    </>
  );
}
