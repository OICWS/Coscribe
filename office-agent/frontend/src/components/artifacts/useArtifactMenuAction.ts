import { useEffect, useRef, useState } from "react";

/** The popup closes as soon as an entry is picked. Keep its action owner alive
 * until the request finishes and any refusal has actually been dismissed. */
export function useArtifactMenuAction(onClose: () => void) {
  const [menuOpen, setMenuOpen] = useState(true);
  const [dialog, setDialog] = useState<"rename" | "delete" | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const inFlight = useRef(false);

  useEffect(() => {
    if (!menuOpen && !dialog && !pending && failure === null) onClose();
  }, [menuOpen, dialog, pending, failure, onClose]);

  const run = async <T,>(job: () => Promise<T>, done: (value: T) => void) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setPending(true);
    setDialog(null);
    let value: T;
    try {
      value = await job();
    } catch (error) {
      setFailure(error instanceof Error ? error.message : String(error));
      return;
    } finally {
      inFlight.current = false;
      setPending(false);
    }
    done(value);
  };

  return { menuOpen, closeMenu: () => setMenuOpen(false), dialog, setDialog, failure, dismiss: () => setFailure(null), run };
}
