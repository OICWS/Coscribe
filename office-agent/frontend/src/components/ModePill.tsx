import { useEffect, useRef, useState } from "react";
import { getConfig, updateConfig } from "../lib/rest";
import { useClickOutside } from "../lib/useClickOutside";
import { ConfirmDialog } from "./ConfirmDialog";
import { CheckIcon } from "./icons";

type Mode = "manual" | "accept-edits" | "plan" | "auto" | "bypass";

const MODES: { mode: Mode; label: string; description: string }[] = [
  { mode: "auto", label: "Auto", description: "Lets a reviewer approve routine work and block risky actions" },
  { mode: "manual", label: "Manual", description: "Asks before edits, scripts and external actions" },
  { mode: "accept-edits", label: "Accept Edits", description: "Edits workspace files without asking" },
  { mode: "plan", label: "Plan", description: "Explores and presents a plan before making changes" },
  { mode: "bypass", label: "Bypass permissions", description: "Skips approval prompts where Bypass applies" },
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
  const { canBypass, defaultMode, markAllowed } = usePermissionMenuConfig(open, bypassAllowed);
  const rootRef = useRef<HTMLDivElement>(null);
  useClickOutside(rootRef, () => setOpen(false), open);
  const current = currentMode({ planMode, acceptEdits, autoMode, bypassMode });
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
      markAllowed();
      changeMode("bypass");
    } catch {
      setEnableError(true);
      setOpen(true);
    } finally {
      setEnabling(false);
    }
  };

  return (
    <div className="relative min-w-0" ref={rootRef}
      onKeyDown={(event) => {
        if (!open || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
        const mode = /^[1-5]$/.test(event.key) ? MODES[Number(event.key) - 1]?.mode : undefined;
        if (event.key === "Escape" || mode) {
          event.preventDefault();
          setOpen(false);
          if (mode === "bypass" && !canBypass) setConfirming(true);
          else if (mode) changeMode(mode);
        }
      }}
    >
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
        <PermissionMenu current={current} defaultMode={defaultMode} canBypass={canBypass} error={enableError}
          onSelect={changeMode} onEnable={() => { setOpen(false); setConfirming(true); }}
          onSettings={() => { setOpen(false); onOpenBypassSettings(); }} />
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

function usePermissionMenuConfig(open: boolean, bypassAllowed: boolean) {
  const [storedAllowance, setStoredAllowance] = useState<boolean | null>(null);
  const [defaultMode, setDefaultMode] = useState("auto");
  useEffect(() => {
    if (!open) return;
    let live = true;
    void getConfig().then(
      (config) => {
        if (!live) return;
        const value = config.COSCRIBE_ALLOW_BYPASS_MODE;
        setStoredAllowance(value === null ? null : value.toLowerCase() === "true");
        setDefaultMode(config.COSCRIBE_DEFAULT_PERMISSION_MODE ?? "auto");
      },
      () => { if (live) setStoredAllowance(null); },
    );
    return () => { live = false; };
  }, [open]);
  return { canBypass: storedAllowance ?? bypassAllowed, defaultMode, markAllowed: () => setStoredAllowance(true) };
}

function PermissionMenu({ current, defaultMode, canBypass, error, onSelect, onEnable, onSettings }: {
  current: Mode;
  defaultMode: string;
  canBypass: boolean;
  error: boolean;
  onSelect: (mode: Mode) => void;
  onEnable: () => void;
  onSettings: () => void;
}) {
  return (
    <div
      role="menu"
      aria-label="Permission mode"
      className="absolute bottom-full left-0 z-20 mb-1 max-h-[min(30rem,calc(100dvh-5rem))] w-[min(24.5rem,calc(100vw-1.5rem))] overflow-y-auto whitespace-normal rounded-2xl border border-[var(--border)] bg-[var(--panel-bg)] px-1 pb-1 pt-2 shadow-[var(--shadow)]"
    >
      <div aria-hidden className="px-2 pb-1 text-[13px] leading-5 text-[var(--muted)]">Permission mode</div>
      {MODES.map(({ mode, label, description }, index) => {
        const enable = mode === "bypass" && !canBypass;
        const selected = !enable && mode === current;
        return (
          <button
            key={mode}
            type="button"
            role={enable ? "menuitem" : "menuitemradio"}
            aria-checked={enable ? undefined : selected}
            aria-keyshortcuts={String(index + 1)}
            className="grid w-full grid-cols-[minmax(0,1fr)_1rem] items-start gap-3 rounded-lg px-2 py-1 text-left hover:bg-[var(--card-bg)] focus-visible:bg-[var(--card-bg)]"
            onClick={enable ? onEnable : () => onSelect(mode)}
          >
            <span className="min-w-0">
              <span className="flex items-center gap-2 text-sm leading-5">
                {enable ? "Enable Bypass permissions…" : label}
                {!enable && mode === defaultMode && (
                  <span className="rounded-full bg-[var(--card-bg)] px-2 text-[11px] leading-4 text-[var(--muted)]">Default</span>
                )}
              </span>
              <span className="block text-[13px] leading-[1.3] text-[var(--muted)]">
                {enable ? "Review the risks before switching" : description}
              </span>
            </span>
            <span aria-hidden className="grid h-5 place-items-center text-[13px] text-[var(--muted)]">
              {selected ? <CheckIcon className="h-4 w-4 text-[var(--accent)]" /> : index + 1}
            </span>
          </button>
        );
      })}
      <div className="mx-1.5 my-1 border-t border-[var(--border)]" />
      <button
        type="button"
        role="menuitem"
        className="w-full rounded-lg px-2 py-1.5 text-left text-sm hover:bg-[var(--card-bg)] focus-visible:bg-[var(--card-bg)]"
        onClick={onSettings}
      >
        {canBypass ? "Manage Bypass permissions in Settings" : "Allow bypass permissions in Settings"}
      </button>
      {error && <p role="alert" className="px-2 pb-1 text-xs text-[var(--danger)]">Could not enable Bypass permissions. Try again or open Settings.</p>}
    </div>
  );
}
