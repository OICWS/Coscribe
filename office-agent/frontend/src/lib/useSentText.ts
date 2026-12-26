import { useEffect, useRef, useState } from "react";

/** Text typed to be sent once. It leaves the box when it is stored, not when it is sent: a failed
 * send keeps it, and so does what was typed over it in the meantime. `send` answers whether the box
 * can close: its text is stored, it is still on screen, and nothing newer was typed. */
export function useSentText() {
  const [text, setShown] = useState("");
  const latest = useRef("");
  const open = useRef(false);
  useEffect(() => {
    open.current = true;
    return () => void (open.current = false);
  }, []);
  const setText = (next: string) => {
    latest.current = next;
    setShown(next);
  };
  const [sending, setSending] = useState(false);
  const send = async (store: (text: string) => Promise<boolean>): Promise<boolean> => {
    const sent = text.trim();
    if (!sent || sending) return false;
    setSending(true);
    const stored = await store(sent).catch(() => false);
    setSending(false);
    if (!stored || latest.current.trim() !== sent) return false;
    setText("");
    return open.current;
  };
  return { text, setText, sending, send };
}
