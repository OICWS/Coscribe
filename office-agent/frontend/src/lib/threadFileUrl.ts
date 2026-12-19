export const threadFileUrl = (threadId: string, path: string) =>
  `/api/threads/${encodeURIComponent(threadId)}/files/download?path=${encodeURIComponent(path)}`;

// A new cache key skips pre-upgrade responses that never received no-store.
export const threadFileDownloadUrl = (threadId: string, path: string) =>
  `${threadFileUrl(threadId, path)}&download=1`;
