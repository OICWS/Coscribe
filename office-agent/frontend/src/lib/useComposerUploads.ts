import { useRef, useState } from "react";
import { chat } from "./chatCopy";
import { uploadFile } from "./rest";

// Images and files share this limit: both are file attachments, which pasted text isn't.
const MAX_ATTACHED_FILES = 5;

function readDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = () => reject(reader.error ?? new Error(file.name));
    reader.readAsDataURL(file);
  });
}

/** Files on their way into the message box. `uploading` names the ones that are not attached yet:
 * the message waits for them, or it would leave without a file the person already chose. */
export function useComposerUploads(
  threadId: string,
  attached: number,
  onLocalError: (message: string) => void,
  addImage: (image: { name: string; dataUrl: string; path?: string }) => void,
  addFile: (file: { name: string; path: string }) => void,
) {
  const [uploading, setUploading] = useState<string[]>([]);
  // Several files dropped together all start before the box renders again.
  const inFlight = useRef<string[]>([]);
  const track = (names: string[]) => {
    inFlight.current = names;
    setUploading(names);
  };

  const attach = async (file: File, pasted: boolean) => {
    if (file.type.startsWith("image/")) {
      const [dataUrl, saved] = await Promise.all([
        readDataUrl(file),
        uploadFile(file, threadId, pasted).catch(() => null),
      ]);
      addImage({ name: file.name, dataUrl, path: saved && !("error" in saved) ? saved.path : undefined });
      return;
    }
    const result = await uploadFile(file, threadId);
    if ("error" in result) onLocalError(chat("attachFailure", { file: file.name, reason: result.error }));
    else addFile({ name: file.name, path: result.path });
  };

  const choose = async (file: File, pasted = false) => {
    if (attached + inFlight.current.length >= MAX_ATTACHED_FILES) {
      onLocalError(`Up to ${MAX_ATTACHED_FILES} attachments at a time -- remove one first.`);
      return;
    }
    track([...inFlight.current, file.name]);
    try {
      await attach(file, pasted);
    } catch (error) {
      onLocalError(chat("attachFailure", { file: file.name, reason: error instanceof Error ? error.message : String(error) }));
    } finally {
      const at = inFlight.current.indexOf(file.name);
      track(inFlight.current.filter((_, i) => i !== at));
    }
  };

  return { uploading, choose };
}
