import { chat } from "../lib/chatCopy";
import { useEffect, useEffectEvent, useRef, useState, type ReactNode } from "react";
import { KINDS } from "../lib/artifacts";
import { copyImage } from "../lib/copyImage";
import { getDoc } from "../lib/docFile";
import { filesPending, kindName, scriptFiles } from "../lib/fileMentions";
import { changedWhen, closeKey, folderOf, isImageFile, madeOutputs, sentPaths, titleOf, type MadeOutput } from "../lib/madeOutputs";
import { getThreadActivity, openThreadFile, setThreadMeta, threadFileDownloadUrl, threadFileUrl } from "../lib/rest";
import { readStored, writeStored } from "../lib/storage";
import { isDocMarkdown, isDocx, isXlsx } from "../lib/viewers";
import { groupTurns } from "../lib/transcriptGrouping";
import type { LogItem } from "../state/reducer";
import type { ActivityFile, ThreadActivity } from "../types/session";
import { KindIcon } from "./artifacts";
import { FolderIcon } from "./icons";
import { ImageGallery } from "./ImageGallery";
import { FileIcon, FileSheetIcon } from "./files";
import type { Notice } from "./NoticeStack";

const CLOSED_KEY = "coscribe.closedOutputNotices";
const REFRESH_DEBOUNCE_MS = 400;

const EXTERNAL_COLOURS: Record<string, string> = {
  Excel: "var(--file-sheet)",
  CSV: "var(--file-sheet)",
  PDF: "var(--file-pdf)",
  Word: "var(--file-doc)",
  PowerPoint: "var(--file-slides)",
};

// A sent file is the task's result, told apart from the drafts and sources beside it.
const result = (output: MadeOutput) => (output.sent ? [chat("result")] : []);

const imageSrc = (threadId: string, file: ActivityFile) =>
  `${threadFileUrl(threadId, file.path)}&v=${encodeURIComponent(file.modified_at ?? "")}`;

function downloadFile(threadId: string, file: ActivityFile) {
  const link = document.createElement("a");
  link.href = threadFileDownloadUrl(threadId, file.path);
  link.download = file.name;
  link.click();
}

function useClosed(threadId: string) {
  const [closed, setClosed] = useState<Set<string>>(() => {
    try {
      return new Set(JSON.parse(readStored(CLOSED_KEY) ?? "[]") as string[]);
    } catch {
      return new Set();
    }
  });
  const close = (files: ActivityFile[]) => {
    const keys = files.map((file) => closeKey(threadId, file));
    void setThreadMeta(threadId, { closed_outputs: Object.fromEntries(files.map((file) => [file.path, file.modified_at ?? ""])) }).catch(() => undefined);
    setClosed((prev) => {
      const next = new Set([...prev, ...keys]);
      writeStored(CLOSED_KEY, JSON.stringify([...next].slice(-200)));
      return next;
    });
  };
  return [closed, close] as const;
}

/** The Markdown files among the outputs that the server reads as Docs: a notes file the model
 * wrote is not a document to offer. */
function useDocs(threadId: string, outputs: ActivityFile[]): Set<string> {
  const [docs, setDocs] = useState<Set<string>>(new Set());
  const asked = useRef(new Set<string>());
  useEffect(() => {
    for (const file of outputs) {
      const key = `${threadId}\u0000${file.path}\u0000${file.modified_at ?? ""}`;
      if (!isDocMarkdown(file.path) || asked.current.has(key)) continue;
      asked.current.add(key);
      getDoc(threadId, file.path).then(
        () => setDocs((prev) => new Set(prev).add(`${threadId}\u0000${file.path}`)),
        () => undefined,
      );
    }
  }, [threadId, outputs]);
  return new Set([...docs].filter((key) => key.startsWith(`${threadId}\u0000`)).map((key) => key.slice(threadId.length + 1)));
}

const NONE: ActivityFile[] = [];

/** What the conversation made, fetched after the turn settles, with when it was
 * fetched to say how long ago each file changed. */
