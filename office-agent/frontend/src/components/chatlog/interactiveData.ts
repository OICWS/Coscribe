export type Settings = Record<string, unknown>;

export const object = (value: unknown): Settings | null =>
  value !== null && typeof value === "object" && !Array.isArray(value) ? value as Settings : null;

export function word(value: unknown, max = 480) {
  return typeof value === "string" && value.length <= max ? value.trim() : "";
}

export function words(input: unknown, limit: number) {
  if (!Array.isArray(input) || input.length > limit) return [];
  return input.map((entry) => word(entry)).filter(Boolean);
}

export function list(input: unknown, limit: number) {
  return Array.isArray(input) && input.length <= limit ? input : [];
}
