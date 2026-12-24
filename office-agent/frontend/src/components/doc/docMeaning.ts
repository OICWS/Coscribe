import type { MarkdownManager } from "@tiptap/markdown";

type Marked = MarkdownManager["instance"];
type Token = { type: string; [key: string]: unknown };

/** The parts of a token that say something; its spelling (`raw`, tight or loose, `*` or `-`) does not. */
const SAID = ["depth", "ordered", "start", "task", "checked", "lang", "href", "title", "align"] as const;
const BREAK = /^<br\s*\/?>$/i;

let area: HTMLTextAreaElement | null = null;

/** Character references as the characters they stand for; the parser knows only the common ones. */
export function decoded(text: string): string {
  return text.replace(/&#?\w+;/g, (reference) => {
    area ??= document.createElement("textarea");
    area.innerHTML = reference;
    return area.value;
  });
}

const words = (text: string) => text.replace(/\s+/g, " ");

function say(tokens: Token[], out: string[]) {
  for (const token of tokens) {
    if (token.type === "space" || token.type === "def" || token.type === "checkbox") continue;
    if (token.type === "br" || (token.type === "html" && BREAK.test(String(token.raw).trim()))) {
      out.push("<br>");
      continue;
    }
    if (token.type === "text" || token.type === "escape") {
      if (!Array.isArray(token.tokens)) out.push(decoded(String(token.text)));
      else {
        // The paragraph of a tight list's item.
        out.push("\u0002");
        say(token.tokens as Token[], out);
      }
      continue;
    }
    const said = SAID.map((key) => (key === "lang" ? String(token[key] ?? "").trim() : (token[key] ?? null)));
    // A list item's paragraph is marked only when the list is loose, which is spelling.
    if (token.type !== "paragraph") out.push(`\u0001${token.type}${JSON.stringify(said)}`);
    else out.push("\u0002");
    if (token.type === "code" || token.type === "codespan" || token.type === "html") out.push(String(token.text));
    else if (token.type === "image") out.push(decoded(String(token.text)));
    else if (token.type === "table") {
      for (const row of [token.header, ...(token.rows as Token[][])] as { tokens: Token[] }[][]) {
        for (const cell of row) {
          say(cell.tokens, out);
          out.push("\u0003");
        }
      }
    } else if (token.type === "list") {
      for (const item of token.items as Token[]) say([item], out);
    } else if (Array.isArray(token.tokens)) say(token.tokens as Token[], out);
    if (token.type !== "paragraph") out.push("\u0004");
  }
}

function meaning(marked: Marked, text: string): string {
  const out: string[] = [];
  say(marked.lexer(text) as unknown as Token[], out);
  return words(out.join("").replace(/\s*<br>\s*/g, "<br>").replace(/\s*([\u0001-\u0004])\s*/g, "$1").replace(/\u0002/g, " ").trim());
}

// The marks and paragraphs the editor reads out of HTML: it keeps their words, not their tags.
const READ_TAG = /<\/?(a|b|br|code|del|em|i|p|s|span|strike|strong)(\s[^<>]*)?\/?>/gi;

/** Whether two spellings of a block say the same: the same words, links, pictures and structure. HTML the
 * editor reads into its own marks is not compared; any other tag has to be there still. */
export function sameMeaning(marked: Marked, before: string, after: string): boolean {
  const said = meaning(marked, before);
  if (said === meaning(marked, after)) return true;
  const html = [...said.matchAll(/\u0001html[^\u0004]*/g)].map((found) => found[0]);
  return html.length > 0 && html.every((part) => !part.replace(/^\u0001html\[[^\]]*\]/, "").replace(READ_TAG, "").includes("<"));
}
