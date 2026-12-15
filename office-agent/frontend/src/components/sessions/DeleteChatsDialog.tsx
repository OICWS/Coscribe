import { useEffect, useState } from "react";
import { getOwnFiles, type OwnFile } from "../../lib/rest";
import { threadLabel } from "../../lib/threadStatus";
import type { ThreadSummary } from "../../types/session";
import { ConfirmDialog } from "../ConfirmDialog";

const TRASH_FILES_KEY = "coscribe.deleteChatFiles";

/** The files the chats made or were given that are theirs alone; null while they are read. */
function useOwnFiles(targets: ThreadSummary[]) {
  const [files, setFiles] = useState<{ items: OwnFile[]; revisions: Record<string, string> } | null>(null);
  const ids = targets.map((t) => t.thread_id).join("\n");
  useEffect(() => {
    let current = true;
    void Promise.all(
      ids.split("\n").map((id) => getOwnFiles(id).then((r) => ({ id, ...r }), () => ({ id, files: [], revision: "" }))),
    ).then((lists) => {
      if (current) setFiles({
        items: lists.flatMap((list) => list.files),
        revisions: Object.fromEntries(lists.map((list) => [list.id, list.revision])),
      });
    });
    return () => {
      current = false;
    };
  }, [ids]);
  return files;
}

export function DeleteChatsDialog({
  targets,
  onCancel,
  onConfirm,
}: {
  targets: ThreadSummary[];
  onCancel: () => void;
  onConfirm: (revisions: Record<string, string>) => void;
}) {
  const many = targets.length > 1;
  const listing = useOwnFiles(targets);
  const files = listing?.items ?? null;
  const [trashFiles, setTrashFiles] = useState(() => localStorage.getItem(TRASH_FILES_KEY) === "1");
  const choose = (on: boolean) => {
    setTrashFiles(on);
    localStorage.setItem(TRASH_FILES_KEY, on ? "1" : "0");
  };
  const count = files?.length ?? 0;
  return (
    <ConfirmDialog
      title={many ? `Delete ${targets.length} chats?` : "Delete chat?"}
      description={
        <>
          {many ? (
            <span className="block">{targets.length} chats and their history will be permanently removed.</span>
          ) : (
            <span className="block truncate" title={threadLabel(targets[0])}>
              "{threadLabel(targets[0])}" and its history will be permanently removed.
            </span>
          )}
          {files === null ? (
            <span className="mt-3 block text-xs">Looking for files from {many ? "these chats" : "this chat"}…</span>
          ) : count === 0 ? (
            <span className="mt-3 block text-xs">Files in your folders are kept.</span>
          ) : (
            <span className="mt-3 block text-[var(--fg)]">
              <label className="flex items-start gap-2">
                <input
                  type="checkbox"
                  className="mt-0.5"
                  checked={trashFiles}
                  onChange={(e) => choose(e.target.checked)}
                />
                <span>
                  Also move {count === 1 ? "the file" : `the ${count} files`} {many ? "these chats" : "this chat"}{" "}
                  created or uploaded to the Recycle Bin
                </span>
              </label>
              <details className="mt-1.5 pl-6 text-xs text-[var(--muted)]">
                <summary className="cursor-pointer">Show {count === 1 ? "file" : "files"}</summary>
                <ul className="mt-1 max-h-32 overflow-y-auto">
                  {files.map((f) => (
                    <li key={f.absolute_path} className="truncate" title={f.absolute_path}>
                      {f.path}
                    </li>
                  ))}
                </ul>
              </details>
            </span>
          )}
        </>
      }
      onCancel={onCancel}
      onConfirm={() => onConfirm(trashFiles && count > 0 && listing ? listing.revisions : {})}
    />
  );
}