function useOutputs(threadId: string, refreshKey: string, turnInFlight: boolean, items: LogItem[]) {
  const [fetched, setFetched] = useState({ threadId: "", outputs: NONE, references: NONE, sent: [] as string[], at: new Date(0) });
  const request = useRef(0);
  const snapshot = useEffectEvent((activity: ThreadActivity) => {
    // Only the turn with an explicit handoff excludes its intermediate script files.
    const working = new Set<string>();
    for (const turn of groupTurns(items)) {
      const sent = sentPaths(turn.items);
      for (const call of turn.items) {
        if ((call.kind !== "tool" && call.kind !== "approval") || call.isError) continue;
        if (call.toolName !== "RunPython" && call.toolName !== "RunNode") continue;
        for (const path of scriptFiles(call.result)) {
          if (sent.length) working.add(path);
          else working.delete(path);
        }
      }
      for (const path of sent) working.delete(path);
    }
    const open = (file: ActivityFile) => activity.closed_outputs?.[file.path] !== (file.modified_at ?? "");
    setFetched({
      threadId,
      outputs: activity.outputs.filter((file) => !file.presentation_source && !working.has(file.path) && open(file)),
      references: activity.references.filter(open),
      sent: sentPaths(items),
      at: new Date(),
    });
  });
  useEffect(() => {
    const mine = ++request.current;
    // A live snapshot can include an unedited copy or files that only exist during a check.
    if (turnInFlight) return;
    const timer = window.setTimeout(() => {
      getThreadActivity(threadId).then(
        (activity) => mine === request.current && snapshot(activity),
        () => undefined,
      );
    }, REFRESH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [threadId, refreshKey, turnInFlight]);
  return fetched.threadId === threadId ? fetched : { outputs: NONE, references: NONE, sent: [], at: fetched.at };
}

interface OutputActions {
  /** Shows a file in its panel; false when the app can't show it. */
  view: (path: string) => boolean;
}

/** The documents, decks, designs, pictures and files the conversation made, each a notice above
 * the message box until the person closes it; a file changed again comes back. Gives the picture
 * viewer to render beside the notices too. */
export function useOutputNotices(
  threadId: string,
  refreshKey: string,
  turnInFlight: boolean,
  items: LogItem[],
  on: OutputActions,
): { notices: Notice[]; overlay: ReactNode } {
  const { outputs, references, sent, at: now } = useOutputs(threadId, refreshKey, filesPending(items, turnInFlight), items);
  const docs = useDocs(threadId, outputs);
  const [closed, close] = useClosed(threadId);
  const [gallery, setGallery] = useState<{ files: ActivityFile[]; index: number } | null>(null);
  const [copied, setCopied] = useState<string | null>(null);

  const open = (file: ActivityFile) => { if (!on.view(file.path)) void openThreadFile(threadId, file.path, false); };
  const copy = (file: ActivityFile) => {
    copyImage(imageSrc(threadId, file)).then(() => {
      setCopied(file.path);
      window.setTimeout(() => setCopied((path) => (path === file.path ? null : path)), 1500);
    }, () => undefined);
  };

  const notices: Notice[] = [];
  const made = madeOutputs(outputs, docs, sent, references)
    .map((output): MadeOutput | null => {
      if (output.kind !== "images") return closed.has(closeKey(threadId, output.file)) ? null : output;
      const files = output.files.filter((file) => !closed.has(closeKey(threadId, file)));
      return files.length ? { ...output, files } : null;
    })
    .filter((output): output is MadeOutput => output !== null);

  for (const output of made.reverse()) {
    if (output.kind === "artifact") {
      const { file, artifact } = output;
      const when = changedWhen(file.modified_at, now);
      notices.push({
        id: `made:${file.path}`,
        icon: <KindIcon kind={artifact} className="h-4 w-4" style={{ color: KINDS[artifact].colour }} />,
        title: titleOf(file.name),
        plainTitle: true,
        detail: [...result(output), kindName(artifact), file.action === "created" ? `${chat("newFile")}${when ? ` · ${when}` : ""}` : file.action === "read" ? "" : chat("updated", { when }).trim()].filter(Boolean).join(" · "),
        onOpen: () => open(file),
        openTitle: chat("open", { file: file.name }),
        actions: [],
        onDismiss: () => close([file]),
      });
    } else if (output.kind === "images") {
      const { files } = output;
      const first = files[0];
      const folder = folderOf(first.path);
      const one = files.length === 1;
      notices.push({
        id: output.sent ? `made:${first.path}` : "made:images",
        icon: null,
        thumbnails: files.map((file) => imageSrc(threadId, file)),
        title: one ? first.name : chat("pictures", { count: files.length }),
        plainTitle: true,
        detail: [...result(output), folder ? chat("folderName", { folder }) : "", changedWhen(first.modified_at, now)].filter(Boolean).join(" · "),
        onOpen: () => setGallery({ files, index: 0 }),
        openTitle: one ? chat("viewFile", { name: first.name }) : chat("viewPictures"),
        actions: one
          ? [{ label: copied === first.path ? chat("copied") : chat("copy"), title: chat("picture"), onClick: () => copy(first) }]
          : [{ label: chat("viewAll"), onClick: () => setGallery({ files, index: 0 }) }],
        onDismiss: () => close(files),
      });
    } else {
      const { file, type } = output;
      const folder = folderOf(file.path);
      notices.push({
        id: `made:${file.path}`,
        icon: type === "Excel" || type === "CSV"
          ? <FileSheetIcon className="h-4 w-4" style={{ color: EXTERNAL_COLOURS[type] }} />
          : <FileIcon className="h-4 w-4" style={{ color: EXTERNAL_COLOURS[type] }} />,
        title: file.name,
        onOpen: (isXlsx(file.path) || isDocx(file.path)) ? () => open(file) : undefined,
        openTitle: chat("previewFile", { name: file.name }),
        detail: [...result(output), type, folder].filter(Boolean).join(" · "),
        plainDetail: true,
        actions: [
          file.openable
            ? { label: isDocx(file.path) ? chat("word") : isXlsx(file.path) ? chat("excel") : chat("openAction"),
                title: chat("openProgram"), onClick: () => void openThreadFile(threadId, file.path, false) }
            : { label: chat("download"), onClick: () => downloadFile(threadId, file) },
          { label: "Show in folder", icon: <FolderIcon className="h-4 w-4" />, onClick: () => void openThreadFile(threadId, file.path, true) },
        ],
        onDismiss: () => close([file]),
      });
    }
  }

  const overlay = gallery && (
    <ImageGallery
      images={gallery.files.filter((file) => isImageFile(file.path)).map((file) => ({ name: file.name, src: imageSrc(threadId, file) }))}
      start={gallery.index}
      onClose={() => setGallery(null)}
    />
  );
  return { notices, overlay };
}
