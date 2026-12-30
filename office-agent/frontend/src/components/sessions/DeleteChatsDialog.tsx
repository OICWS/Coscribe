import { readStored, writeStored } from "../../lib/storage";
import { formatNumber } from "../../lib/i18n";
import { navCopy } from "../../lib/navigationCopy";
import { useEffect, useState } from "react";
import { getOwnFiles, type OwnFile } from "../../lib/rest";
import { threadLabel } from "../../lib/threadStatus";
import type { ThreadSummary } from "../../types/session";
import { ConfirmDialog } from "../ConfirmDialog";
import { ToggleRow } from "../ToggleSwitch";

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
  const [trashFiles, setTrashFiles] = useState(() => readStored(TRASH_FILES_KEY) === "1");
  const choose = (on: boolean) => {
    setTrashFiles(on);
    writeStored(TRASH_FILES_KEY, on ? "1" : "0");
  };
  const count = files?.length ?? 0;
  return (
    <ConfirmDialog
      confirmLabel={navCopy("delete")}
      cancelLabel={navCopy("cancel")}
      title={many ? navCopy("deleteChats", { amount: formatNumber(targets.length) }) : navCopy("deleteChat")}
      description={
        <>
          {many ? (
            <span className="block">{navCopy("removeChats", { amount: formatNumber(targets.length) })}</span>
          ) : (
            <span className="block truncate" title={threadLabel(targets[0])}>
              {navCopy("removeChat", { name: threadLabel(targets[0]) })}
            </span>
          )}
          {files === null ? (
            <span className="mt-3 block text-xs">{navCopy(many ? "lookingMany" : "lookingOne")}</span>
          ) : count === 0 ? (
            <span className="mt-3 block text-xs">{navCopy("kept")}</span>
          ) : (
            <span className="mt-3 block text-[var(--fg)]">
              <ToggleRow
                label={navCopy(many ? "trashMany" : "trashOne", { count, amount: formatNumber(count) })}
                on={trashFiles}
                onChange={choose}
              />
              <details className="mt-1.5 text-xs text-[var(--muted)]">
                <summary className="cursor-pointer">{navCopy("showFiles", { count })}</summary>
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
