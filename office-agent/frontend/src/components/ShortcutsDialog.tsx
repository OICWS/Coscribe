import { copy, type CopyKey } from "../lib/onboardingCopy";
import { useEffect } from "react";
import { createPortal } from "react-dom";
import { DRAWS_TITLE_BAR, DIALOG_INSET_CLASS } from "../lib/titleBar";
import { CloseIcon } from "./icons";

interface Shortcut {
  keys: string[];
  description: CopyKey;
}

const GENERAL_SHORTCUTS: Shortcut[] = [
  { keys: ["?"], description: "list" },
  ...(DRAWS_TITLE_BAR
    ? [
        { keys: ["Ctrl", "/"], description: "listMenu" },
        { keys: ["Alt", "←"], description: "previous" },
        { keys: ["Alt", "→"], description: "forward" },
      ] satisfies Shortcut[]
    : []),
  { keys: ["Esc"], description: "escape" },
];

const COMPOSER_SHORTCUTS: Shortcut[] = [
  { keys: ["Enter"], description: "send" },
  { keys: ["Shift", "Enter"], description: "newline" },
  { keys: ["Ctrl/Cmd", "Enter"], description: "newline" },
  { keys: ["/"], description: "commands" },
];

const MODEL_PICKER_SHORTCUTS: Shortcut[] = [
  { keys: ["1", "-", "9"], description: "number" },
];

interface ShortcutGroup {
  label: CopyKey;
  shortcuts: Shortcut[];
}

const GROUPS: ShortcutGroup[] = [
  { label: "general", shortcuts: GENERAL_SHORTCUTS },
  { label: "composer", shortcuts: COMPOSER_SHORTCUTS },
  { label: "picker", shortcuts: MODEL_PICKER_SHORTCUTS },
];

interface ShortcutsDialogProps {
  onClose: () => void;
}

/** A discoverable list of the shortcuts already scattered across
 * Composer.tsx, ChatLog.tsx, and ModelPicker.tsx -- none of them were
 * announced anywhere in the UI before this, so a user had no way to find
 * out Ctrl/Cmd+Enter inserts a newline or that the model picker responds
 * to number keys short of reading the source. This dialog doesn't change
 * any of that existing key-handling code, it just documents it. */
export function ShortcutsDialog({ onClose }: ShortcutsDialogProps) {
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  // Portaled to document.body -- same fix as SettingsModal (see its
  // docstring) and ConfirmDialog.
  return createPortal(
    <div className={`fixed inset-0 z-50 flex items-center justify-center bg-black/60 ${DIALOG_INSET_CLASS}`} onClick={onClose}>
      <div
        className="w-[min(420px,100vw-2rem)] rounded-[14px] border border-[var(--border)] bg-[var(--panel-bg)] p-4 shadow-[var(--shadow)]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-3 flex items-center justify-between">
          <div className="text-sm font-medium">{copy("shortcuts")}</div>
          <button
            type="button"
            aria-label={copy("close")}
            className="flex h-6 w-6 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
            onClick={onClose}
          >
            <CloseIcon className="h-3.5 w-3.5" />
          </button>
        </div>
        <div className="flex flex-col gap-4">
          {GROUPS.map((group) => (
            <div key={group.label}>
              <div className="mb-1.5 text-xs font-medium tracking-wide text-[var(--muted)]">{copy(group.label).toUpperCase()}</div>
              <div className="flex flex-col gap-1.5">
                {group.shortcuts.map((s, i) => (
                  <div key={i} className="flex items-center justify-between gap-3 text-sm">
                    <span className="text-[var(--muted)]">{copy(s.description)}</span>
                    <span className="flex shrink-0 items-center gap-1">
                      {s.keys.map((k, ki) => (
                        <kbd
                          key={ki}
                          className="rounded-md border border-[var(--border)] bg-[var(--card-bg)] px-1.5 py-0.5 font-mono text-xs"
                        >
                          {k}
                        </kbd>
                      ))}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>,
    document.body,
  );
}
