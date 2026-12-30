import { useEffect, useState } from "react";
import { splitAttachedFiles } from "../../../lib/attachments";
import { getThreads } from "../../../lib/rest";
import { formatBytes, getUploads, recycleUploads, type Cleared, type Upload } from "../../../lib/storagePlaces";
import { refusal, st } from "../../../lib/storageCopy";
import { Checkbox } from "../../Checkbox";
import { SettingsDialog } from "../SettingsDialog";
import { secondaryButtonClass } from "../SettingRow";
import { ListSkeleton } from "../../Skeleton";

const isUnused = (file: Upload) => file.chats.length === 0 && file.tasks.length === 0;

function usedBy(file: Upload, titles: Map<string, string>): string {
  if (isUnused(file)) return st("unused");
  const names = [...file.chats.map((id) => titles.get(id) ?? id), ...file.tasks.map((name) => st("aTask", { name }))];
  const shown = names.slice(0, 2).join(", ");
  return names.length > 2 ? st("usedMore", { names: shown, count: names.length - 2 }) : st("usedIn", { names: shown });
}

function useUploads() {
  const [files, setFiles] = useState<Upload[] | null>(null);
  const [titles, setTitles] = useState(new Map<string, string>());
  const [unknown, setUnknown] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    getUploads(signal).then((found) => !signal.aborted && setFiles(found), () => !signal.aborted && setUnknown(true));
    getThreads().then((threads) => !signal.aborted && setTitles(new Map(threads.map((thread) => [thread.thread_id, splitAttachedFiles(thread.preview ?? "").text.trim() || thread.thread_id]))), () => undefined);
    return () => controller.abort();
  }, [attempt]);
  return { files, titles, unknown, reload: () => setAttempt((n) => n + 1) };
}

function said(done: Cleared): string {
  const moved = done.files > 0 ? st("recycled", { count: done.files, size: formatBytes(done.freed) }) : "";
  return [moved, done.left > 0 ? st("notMoved", { count: done.left }) : ""].filter(Boolean).join(" ");
}

function UploadRow({ file, by, picked, disabled, onPick }: { file: Upload; by: string; picked: boolean; disabled: boolean; onPick: (on: boolean) => void }) {
  return (
    <li>
      <label className="flex cursor-pointer items-center gap-3 py-2.5">
        <Checkbox checked={picked} disabled={disabled} onChange={onPick} />
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="truncate text-sm" title={file.path}>{file.name}</span>
          <span className="truncate text-[13px] text-[var(--muted)]" title={by}>{by}</span>
          <span className="truncate font-mono text-xs text-[var(--muted)]" title={file.workspace}>{file.workspace}</span>
        </span>
        <span className="shrink-0 text-sm tabular-nums text-[var(--muted)]">{formatBytes(file.size)}</span>
      </label>
    </li>
  );
}

/** The uploaded files with the conversations that use each, to move some to the Recycle Bin. */
export function UploadsDialog({ onClose, onMoved }: { onClose: () => void; onMoved: () => void }) {
  const { files, titles, unknown, reload } = useUploads();
  const [picked, setPicked] = useState(new Set<string>());
  const [moving, setMoving] = useState(false);
  const [note, setNote] = useState("");
  const chosen = files?.filter((file) => picked.has(file.path)) ?? [];
  const pick = (path: string, on: boolean) =>
    setPicked((old) => {
      const next = new Set(old);
      if (on) next.add(path);
      else next.delete(path);
      return next;
    });
  const move = () => {
    setMoving(true);
    setNote("");
    recycleUploads(chosen)
      .then((done) => {
        setNote(said(done));
        setPicked(new Set());
        reload();
        onMoved();
      }, (error: unknown) => setNote(refusal(error, st("moveFailed"))))
      .finally(() => setMoving(false));
  };
  return (
    <SettingsDialog title={st("uploadsTitle")} description={st("uploadsAbout")} onClose={onClose}>
      {unknown && <p role="alert" className="py-2 text-sm">{st("uploadsUnknown")}</p>}
      {!files && !unknown && (
        <>
          <p className="py-2 text-sm text-[var(--muted)]">{st("uploadsLoading")}</p>
          <ListSkeleton label={st("uploadsLoading")} rows={4} />
        </>
      )}
      {files?.length === 0 && <p className="py-2 text-sm text-[var(--muted)]">{st("uploadsNone")}</p>}
      {files && files.length > 0 && !unknown && (
        <>
          <div className="sticky top-0 z-10 flex flex-wrap items-center gap-2 bg-[var(--panel-bg)] py-2">
            <button type="button" className={secondaryButtonClass} disabled={moving || !files.some(isUnused)} onClick={() => setPicked(new Set(files.filter(isUnused).map((file) => file.path)))}>
              {st("selectUnused")}
            </button>
            <button type="button" className={secondaryButtonClass} disabled={moving || chosen.length === 0} onClick={move}>
              {moving ? st("moving") : st("recycle", { count: chosen.length })}
            </button>
          </div>
          <ul className="divide-y divide-[var(--border)]">
            {files.map((file) => (
              <UploadRow key={file.path} file={file} by={usedBy(file, titles)} picked={picked.has(file.path)} disabled={moving} onPick={(on) => pick(file.path, on)} />
            ))}
          </ul>
        </>
      )}
      <p role="status" className="pt-2 text-sm">{note}</p>
    </SettingsDialog>
  );
}
