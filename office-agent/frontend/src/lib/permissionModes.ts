import { t } from "./i18n";

// Settings and the conversation menu have different ordering and eligibility.
const messages = {
  manual: ["manualApproval", "manualHelp"],
  "accept-edits": ["acceptEdits", "acceptEditsHelp"],
  plan: ["plan", "planHelp"],
  auto: ["auto", "autoHelp"],
  bypass: ["fullAccess", "bypassHelp"],
} as const;

export function permissionOption<T extends keyof typeof messages>(value: T) {
  const [label, description] = messages[value];
  return { value, label: t(label), description: t(description) };
}
