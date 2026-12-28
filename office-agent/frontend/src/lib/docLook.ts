import { readStored, writeStored } from "./storage";
import type { Node as PMNode } from "@tiptap/pm/model";

export type Face = "serif" | "sans";

/** How the person likes to read a Doc: kept in this browser, not in the file, so it changes no document. */
export interface DocLook {
  headings?: Face;
  text: Face;
  wide: boolean;
}

const KEY = "coscribe.doc.look";
const DEFAULT: DocLook = { text: "sans", wide: false };

export function loadLook(): DocLook {
  try {
    const stored = JSON.parse(readStored(KEY) ?? "null") as Partial<DocLook> | null;
    const face = (value: unknown, fallback: Face): Face => (value === "serif" || value === "sans" ? value : fallback);
    return {
      headings: stored?.headings === "serif" || stored?.headings === "sans" ? stored.headings : undefined,
      text: face(stored?.text, DEFAULT.text),
      wide: stored?.wide === true,
    };
  } catch {
    return DEFAULT;
  }
}

export function saveLook(look: DocLook) {
  try {
    writeStored(KEY, JSON.stringify(look));
  } catch {
    // Private windows and blocked storage: the look then lasts until the panel closes.
  }
}

// ProseMirror shares its immutable document across selection and toolbar transactions.
const chineseDocs = new WeakMap<PMNode, boolean>();

export function isChineseDoc(doc: PMNode): boolean {
  const cached = chineseDocs.get(doc);
  if (cached !== undefined) return cached;
  const text = doc.textContent;
  const chinese = /\p{Script=Han}/u.test(text) && !/[\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/u.test(text);
  chineseDocs.set(doc, chinese);
  return chinese;
}

// A width or body change must not save the current document's automatic heading choice.
export function headingFace(look: DocLook, chinese: boolean): Face {
  return look.headings ?? (chinese ? "sans" : "serif");
}
