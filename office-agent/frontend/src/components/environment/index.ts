// What other parts of the app use from the environment feature: import it from here, not from
// the feature's files, so the files can move and change behind this list.

export { useMemoryDock } from "./useNotesLink";
export { notes } from "./workspaceNotes";
export { WorkspaceMemoryPanel } from "./WorkspaceNotesDialog";
export { EnvironmentRow, VariablesPage } from "./EnvironmentPages";
export { FolderNotes } from "./FolderNotes";
export { ScriptsPage } from "./ScriptsPage";
export { FoldersSection, SecretsSection, SitesSection } from "./WorkspaceSections";
export { type MachineLimits, runSummary, type RunSwitches, useMachineLimits, useNetworkDraft } from "./drafts";
export { formatEnvText, parseEnvText } from "./envText";
export { WorkspaceRuleScope, WorkspaceRulesEntry, WorkspaceSettingsDialog } from "./WorkspaceRules";
