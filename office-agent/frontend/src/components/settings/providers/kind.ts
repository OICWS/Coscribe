import { pc } from "../../../lib/providersCopy";

export function isLocalProvider({ builtin, base_url }: { builtin: boolean; base_url: string | null }) {
  return !builtin && !!base_url && /^https?:\/\/(localhost|127\.0\.0\.1)[:/]/.test(base_url);
}

/** How a provider is reached, as Discover's cards and Yours' rows say it. */
export function providerKind({ builtin, base_url }: { builtin: boolean; base_url: string | null }): string {
  if (builtin) return pc("builtin");
  if (isLocalProvider({ builtin, base_url })) return pc("local");
  return pc("compatibleShort");
}
