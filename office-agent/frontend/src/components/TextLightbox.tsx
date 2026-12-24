import { chat } from "../lib/chatCopy";
import { DIALOG_INSET_CLASS } from "../lib/titleBar";
import { ModalDialog } from "./ModalDialog";

/** Full-content click-to-preview overlay for a pasted-text attachment --
 * same overlay/click-outside-to-close convention as AttachmentDialog, just for
 * plain text too long to read inline (the composer's pending-paste chip).
 * Escape or a click on the backdrop closes it; a click inside the text box does
 * not, so the text stays selectable/copyable without accidentally dismissing it. */
export function TextLightbox({ text, onClose }: { text: string; onClose: () => void }) {
  return (
    <ModalDialog
      aria-label={chat("paste")}
      className={`fixed inset-0 z-50 flex items-center justify-center bg-black/70 ${DIALOG_INSET_CLASS}`}
      onClick={onClose}
      onCancel={onClose}
    >
      {/* A stop for the keyboard, so the arrow keys scroll the text. */}
      <div
        tabIndex={0}
        className="max-h-full w-full max-w-2xl overflow-y-auto rounded-lg bg-[var(--bg)] p-4 text-sm text-[var(--fg)] shadow-[var(--shadow)] outline-none"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="whitespace-pre-wrap">{text}</div>
      </div>
    </ModalDialog>
  );
}
