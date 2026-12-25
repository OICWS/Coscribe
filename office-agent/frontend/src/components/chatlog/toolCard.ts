import { chat } from "../../lib/chatCopy";
import { baseName } from "../../lib/fileMentions";
import { threadFileUrl } from "../../lib/threadFileUrl";
import { toolCallShows } from "../../lib/toolCallTitles";
import { isFailure } from "../../lib/transcriptGrouping";
import type { FilePlace } from "../../lib/viewers";
import { compareList, readCompareReport } from "./compareReport";
import { checkList, readCheckReport } from "./findingsReport";
import { grepList, readGrepReport } from "./grepReport";
import type { ToolOrApprovalItem } from "./types";

/** `printed` is a command's output, whose columns need a fixed width. */
type TextBlock = { kind: "text"; text: string; printed?: boolean };

/** What an opened tool card holds: pictures, words or a list. It is worked out from the saved result,
 * so an old conversation gets it too. A result with nothing for a person to read (ids, codes, a
 * shape no longer known) is null, and the title is then the whole card. */
export type CardBlock =
  | { kind: "picture"; pictures: { src: string; name: string }[] }
  | TextBlock
  | ({ kind: "list" } & CardList);

interface Line {
  text: string;
  tone?: "muted" | "struck";
}

export interface CardRow {
  name: string;
  /** What a click on the name opens: a file at a place in it, or a web address. */
  open?: { path: string; place?: FilePlace } | { url: string };
  dot?: "error" | "warning";
  text?: string;
  note?: string;
  lines?: Line[];
  rows?: CardRow[];
}

export interface CardList {
  before: Line[];
  rows: CardRow[];
  after: string[];
}

type Fields = Record<string, unknown>;

const NOTE_LENGTH = 300;
const asFields = (value: unknown): Fields | null =>
  value && typeof value === "object" && !Array.isArray(value) ? (value as Fields) : null;
const words = (fields: Fields, ...keys: string[]): string =>
  keys.map((key) => fields[key]).find((value): value is string => typeof value === "string" && value.trim() !== "") ?? "";

