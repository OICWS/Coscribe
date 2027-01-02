import type { StateEvent } from "../types/wire";
import type { ChatState, LogItem } from "./reducer";

export function receiveState(state: ChatState, action: StateEvent, genId: () => string): ChatState {
  // A new chat gets a fallback root before the person chooses their first folder.
  // The saved folder spelling may differ from the applied root (e.g. a trailing slash).
  const applyingFolder = state.environment === action.environment &&
    state.workspaceUpdate?.changes?.split(", ").includes("folders") && !action.workspace_update;
  const firstChoice = !applyingFolder && !state.workspaceExplicit && action.workspace_explicit &&
    state.items.length === 0 && state.olderItems.length === 0;
  const moved = state.historyReceived && !firstChoice && state.workspaceRoot && action.workspace_root !== state.workspaceRoot;
  const items: LogItem[] = moved
    ? [...state.items, { kind: "system", id: genId(), text: `Working folder changed to ${action.workspace_root}` }]
    : state.items;
  return {
    ...state,
    turnInFlight: action.turn_in_flight ?? state.turnInFlight, turnStartedAt: action.turn_started_at ?? null,
    planMode: action.plan_mode,
    acceptEdits: action.accept_edits,
    autoMode: action.auto_mode ?? false,
    bypassMode: action.bypass_mode ?? false,
    bypassAllowed: action.allow_bypass_mode ?? false,
    ...(state.model !== action.model && { totalTokens: 0, usageEstimated: false, cacheStats: null }),
    model: action.model,
    effort: action.effort,
    effortRunsAs: action.effort_runs_as,
    effortLevels: action.effort_levels ?? null,
    contextWindow: action.context_window,
    enabledSkills: action.enabled_skills,
    connectorTools: new Set(action.connector_tools ?? []),
    workspaceRoot: action.workspace_root,
    workspaceExplicit: action.workspace_explicit,
    folders: action.folders,
    environment: action.environment,
    items,
    workspaceUpdate: action.workspace_update,
  };
}
