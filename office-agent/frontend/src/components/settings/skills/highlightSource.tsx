import type { ReactNode } from "react";
import { LanguageDescription } from "@codemirror/language";
import { languages } from "@codemirror/language-data";
import { highlightCode, tagHighlighter, tags as t } from "@lezer/highlight";
import { extension, withoutFrontmatter } from "./helpers";

const colors = tagHighlighter([
  { tag: t.heading, class: "font-semibold text-[var(--code-function)]" },
  { tag: [t.string, t.monospace], class: "text-[var(--code-string)]" },
  { tag: t.propertyName, class: "text-[var(--code-property)]" },
  { tag: t.keyword, class: "text-[var(--code-keyword)]" },
  { tag: [t.number, t.bool, t.null], class: "text-[var(--code-number)]" },
  { tag: t.comment, class: "italic text-[var(--code-comment)]" },
]);

// A SKILL.md starts with YAML, which a Markdown parser would read as headings.
export async function highlightSource(text: string, path: string) {
  const body = extension(path) === "md" ? withoutFrontmatter(text) : text;
  const header = text.slice(0, text.length - body.length);
  const sections = header ? [[header, "header.yaml"], [body, path]] : [[text, path]];
  const parsers = await Promise.all(sections.map(([, name]) => LanguageDescription.matchFilename(languages, name)?.load()));
  const lines: ReactNode[][] = [[]];
  for (const [i, [code]] of sections.entries()) {
    const parser = parsers[i]?.language.parser;
    if (!parser) return null;
    highlightCode(code, parser.parse(code), colors, (piece, style) => {
      const line = lines[lines.length - 1];
      line.push(style ? <span key={line.length} className={style}>{piece}</span> : piece);
    }, () => lines.push([]));
  }
  return lines.map((line) => line.length ? line : " ");
}