/** The data in a text that is JSON, or the text itself. A text cut off inside its JSON is nothing. */
function parsed(value: unknown): unknown {
  if (typeof value !== "string" || !/^\s*[[{]/.test(value)) return value;
  try {
    return JSON.parse(value);
  } catch {
    return /^\s*(\{\s*"|\[\s*[[{"])/.test(value) ? null : value;
  }
}

/** A result's parts: a connector answers in content blocks, alone or beside its structured data. */
function partsOf(result: unknown): unknown[] {
  const value = parsed(result);
  const fields = asFields(value);
  const content = fields?.content;
  if (fields && "structured_content" in fields && typeof content === "string") return [parsed(content)];
  // The server counts the pictures of an answer and keeps its words.
  if (typeof fields?.pictures === "number" && typeof fields.text === "string") return [parsed(fields.text)];
  const blocks = Array.isArray(value) ? value : Array.isArray(content) ? content : null;
  const types = blocks?.map((block) => asFields(block)?.type);
  if (!blocks?.length || !types?.every((type) => typeof type === "string" && /^(text|image|image_url|audio|resource|resource_link|file)$/.test(type))) {
    return [value];
  }
  return blocks.filter((_, index) => types[index] === "text").map((block) => parsed((block as Fields).text));
}

function textOf(result: unknown): TextBlock | null {
  const fields = asFields(parsed(result));
  if (!fields) return typeof result === "string" && result.trim() ? { kind: "text", text: result.trimEnd() } : null;
  const printed = ["output", "stdout", "stderr", "output_so_far"].map((key) => words(fields, key).trimEnd()).filter(Boolean);
  if (printed.length > 0) return { kind: "text", text: printed.join("\n"), printed: true };
  const text = words(fields, "content", "text", "body", "result", "error", "message");
  return text && typeof parsed(text) === "string" ? { kind: "text", text: text.trimEnd() } : null;
}

/** The records under a value, nearest first, without looking inside a record of a list. */
function recordsIn(value: unknown, depth = 0): Fields[] {
  if (Array.isArray(value)) return value.map(asFields).filter((item) => item !== null);
  const fields = depth < 3 && asFields(value);
  return fields ? Object.values(fields).flatMap((item) => recordsIn(item, depth + 1)) : [];
}

const SPEAKERS: Record<string, "speakerYou" | "speakerApp"> = { user: "speakerYou", assistant: "speakerApp" };
const CHANGES: Record<string, "mark_added" | "mark_removed"> = { insert: "mark_added", delete: "mark_removed" };

/** A record as a row: what it is called, then its own words about it. Only a built-in tool's path is
 * a file of this conversation (`ownFiles`); a connector's is a place in that service. */
function rowOf(record: Fields, names: string[], ownFiles: boolean): CardRow | null {
  const name = words(record, ...names);
  if (!name) return null;
  const hosts = Array.isArray(record.hosts) ? record.hosts.join(chat("listSeparator")) : "";
  const about = words(record, ...["snippet", "description", "text"].filter((key) => record[key] !== name)) || hosts;
  const change = CHANGES[words(record, "kind")];
  const note = [change && chat(change), about].filter(Boolean).join(chat("verbSeparator")).replace(/\s+/g, " ");
  const url = words(record, "url", "source_page_url", "html_url", "link");
  const path = ownFiles && record.readable !== false ? words(record, "path") : "";
  return {
    name: Object.hasOwn(SPEAKERS, name) ? chat(SPEAKERS[name]) : name,
    open: /^https?:\/\//i.test(url) ? { url } : path ? { path } : undefined,
    note: note.length > NOTE_LENGTH ? `${note.slice(0, NOTE_LENGTH)}…` : note,
  };
}

const listOf = (records: Fields[], names: string[], ownFiles: boolean): CardBlock | null => {
  const rows = records.map((record) => rowOf(record, names, ownFiles)).filter((row) => row !== null);
  return rows.length > 0 ? { kind: "list", before: [], rows, after: [] } : null;
};

function builtInList(toolName: string, result: unknown): CardBlock | null {
  const check = readCheckReport(result);
  if (check) return { kind: "list", ...checkList(check) };
  const compare = readCompareReport(result);
  if (compare) return { kind: "list", ...compareList(compare) };
  if (toolName === "Glob" || toolName === "Grep") {
    const found = readGrepReport(result);
    if (found) return { kind: "list", ...grepList(found) };
  }
  const names = ["title", "name", "subject", "description", "reason", "author", "role"];
  return listOf(recordsIn(parsed(result)), names, true) ?? textOf(result);
}

/** A result no row describes: records that have a title are a list, words are words, and anything
 * else is nothing to read. */
function guessed(result: unknown): CardBlock | null {
  const names = ["title", "name", "subject"];
  const parts = partsOf(result);
  const records = parts.flatMap((part) => {
    const fields = asFields(part);
    return fields && words(fields, ...names) ? [fields] : recordsIn(part);
  });
  return listOf(records, names, false) ?? textOf(parts.map((part) => textOf(part)?.text ?? "").filter(Boolean).join("\n"));
}

// A slide's preview has a name of its own and no folder; ViewImage takes that name too.
const PREVIEW = /^[0-9a-f]{32}\.png$/;

function picturesOf(item: ToolOrApprovalItem, threadId: string): CardBlock | null {
  const fields = asFields(parsed(item.result));
  const previews = Array.isArray(fields?.preview_paths) ? fields.preview_paths.filter((name) => typeof name === "string") : null;
  const paths = previews ?? [words(fields ?? {}, "path") || words(item.arguments, "path")].filter(Boolean);
  const pictures = paths.map((path, index) => ({
    src: PREVIEW.test(path) ? `/api/previews/${encodeURIComponent(path)}` : threadFileUrl(threadId, path),
    name: previews ? chat("locationSlide", { n: index + 1 }) : baseName(path),
  }));
  return pictures.length > 0 ? { kind: "picture", pictures } : null;
}

export function cardBlock(item: ToolOrApprovalItem, threadId: string): CardBlock | null {
  if (item.kind === "approval" && item.status !== "approved") {
    return item.reply ? { kind: "text", text: `${chat("deniedReply")}\n${item.reply}` } : null;
  }
  if (item.result === undefined) return null;
  const show = toolCallShows(item.toolName, item.arguments);
  if (isFailure(item)) return guessed(item.result) ?? textOf(item.result);
  if (show === "guess") return guessed(item.result);
  if (show === "picture") return picturesOf(item, threadId);
  if (show === "list") return builtInList(item.toolName, item.result);
  return show === "text" ? textOf(item.result) : null;
}
