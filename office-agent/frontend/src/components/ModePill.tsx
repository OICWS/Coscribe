import { useEffect, useRef, useState } from "react";
import { getConfig, updateConfig } from "../lib/rest";
import { useClickOutside } from "../lib/useClickOutside";
import { ConfirmDialog } from "./ConfirmDialog";
import { CheckIcon } from "./icons";

type Mode = "manual" | "accept-edits" | "plan" | "auto" | "bypass";

// Claude Code's permission modes, in its own order and wording; Bypass only when Settings allows it.
const MODES: { mode: Mode; label: string; description: string }[] = [
  { mode: "manual", label: "Manual", description: "Asks before every change, script or outside action" },
  {
    mode: "accept-edits",
    label: "Accept Edits",
    description: "Edits files in your folders without asking; still asks before running code or outside actions",
  },
  { mode: "plan", label: "Plan", description: "Researches and writes a plan for you to approve before any change" },
  {
    mode: "auto",
    label: "Auto",
    description: "A reviewer model approves routine actions and blocks risky ones instead of asking you",
  },
  {
    mode: "bypass",
    label: "Bypass permissions",
    description: "Runs everything without asking; only hooks, forbidden rules, workspace rules and the sandbox still hold",
  },
];

interface ModePillProps {
  planMode: boolean;
  acceptEdits: boolean;
  autoMode: boolean;
  bypassMode: boolean;
  /** Settings › General's "Allow bypass permissions mode". */
  bypassAllowed: boolean;
  onOpenBypassSettings: () => void;
  /** Sends a bare user_message with no chat-log bubble -- the backend's
   * "state" reply is the visible confirmation. */
  sendRaw: (text: string) => void;
}

function currentMode({ planMode, acceptEdits, autoMode, bypassMode }: Pick<ModePillProps, "planMode" | "acceptEdits" | "autoMode" | "bypassMode">): Mode {
  if (planMode) return "plan";
  if (acceptEdits) return "accept-edits";
  if (autoMode) return "auto";
  return bypassMode ? "bypass" : "manual";
}

export function ModePill({ planMode, acceptEdits, autoMode, bypassMode, bypassAllowed, onOpenBypassSettings, sendRaw }: ModePillProps) {
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [enabling, setEnabling] = useState(false);
  const [enableError, setEnableError] = useState(false);
  const [storedAllowance, setStoredAllowance] = useState<boolean | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  useClickOutside(rootRef, () => setOpen(false), open);
  useEffect(() => {
    if (!open) return;
    let live = true;
    void getConfig().then(
      (config) => {
        if (live) {
          const value = config.COSCRIBE_ALLOW_BYPASS_MODE;
          setStoredAllowance(value === null ? null : value.toLowerCase() === "true");
        }
      },
      () => { if (live) setStoredAllowance(null); },
    );
    return () => { live = false; };
  }, [open]);
  const canBypass = storedAllowance ?? bypassAllowed;
  const current = currentMode({ planMode, acceptEdits, autoMode, bypassMode });
  const offered = MODES.filter(({ mode }) => mode !== "bypass" || canBypass || current === "bypass");
  // During a reply the server applies a change only when the reply ends.
  const [switchingFrom, setSwitchingFrom] = useState<Mode | null>(null);
  if (switchingFrom !== null && switchingFrom !== current) setSwitchingFrom(null);

  // The server keeps one mode at a time: switching on a mode switches the
  // others off, and switching the current one off returns to Manual.
  const changeMode = (target: Mode) => {
    setOpen(false);
    if (target === current) return;
    setSwitchingFrom(current);
    sendRaw(target === "manual" ? `/${current}` : `/${target}`);
  };

  const enableBypass = async () => {
    setConfirming(false);
    setEnabling(true);
    setEnableError(false);
    try {
      const result = await updateConfig({ COSCRIBE_ALLOW_BYPASS_MODE: "true" });
      if (result.restart_required || result.rejected.COSCRIBE_ALLOW_BYPASS_MODE) {
        throw new Error("Cannot enable Bypass permissions");
      }
      setStoredAllowance(true);
      changeMode("bypass");
    } catch {
      setEnableError(true);
      setOpen(true);
    } finally {
      setEnabling(false);
    }
  };

  return (
    <div className="relative min-w-0" ref={rootRef}>
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={enabling}
        className="flex h-8 max-w-full items-center rounded-lg px-2 text-sm text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
        onClick={() => setOpen((v) => !v)}
      >
        <span className="truncate">{enabling ? "Enabling…" : switchingFrom ? "Switching" : MODES.find((m) => m.mode === current)?.label}</span>
      </button>
      {open && (
        <div
          role="menu"
          className="absolute bottom-full left-0 z-20 mb-1 w-80 whitespace-normal rounded-[10px] border border-[var(--border)] bg-[var(--panel-bg)] p-1 shadow-[var(--shadow)]"
        >
          {offered.map((entry) => (
            <ModeOption key={entry.mode} entry={entry} selected={entry.mode === current} onSelect={changeMode} />
          ))}
          <BypassMenuActions allowed={canBypass} error={enableError}
            onEnable={() => { setOpen(false); setConfirming(true); }}
            onSettings={() => { setOpen(false); onOpenBypassSettings(); }} />
        </div>
      )}
      {confirming && (
        <ConfirmDialog
          title="Enable Bypass permissions?"
          description="This makes Bypass available to conversations and scheduled tasks and switches this conversation to Bypass. It skips routine approval prompts and can cause unintended file changes or data sharing. Hooks, forbidden rules, workspace rules, and the sandbox still apply."
          confirmLabel="Enable and switch"
          onCancel={() => setConfirming(false)}
          onConfirm={() => void enableBypass()}
        />
      )}
    </div>
  );
}

function ModeOption({ entry, selected, onSelect }: {
  entry: (typeof MODES)[number];
  selected: boolean;
  onSelect: (mode: Mode) => void;
}) {
  return (
    <button
      type="button"
      role="menuitemradio"
      aria-checked={selected}
      className="flex w-full items-start gap-2 rounded-md px-2.5 py-2 text-left hover:bg-[var(--card-bg)]"
      onClick={() => onSelect(entry.mode)}
    >
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="text-sm">{entry.label}</span>
        <span className="text-xs leading-snug text-[var(--muted)]">{entry.description}</span>
      </span>
      {selected && <CheckIcon className="mt-0.5 h-4 w-4 shrink-0" />}
    </button>
  );
}

function BypassMenuActions({ allowed, error, onEnable, onSettings }: {
  allowed: boolean;
  error: boolean;
  onEnable: () => void;
  onSettings: () => void;
}) {
  return (
    <div className="mt-1 border-t border-[var(--border)] pt-1">
      {!allowed && (
        <button
          type="button"
          role="menuitem"
          className="w-full rounded-md px-2.5 py-2 text-left text-sm hover:bg-[var(--card-bg)]"
          onClick={onEnable}
        >
          Enable Bypass permissions…
        </button>
      )}
      <button
        type="button"
        role="menuitem"
        className="w-full rounded-md px-2.5 py-2 text-left text-sm hover:bg-[var(--card-bg)]"
        onClick={onSettings}
      >
        {allowed ? "Manage Bypass permissions in Settings" : "Allow bypass permissions in Settings"}
      </button>
      {error && <p role="alert" className="px-2.5 py-1 text-xs text-[var(--danger)]">Could not enable Bypass permissions. Try again or open Settings.</p>}
    </div>
  );
}
