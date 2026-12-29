import { useEffect, useRef, useState } from "react";
import { getConfig } from "../lib/rest";
import { useClickOutside } from "../lib/useClickOutside";
import { AlertCircleIcon, CheckIcon, HandIcon, ListChecksIcon, PencilIcon, ReloadIcon, ShieldCheckIcon } from "./icons";

type Mode = "manual" | "accept-edits" | "plan" | "auto" | "bypass";

const MODES: { mode: Mode; label: string; description: string }[] = [
  { mode: "auto", label: "Auto", description: "Runs what it judges lower-risk, blocks the rest, rarely asks" },
  { mode: "manual", label: "Manual", description: "Asks before edits and most commands" },
  { mode: "accept-edits", label: "Accept edits", description: "Edits and deletes workspace files without asking" },
  { mode: "plan", label: "Plan", description: "Explores and presents a plan before editing" },
  { mode: "bypass", label: "Bypass permissions", description: "Runs even dangerous commands without asking" },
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
  const { canBypass, defaultMode } = usePermissionMenuConfig(open, bypassAllowed);
  const offered = MODES.filter(({ mode }) => mode !== "bypass" || canBypass);
  const rootRef = useRef<HTMLDivElement>(null);
  useClickOutside(rootRef, () => setOpen(false), open);
  const current = currentMode({ planMode, acceptEdits, autoMode, bypassMode });
  const shownMode = current === "bypass" && !canBypass ? "manual" : current;
  const [switchingFrom, setSwitchingFrom] = useState<Mode | null>(null);
  const label = switchingFrom ? "Switching" : MODES.find((m) => m.mode === shownMode)?.label;
  const ModeIcon = switchingFrom ? ReloadIcon : {
    auto: ShieldCheckIcon, manual: HandIcon, "accept-edits": PencilIcon, plan: ListChecksIcon, bypass: AlertCircleIcon,
  }[shownMode];
  // During a reply the server applies a change only when the reply ends.
  if (switchingFrom !== null && switchingFrom !== current) setSwitchingFrom(null);

  // The server keeps one mode at a time: switching on a mode switches the
  // others off, and switching the current one off returns to Manual.
  const changeMode = (target: Mode) => {
    setOpen(false);
    if (target === current) return;
    setSwitchingFrom(current);
    sendRaw(target === "manual" ? `/${current}` : `/${target}`);
  };

  return (
    <div className="min-w-8 @[700px]:relative" ref={rootRef}
      onKeyDown={(event) => {
        if (!open || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
        const mode = /^[1-5]$/.test(event.key) ? offered[Number(event.key) - 1]?.mode : undefined;
        if (event.key === "Escape" || mode) {
          event.preventDefault();
          if (mode) changeMode(mode);
          else setOpen(false);
        }
      }}
    >
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        title={`Permission mode · ${label}`}
        className={`flex h-8 max-w-full items-center gap-1.5 rounded-lg px-2 text-sm hover:bg-[var(--card-bg)] ${shownMode === "bypass" ? "text-[var(--danger)]" : "text-[var(--muted)] hover:text-[var(--fg)]"}`}
        onClick={() => setOpen((v) => !v)}
      >
        <ModeIcon aria-hidden="true" className="size-4 shrink-0" strokeWidth={1.8} />
        <span className="truncate @max-[400px]:sr-only">{label}</span>
      </button>
      {open && (
        <PermissionMenu modes={offered} current={shownMode} defaultMode={defaultMode} canBypass={canBypass}
          onSelect={changeMode} onSettings={() => { setOpen(false); onOpenBypassSettings(); }} />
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
  return { canBypass: storedAllowance ?? bypassAllowed, defaultMode };
}

function PermissionMenu({ modes, current, defaultMode, canBypass, onSelect, onSettings }: {
  modes: typeof MODES;
  current: Mode;
  defaultMode: string;
  canBypass: boolean;
  onSelect: (mode: Mode) => void;
  onSettings: () => void;
}) {
  return (
    <div
      role="menu"
      aria-label="Permission mode" data-native-overlay=""
      className="absolute @max-[700px]:max-w-full bottom-full left-0 z-20 mb-1 max-h-[min(30rem,calc(100dvh-5rem))] w-[min(24.5rem,calc(100vw-1.5rem))] overflow-y-auto whitespace-normal rounded-2xl border border-[var(--border)] bg-[var(--panel-bg)] px-1 pb-1 pt-2 shadow-[var(--shadow)]"
    >
      <div aria-hidden className="px-2 pb-1 text-[13px] leading-5 text-[var(--muted)]">Permission mode</div>
      {modes.map(({ mode, label, description }, index) => {
        const selected = mode === current;
        return (
          <button
            key={mode}
            type="button"
            role="menuitemradio"
            aria-checked={selected}
            aria-keyshortcuts={String(index + 1)}
            className="grid w-full grid-cols-[minmax(0,1fr)_1rem] items-start gap-3 rounded-lg px-2 py-1 text-left hover:bg-[var(--card-bg)] focus-visible:bg-[var(--card-bg)]"
            onClick={() => onSelect(mode)}
          >
            <span className="min-w-0">
              <span className="flex items-center gap-2 text-sm leading-5">
                {label}
                {mode === "auto" && !selected && <Badge text="Recommended" />}
                {mode === defaultMode && <Badge text="Default" />}
              </span>
              <span className="block text-[13px] leading-[1.3] text-[var(--muted)]">
                {description}
              </span>
            </span>
            <span aria-hidden className="grid h-5 place-items-center text-[13px] text-[var(--muted)]">
              {selected ? <CheckIcon className="h-4 w-4 text-[var(--accent)]" /> : index + 1}
            </span>
          </button>
        );
      })}
      {!canBypass && (
        <>
          <div className="mx-1.5 my-1 border-t border-[var(--border)]" />
          <button
            type="button"
            role="menuitem"
            className="w-full rounded-lg px-2 py-1.5 text-left text-sm hover:bg-[var(--card-bg)] focus-visible:bg-[var(--card-bg)]"
            onClick={onSettings}
          >
            Allow bypass permissions in Settings
          </button>
        </>
      )}
    </div>
  );
}

function Badge({ text }: { text: string }) {
  return <span className="rounded-full bg-[var(--card-bg)] px-2 text-[11px] leading-4 text-[var(--muted)]">{text}</span>;
}
