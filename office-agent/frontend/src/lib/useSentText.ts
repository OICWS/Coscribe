import { useState } from "react";

/** Text typed to be sent once. It leaves the box when it is stored, not when it is sent: a failed
 * send keeps it, and so does what was typed over it in the meantime. */
export function useSentText() {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const send = async (store: (text: string) => Promise<boolean>): Promise<boolean> => {
    const sent = text.trim();
    if (!sent || sending) return false;
    setSending(true);
    const stored = await store(sent).catch(() => false);
    setSending(false);
    if (stored) setText((now) => (now.trim() === sent ? "" : now));
    return stored;
  };
  return { text, setText, sending, send };
}
