import { formatNumber } from "./i18n";
import { chat } from "./chatCopy";
import { effortStops } from "./effortLevels";
import type { ModelRow } from "../types/settings";

/** 1048576 -> "1M", 128000 -> "128K": a context window as people quote it. */
export function contextLabel(tokens: number): string {
  if (tokens >= 1_000_000) return `${formatNumber(tokens / 1_000_000, { maximumFractionDigits: 1 })}M`;
  if (tokens >= 1_000) return `${formatNumber(tokens / 1_000, { maximumFractionDigits: 0, useGrouping: false })}K`;
  return formatNumber(tokens);
}

const INPUT_LABELS: Partial<Record<string, Parameters<typeof chat>[0]>> = { image: "vision", audio: "audio", video: "video" };
const OUTPUT_LABELS = { ...INPUT_LABELS, image: "image" } as const;

function modality(id: string, labels: typeof INPUT_LABELS) {
  const key = labels[id];
  return key ? chat(key) : id;
}

/** The modalities as card labels, in the catalog's order; one the labels don't know keeps its name. */
export const inputCards = (row: ModelRow) => row.inputs.map((m) => m === "pdf" ? "PDF" : modality(m, INPUT_LABELS));
export const outputCards = (row: ModelRow) => row.outputs.map((m) => modality(m, OUTPUT_LABELS));
/** What the provider does beyond the model, with the same key. */
export const providerCards = (row: ModelRow) => (row.web_search ? [chat("webSearch")] : []);

/** The plain lines under the cards: effort levels, context window, and no tool calls. */
export function modelFacts(row: ModelRow): string[] {
  const facts: string[] = [];
  if (row.effort_levels.length > 0) {
    const levels = effortStops(row.effort_levels).map(({ label }) => label.toLowerCase()).join(" · ");
    facts.push(chat("levels", { levels }));
  }
  if (row.context) facts.push(chat("capacityValue", { amount: contextLabel(row.context) }));
  if (!row.tools) facts.push(chat("noTools"));
  return facts;
}

/** A row for a model the server hasn't described: one saved but no longer listed. */
export function typedModelRow(id: string): ModelRow {
  return { id, name: id, inputs: [], outputs: [], effort_levels: [], context: null, tools: false, kind: "chat", known: false, web_search: false };
}
