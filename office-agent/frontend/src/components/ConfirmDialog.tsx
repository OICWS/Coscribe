import { copy } from "../lib/onboardingCopy";
import { useId, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { DIALOG_INSET_CLASS } from "../lib/titleBar";
import { ModalDialog, useInModal } from "./ModalDialog";

interface ConfirmDialogProps {
  title: string;
  description: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  onCancel: () => void;
  onConfirm: () => void;
  /** "neutral" for a confirm that destroys nothing (an acknowledgement). */
  tone?: "danger" | "neutral";
  modal?: boolean;
}

/** Shared styled confirm dialog -- matches SettingsModal's overlay/card
 * convention. Replaces the mix of window.confirm() (unstyled, looks like
 * the browser interrupted the app) and, in one case, no confirmation at
 * all that had accumulated across the various delete actions. */
export function ConfirmDialog({
  title,
  description,
  confirmLabel = copy("delete"),
  cancelLabel = copy("cancel"),
  onCancel,
  onConfirm,
  tone = "danger",
  modal = false,
}: ConfirmDialogProps) {
  const titleId = useId();
  const inModal = useInModal() || modal;
  const Frame = inModal ? ModalDialog : "div";
  // Portaled to document.body -- same fix, same reason as SettingsModal's
  // own (see its docstring): a modal rendered in place, deep in App's
  // tree, could end up painted under a sibling panel despite z-index math
  // saying otherwise.
  return createPortal(
    <Frame
      className={`fixed inset-0 z-50 flex items-center justify-center bg-black/60 ${DIALOG_INSET_CLASS}`}
      aria-labelledby={inModal ? titleId : undefined}
      onClick={onCancel}
      onCancel={inModal ? onCancel : undefined}
      onKeyDown={inModal ? event => { if (event.key === "Escape" && !event.nativeEvent.isComposing) { event.preventDefault(); event.stopPropagation(); onCancel(); } } : undefined}
    >
      <div
        role={inModal ? undefined : "dialog"}
        aria-modal={inModal ? undefined : "true"}
        aria-labelledby={inModal ? undefined : titleId}
        className="w-[min(360px,100vw-2rem)] rounded-[14px] border border-[var(--border)] bg-[var(--panel-bg)] p-4 shadow-[var(--shadow)]"
        onClick={(e) => e.stopPropagation()}
      >
        <div id={titleId} className="mb-1 text-sm font-medium">
          {title}
        </div>
        <div className="mb-4 text-sm text-[var(--muted)]">{description}</div>
        <div className="flex justify-end gap-2">
          <button
            type="button"
            className="rounded-md border border-[var(--border)] px-3 py-1.5 text-sm hover:bg-[var(--card-bg)]"
            onClick={onCancel}
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            className={
              tone === "danger"
                ? "rounded-md bg-red-600 px-3 py-1.5 text-sm text-white hover:bg-red-700"
                : "rounded-md bg-[var(--primary)] px-3 py-1.5 text-sm text-[var(--primary-fg)] hover:bg-[var(--primary-hover)]"
            }
            onClick={onConfirm}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </Frame>,
    document.body,
  );
}
