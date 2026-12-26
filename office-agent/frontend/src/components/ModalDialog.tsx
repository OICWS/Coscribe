import { createContext, useContext, useLayoutEffect, useRef, type ComponentPropsWithoutRef, type KeyboardEvent } from "react";

const InModal = createContext(false);

/** Whether this renders in a modal dialog. A layer over one has to be modal too: outside the browser's
 * top layer it would sit under the dialog, out of reach. */
export const useInModal = () => useContext(InModal);

/** What Tab stops at. */
const STOPS = ["button:enabled", "input:enabled", "select:enabled", "textarea:enabled", "a[href]", "[tabindex='0']"]
  .map((stop) => `${stop}:not([tabindex='-1'])`).join();

/** A full-window layer in the browser's own modal dialog: the page behind takes no key or click, Tab
 * stays inside, Escape asks to close (`onCancel`) and the focus goes back to what opened it. */
export function ModalDialog({ children, className, onCancel, onKeyDown, ...props }: ComponentPropsWithoutRef<"dialog">) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    // Closed before unmount, or the browser has no opener to hand the focus back to.
    dialog.showModal();
    return () => dialog.close();
  }, []);

  const cycleFocus = (event: KeyboardEvent<HTMLDialogElement>) => {
    onKeyDown?.(event);
    if (event.key !== "Tab" || event.defaultPrevented) return;
    // A tab that is not shown keeps its fields in the page.
    const stops = [...event.currentTarget.querySelectorAll<HTMLElement>(STOPS)].filter((stop) => stop.checkVisibility?.() ?? true);
    const first = stops[0];
    const last = stops[stops.length - 1];
    if (last && document.activeElement === (event.shiftKey ? first : last)) {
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
      // React also passes on the cancel of a dialog or a file picker inside this one.
      onCancel={(event) => event.target === event.currentTarget && onCancel?.(event)}
    >
      <InModal value>{children}</InModal>
    </dialog>
  );
}
