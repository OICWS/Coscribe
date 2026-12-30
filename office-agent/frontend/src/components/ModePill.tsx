import { useEffect, useRef, useState } from "react";
import { t } from "../lib/i18n";
import { permissionOption } from "../lib/permissionModes";
import { getConfig } from "../lib/rest";
import { useClickOutside } from "../lib/useClickOutside";
import { AlertCircleIcon, CheckIcon, HandIcon, ListChecksIcon, PencilIcon, ReloadIcon, ShieldCheckIcon } from "./icons";

// Order also defines the 1–5 keyboard shortcuts.
const MODES = ["auto", "manual", "accept-edits", "plan", "bypass"] as const;
type Mode = (typeof MODES)[number];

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
  const offered = MODES.filter((mode) => mode !== "bypass" || canBypass);
  const rootRef = useRef<HTMLDivElement>(null);
  useClickOutside(rootRef, () => setOpen(false), open);
  const current = currentMode({ planMode, acceptEdits, autoMode, bypassMode });
  const shownMode = current === "bypass" && !canBypass ? "manual" : current;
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

  const ModeIcon = switchingFrom ? ReloadIcon : {
    auto: ShieldCheckIcon, manual: HandIcon, "accept-edits": PencilIcon, plan: ListChecksIcon, bypass: AlertCircleIcon,
  }[shownMode];
  return (
    <div className="@[700px]:relative min-w-0" ref={rootRef}
      onKeyDown={(event) => {
        if (!open || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
        const mode = /^[1-5]$/.test(event.key) ? offered[Number(event.key) - 1] : undefined;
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
        title={t("permissionTitle") + " · " + permissionOption(shownMode).label}
        aria-expanded={open}
        className="flex h-8 max-w-full items-center rounded-lg px-2 text-sm text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
        onClick={() => setOpen((v) => !v)}
      >
        <ModeIcon className="size-4 shrink-0 @[400px]:mr-1" />
        <span className="@max-[400px]:sr-only truncate"><span className={shownMode === "bypass" ? "truncate text-[var(--danger)]" : "truncate"}>
          {switchingFrom ? t("switchingMode") : permissionOption(shownMode).label}
        </span></span>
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
  modes: readonly Mode[];
  current: Mode;
  defaultMode: string;
  canBypass: boolean;
  onSelect: (mode: Mode) => void;
  onSettings: () => void;
}) {
  return (
    <div
      role="menu" data-native-overlay=""
      aria-label={t("permissionTitle")}
      className="absolute @max-[700px]:max-w-full bottom-full left-0 z-20 mb-1 max-h-[min(30rem,calc(100dvh-5rem))] w-[min(24.5rem,calc(100vw-1.5rem))] [&:lang(zh)]:w-[min(27rem,calc(100vw-1.5rem))] overflow-y-auto whitespace-normal rounded-2xl border border-[var(--border)] bg-[var(--panel-bg)] px-1 pb-1 pt-2 shadow-[var(--shadow)]"
    >
      <div aria-hidden className="px-2 pb-1 text-[13px] leading-5 text-[var(--muted)]">{t("permissionTitle")}</div>
      {modes.map((mode, index) => {
        const { label, description } = permissionOption(mode);
        const danger = mode === "bypass";
        const selected = mode === current;
        return (
          <button
            key={mode}
            type="button"
            role="menuitemradio"
            aria-checked={selected}
            aria-keyshortcuts={String(index + 1)}
            className="grid w-full grid-cols-[minmax(0,1fr)_1rem] items-start gap-3 rounded-lg px-2 py-1 text-left [&:lang(zh)]:py-1.5 hover:bg-[var(--card-bg)] focus-visible:bg-[var(--card-bg)]"
            onClick={() => onSelect(mode)}
          >
            <span className={danger ? "min-w-0 text-[var(--danger)]" : "min-w-0"}>
              <span className="flex items-center gap-2 text-sm leading-5 [&:lang(zh)]:text-base">
                {label}
                {mode === "auto" && !selected && <Badge text={t("modeRecommended")} />}
                {mode === defaultMode && <Badge text={t("modeDefault")} />}
              </span>
              <span className={`block text-[13px] leading-[1.3] [&:lang(zh)]:mt-0.5 [&:lang(zh)]:text-sm [&:lang(zh)]:leading-5 ${danger ? "" : "zh-hint text-[var(--muted)]"}`}>
                {description}
              </span>
            </span>
            <span aria-hidden className="grid h-5 place-items-center text-[13px] text-[var(--muted)]">
              {selected ? <CheckIcon className={`h-4 w-4 ${danger ? "text-[var(--danger)]" : "text-[var(--accent)]"}`} /> : index + 1}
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
            {t("bypassSettings")}
          </button>
        </>
      )}
    </div>
  );
}

function Badge({ text }: { text: string }) {
  return <span className="rounded-full bg-[var(--card-bg)] px-2 text-[11px] leading-4 text-[var(--muted)]">{text}</span>;
}
