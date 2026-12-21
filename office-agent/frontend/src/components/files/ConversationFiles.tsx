import { useEffect, useState } from "react";
import { getThreadActivity } from "../../lib/rest";
import { refKey, sameRef, workspaceFileRef, type FileRef, type WorkspaceRoot } from "../../lib/workspaceFiles";
import type { ActivityFile, ThreadActivity } from "../../types/session";
import { ListSkeleton } from "../Skeleton";

type FileAction = NonNullable<ActivityFile["action"]>;
const labels: Record<FileAction, string> = { created: "Created", edited: "Edited", read: "Read" };

function conversationFiles(activity: ThreadActivity, roots: WorkspaceRoot[]) {
  const rows = new Map<string, { ref: FileRef; tags: Set<string> }>();
  const add = (file: ActivityFile, tag: string | null) => {
    if (!file.exists || !file.absolute_path) return;
    const ref = workspaceFileRef(roots, file.absolute_path, file.size);
    if (!ref) return;
    const key = refKey(ref);
    const row = rows.get(key) ?? { ref, tags: new Set<string>() };
    if (tag) row.tags.add(tag);
    if (file.inherited) row.tags.add("Inherited");
    rows.set(key, row);
  };
  const actionLabel = (file: ActivityFile, fallback: string) => {
    const action = file.inherited ? file.conversation_action : file.action;
    return action ? labels[action] : file.inherited ? null : fallback;
  };
  for (const file of activity.outputs) add(file, actionLabel(file, "Output"));
  for (const file of activity.attachments ?? []) add(file, "Attached");
  for (const file of activity.references) add(file, actionLabel(file, "Read"));
  return [...rows.values()];
}

function displayPath(ref: FileRef, roots: WorkspaceRoot[]): string {
  return ref.root === 0 ? ref.path : `${roots[ref.root].name}/${ref.path}`;
}

function fileRows(activity: ThreadActivity, roots: WorkspaceRoot[]) {
  if (activity.run_files == null) {
    return conversationFiles(activity, roots).map(({ ref, tags }) => ({
      ref, path: displayPath(ref, roots), tags: [...tags], key: refKey(ref),
    }));
  }
  const runLabels = { ...labels, input: "Input", edited: "Edited · Current file", written: "Written" };
  return activity.run_files.map((file) => {
    const ref = file.exists && file.absolute_path
      ? workspaceFileRef(roots, file.absolute_path, file.size) : null;
    const label = runLabels[file.action];
    return { ref, path: ref ? displayPath(ref, roots) : file.path,
      tags: ref ? [label] : [label, "Unavailable"], key: file.absolute_path ?? file.path };
  });
}

export function ConversationFiles({ threadId, roots, refreshKey, selected, onOpen, filter, isRun }: {
  threadId: string;
  roots: WorkspaceRoot[];
  refreshKey: string;
  selected: FileRef | null;
  onOpen: (ref: FileRef, keep: boolean) => void;
  filter: string;
  isRun: boolean;
}) {
  const [activity, setActivity] = useState<ThreadActivity | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void getThreadActivity(threadId).then(
      (result) => {
        if (cancelled) return;
        setActivity(result);
        setFailed(false);
      },
      () => {
        if (!cancelled) setFailed(true);
      },
    );
    return () => { cancelled = true; };
  }, [threadId, refreshKey]);

  const query = filter.trim().toLowerCase();
  const shown = activity ? fileRows(activity, roots).filter(({ path }) => path.toLowerCase().includes(query)) : [];
  return (
    <div className="px-2 pb-3">
      {failed && <p role="status" className="px-2 py-2 text-sm text-[var(--muted)]">Could not load recorded files.</p>}
      {!failed && !activity && <ListSkeleton label="Loading files" rows={5} />}
      {!failed && activity && shown.length === 0 && (
        <p className="px-2 py-2 text-sm text-[var(--muted)]">
          {query ? "No files match the filter." : isRun ? "No files recorded in this run yet." : "No files recorded in this conversation yet."}
        </p>
      )}
      {shown.map(({ ref, path, tags, key }) => {
        return (
          <button
            key={key}
            type="button"
            aria-pressed={sameRef(selected, ref)}
            disabled={!ref}
            title={path}
            className="flex w-full min-w-0 flex-col rounded-lg px-2 py-1.5 text-left hover:bg-[var(--card-bg)] aria-pressed:bg-[var(--card-bg)]"
            onClick={() => ref && onOpen(ref, false)}
            onDoubleClick={() => ref && onOpen(ref, true)}
          >
            <span className="w-full truncate text-sm">{path}</span>
            <span className="text-xs text-[var(--muted)]">{tags.join(" · ")}</span>
          </button>
        );
      })}
    </div>
  );
}
