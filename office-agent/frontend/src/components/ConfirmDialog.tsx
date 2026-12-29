import { copy } from "../lib/onboardingCopy";
import { useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { DIALOG_INSET_CLASS } from "../lib/titleBar";
import { CloseIcon } from "./icons";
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
  /** Explain the scope of an action and how to reverse it. */
  details?: { icon: ReactNode; closeLabel: string; hint: ReactNode };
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
  details,
}: ConfirmDialogProps) {
  const titleId = useId();
  const detailId = useId();
  const cancel = useRef<HTMLButtonElement>(null);
  const explained = !!details;
  const inModal = useInModal() || modal || explained;
  useLayoutEffect(() => {
    if (explained) cancel.current?.focus();
  }, [explained]);
  const Frame = inModal ? ModalDialog : "div";
  // Portaled to document.body -- same fix, same reason as SettingsModal's
  // own (see its docstring): a modal rendered in place, deep in App's
  // tree, could end up painted under a sibling panel despite z-index math
  // saying otherwise.
  return createPortal(
    <Frame
      className={`fixed inset-0 z-50 flex items-center justify-center ${explained ? "bg-black/30 backdrop-blur-[2px]" : "bg-black/60"} ${DIALOG_INSET_CLASS}`}
      aria-labelledby={inModal ? titleId : undefined}
      aria-describedby={explained ? detailId : undefined}
      onClick={onCancel}
      onCancel={inModal ? onCancel : undefined}
      onKeyDown={inModal ? event => { if (event.key === "Escape" && !event.nativeEvent.isComposing) { event.preventDefault(); event.stopPropagation(); onCancel(); } } : undefined}
    >
      <div
        role={inModal ? undefined : "dialog"}
        aria-modal={inModal ? undefined : "true"}
        aria-labelledby={inModal ? undefined : titleId}
        className={explained
          ? "w-full max-w-[428px] max-h-full overflow-y-auto rounded-[20px] border border-[var(--panel-edge)] bg-[var(--panel-bg)] p-6 shadow-[0_18px_64px_rgba(0,0,0,0.18)]"
          : "w-[min(360px,100vw-2rem)] rounded-[14px] border border-[var(--border)] bg-[var(--panel-bg)] p-4 shadow-[var(--shadow)]"}
        onClick={(e) => e.stopPropagation()}
      >
        {details ? (
          <>
            <div className="flex items-center gap-3">
              <span aria-hidden="true" className="grid size-9 shrink-0 place-items-center rounded-full bg-[var(--accent-soft)] text-[var(--accent-ink)]">
                {details.icon}
              </span>
              <h2 id={titleId} className="min-w-0 flex-1 text-[19px] font-semibold leading-6 tracking-[-0.02em]">{title}</h2>
              <button
                type="button"
                aria-label={details.closeLabel}
                className="-mr-1 grid size-8 shrink-0 place-items-center rounded-lg text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
                onClick={onCancel}
              >
                <CloseIcon className="size-4" />
              </button>
            </div>
            <div id={detailId} className="mb-6 mt-4">
              <div className="text-pretty text-[15px] leading-6">{description}</div>
              <div className="mt-2 flex items-start gap-2 text-sm leading-5 text-[color-mix(in_srgb,var(--fg)_72%,transparent)]">{details.hint}</div>
            </div>
          </>
        ) : (
          <>
            <div id={titleId} className="mb-1 text-sm font-medium">{title}</div>
            <div className="mb-4 text-sm text-[var(--muted)]">{description}</div>
          </>
        )}
        <div className={explained ? "flex flex-wrap justify-end gap-2.5" : "flex justify-end gap-2"}>
          <button
            ref={cancel}
            type="button"
            className={explained
              ? "min-h-9 rounded-[10px] border border-[var(--border)] px-4 py-2 text-sm font-medium hover:bg-[var(--card-bg)]"
              : "rounded-md border border-[var(--border)] px-3 py-1.5 text-sm hover:bg-[var(--card-bg)]"}
            onClick={onCancel}
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            className={`${explained ? "min-h-9 rounded-[10px] px-4 py-2 font-medium" : "rounded-md px-3 py-1.5"} text-sm ${tone === "danger"
              ? "bg-red-600 text-white hover:bg-red-700"
              : "bg-[var(--primary)] text-[var(--primary-fg)] hover:bg-[var(--primary-hover)]"}`}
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
