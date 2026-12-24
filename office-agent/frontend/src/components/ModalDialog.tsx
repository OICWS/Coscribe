import { useLayoutEffect, useRef, type ComponentPropsWithoutRef, type KeyboardEvent } from "react";

/** A full-window layer in the browser's own modal dialog: the page behind takes no key or click, Tab
 * stays inside, Escape asks to close (`onCancel`) and the focus goes back to what opened it. */
export function ModalDialog({ children, className, ...props }: ComponentPropsWithoutRef<"dialog">) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    // Closed before unmount, or the browser has no opener to hand the focus back to.
    dialog.showModal();
    return () => dialog.close();
  }, []);

  const cycleFocus = (event: KeyboardEvent<HTMLDialogElement>) => {
    if (event.key !== "Tab") return;
    const stops = event.currentTarget.querySelectorAll<HTMLElement>("button:enabled, [tabindex='0']");
    const first = stops[0];
    const last = stops[stops.length - 1];
    if (document.activeElement === (event.shiftKey ? first : last)) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus({ preventScroll: true });
    }
  };

  return (
    <dialog
      {...props}
      ref={ref}
      className={`${className} m-0 h-full w-full max-h-none max-w-none border-0 text-inherit backdrop:bg-transparent`}
      onKeyDown={cycleFocus}
    >
      {children}
    </dialog>
  );
}
