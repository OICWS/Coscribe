import { useEffect, useState } from "react";
import { area } from "../../lib/i18n";
import english from "../../locales/en/workspaceRules.json";
import chinese from "../../locales/zh-CN/workspaceRules.json";

export const ruleText = area(english, chinese);
export const ACTIONS = ["Write", "Edit", "MultiEdit"] as const;
export const SCOPES = ["file", "folder", "all"] as const;
export const VERDICTS = ["deny", "ask", "allow"] as const;

type Action = typeof ACTIONS[number];
type Verdict = typeof VERDICTS[number];

export interface WorkspaceRule {
  id: string;
  rule: string;
  verdict: Verdict;
  description: string;
  editable: boolean;
}

interface RulesView {
  workspace: string;
  revision: string;
  editable: boolean;
  windows?: boolean;
  rules: WorkspaceRule[];
}

export interface RuleDraft {
  action: Action | "";
  scope: typeof SCOPES[number] | "";
  path: string;
  verdict: Verdict;
  description: string;
}

// Round-trip only the explicit subset of the approval language supported here.
// A missing path, a wildcard or a prose description can never become an all-files grant.
function validPath(value: string) {
  return value.split("/").every(part =>
    /^[\p{L}\p{N}_][\p{L}\p{N}_ .-]{0,99}$/u.test(part) && !/[ .]$/.test(part)
    && !/^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]) *(?:\.|$)/i.test(part));
}

export function previewRule(draft: RuleDraft, windows = false) {
  const { action, scope, path } = draft;
  if (!action || !scope) return null;
  if (scope === "all") return action;
  if (!validPath(path) || (windows && path !== path.toLowerCase())) return null;
  const target = scope === "folder" ? path + "/**" : path;
  return [...target].length <= 500 ? `${action}(${target})` : null;
}

export function readRule(row: WorkspaceRule, windows = false): RuleDraft | null {
  const match = /^(Write|Edit|MultiEdit)(?:\((.+)\))?$/u.exec(row.rule);
  if (!match) return null;
  const target = match[2] ?? "";
  const folder = target.endsWith("/**");
  const draft: RuleDraft = {
    action: match[1] as Action,
    scope: folder ? "folder" : target ? "file" : "all",
    path: folder ? target.slice(0, -3) : target,
    verdict: row.verdict,
    description: row.description,
  };
  return previewRule(draft, windows) === row.rule ? draft : null;
}

type Failure = "unavailable" | "denied" | "changed" | "invalid" | "failed";

export function useWorkspaceRules(thread: string) {
  const [state, setState] = useState<RulesView | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Failure | null>(null);
  const [attempt, setAttempt] = useState(0);
  const path = `/api/threads/${encodeURIComponent(thread)}/rules`;

  useEffect(() => {
    let active = true;
    async function load() {
      const response = await fetch(path);
      if (!response.ok) {
        if (active) setError(response.status === 403 ? "denied" : "unavailable");
        return;
      }
      const view: RulesView = await response.json();
      if (active) setState(view);
    }
    load().catch(() => { if (active) setError("unavailable"); });
    return () => { active = false; };
  }, [path, attempt]);

  async function change(id: string | null, draft?: RuleDraft) {
    if (!state?.editable || busy) return false;
    const rule = draft && previewRule(draft, state.windows);
    if (draft && !rule) return false;
    setBusy(true);
    setError(null);
    try {
      const response = await fetch(path, {
        method: draft ? "PUT" : "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          workspace: state.workspace, expected_revision: state.revision, id,
          ...(draft && { rule, verdict: draft.verdict, description: draft.description.trim() }),
        }),
      });
      if (!response.ok) {
        const failures: Record<number, Failure> = { 403: "denied", 409: "changed", 422: "invalid" };
        setError(failures[response.status] ?? "failed");
        return false;
      }
      const next: RulesView = await response.json();
      if (next.workspace !== state.workspace) {
        setError("changed");
        return false;
      }
      setState(next);
      return true;
    } catch {
      setError("failed");
      return false;
    } finally {
      setBusy(false);
    }
  }
  return {
    state, busy, error, change, clearError: () => setError(null),
    reload: () => { setState(null); setError(null); setAttempt(attempt + 1); },
  };
}
