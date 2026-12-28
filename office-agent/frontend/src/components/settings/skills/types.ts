export type View =
  | { kind: "list" }
  | { kind: "upload" | "source" }
  | { kind: "builtin"; id: "browser" }
  | { kind: "detail"; key: string }
  | { kind: "installed"; key: string }
  | { kind: "plugin"; id: string };
export type Tab = "yours" | "discover";
export type PluginTab = "overview" | "contents" | "skills";
