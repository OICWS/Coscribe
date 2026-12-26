import type { ContextBreakdown } from "../types/session";

export async function getContextBreakdown(threadId: string): Promise<ContextBreakdown> {
  const result = await fetch(`/api/threads/${encodeURIComponent(threadId)}/context-breakdown`);
  if (!result.ok) throw new Error(result.statusText);
  return result.json();
}

export async function setContextCompact(threadId: string, percent: number | null): Promise<ContextBreakdown | "busy"> {
  const result = await fetch(`/api/threads/${encodeURIComponent(threadId)}/context-compact`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ percent }),
  });
  if (result.status === 409) return "busy";
  if (!result.ok) throw new Error(result.statusText);
  return result.json();
}
