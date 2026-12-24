export const threadFileUrl = (threadId: string, path: string) =>
  `/api/threads/${encodeURIComponent(threadId)}/files/download?path=${encodeURIComponent(path)}`;

// A new cache key skips pre-upgrade responses that never received no-store.
export const threadFileDownloadUrl = (threadId: string, path: string) =>
  `${threadFileUrl(threadId, path)}&download=1`;

/** What is at the path now, for a panel that shows it. Without `current`, the server refuses a
 * path whose file this conversation knew and has since been renamed. */
export const currentFileDownloadUrl = (threadId: string, path: string) =>
  `${threadFileDownloadUrl(threadId, path)}&current=true`;
