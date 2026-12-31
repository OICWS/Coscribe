export type View =
  | { kind: "list" }
  | { kind: "upload" | "sources" }
  | { kind: "source"; fromManager?: boolean }
  | { kind: "builtin"; id: "browser" }
  | { kind: "detail"; key: string }
  | { kind: "installed"; key: string }
  | { kind: "plugin"; id: string };
export type PluginTab = "overview" | "contents" | "skills";
