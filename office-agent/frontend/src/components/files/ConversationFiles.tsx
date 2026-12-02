import { useEffect, useState } from "react";
import { getThreadActivity } from "../../lib/rest";
import { refKey, sameRef, workspaceFileRef, type FileRef, type WorkspaceRoot } from "../../lib/workspaceFiles";
import type { ActivityFile, ThreadActivity } from "../../types/session";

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

export function ConversationFiles({ threadId, roots, refreshKey, selected, onOpen, filter }: {
  threadId: string;
  roots: WorkspaceRoot[];
  refreshKey: string;
  selected: FileRef | null;
  onOpen: (ref: FileRef, keep: boolean) => void;
  filter: string;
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
  const shown = activity ? conversationFiles(activity, roots).filter(({ ref }) => ref.path.toLowerCase().includes(query)) : [];
  return (
    <div className="px-2 pb-3">
      {failed && <p role="status" className="px-2 py-2 text-sm text-[var(--muted)]">Could not load conversation files.</p>}
      {!failed && shown.length === 0 && (
        <p className="px-2 py-2 text-sm text-[var(--muted)]">
          {!activity ? "Loading files…" : query ? "No files match the filter." : "No files recorded in this conversation yet."}
        </p>
      )}
      {shown.map(({ ref, tags }) => {
        const path = ref.root === 0 ? ref.path : `${roots[ref.root].name}/${ref.path}`;
        return (
          <button
            key={refKey(ref)}
            type="button"
            aria-pressed={sameRef(selected, ref)}
            title={path}
            className="flex w-full min-w-0 flex-col rounded-lg px-2 py-1.5 text-left hover:bg-[var(--card-bg)] aria-pressed:bg-[var(--card-bg)]"
            onClick={() => onOpen(ref, false)}
            onDoubleClick={() => onOpen(ref, true)}
          >
            <span className="w-full truncate text-sm">{path}</span>
            <span className="text-xs text-[var(--muted)]">{[...tags].join(" · ")}</span>
          </button>
        );
      })}
    </div>
  );
}
