/**
 * Seeing a page as a picture, for what has no element to name (a canvas,
 * a chart, an icon without a label), and reading the text around a label,
 * for a value a run compares with the last one.
 */

import type { WebContents } from "electron";
import type { PageActions } from "./browserAgentForms";
import { waitLimit } from "./browserAgentSteps";
import type { TabCdp } from "./browserCdp";

// What a vision model reads at full detail; wider pages are scaled down.
export function pictureWidth(width: number): number {
  return Math.min(width, 1280);
}
const TEXT_CHARS = 2_000;
const PAGE_CHARS = 20_000;

/** Run in the page like pageAgent (browserAgentPage.ts), so self-contained. */
export function pageText(action: string, args: Record<string, unknown>): unknown {
  const clean = (text: string) => text.replace(/[ \t ]+/g, " ").replace(/\s*\n\s*/g, "\n").trim();
  if (action === "viewport") return { width: window.innerWidth, height: window.innerHeight };
  const near = String(args.near ?? "").trim();
  // Offsets refer to the normalized text, in JavaScript string (UTF-16) units.
  // Keep the old limit and never cut a supplementary character in half.
  const portion = (text: string, limit: number) => {
    const requested = Number(args.start ?? 0);
    let start = Math.min(requested, text.length);
    const insidePair = (i: number) => i > 0 && i < text.length &&
      /[\uD800-\uDBFF]/.test(text[i - 1]) && /[\uDC00-\uDFFF]/.test(text[i]);
    if (insidePair(start)) start--;
    let end = Math.min(start + limit, text.length);
    if (insidePair(end)) end--;
    return { text: text.slice(start, end), start, end, total_chars: text.length };
  };
  if (!near) return portion(clean(document.body?.innerText ?? ""), Number(args.page_chars));
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const parent = node.parentElement;
    if (!parent || !node.textContent?.includes(near) || !(parent.getClientRects().length > 0)) continue;
    // The block the label sits in, or the one around it when the label is a block of its own
    // (a <dt>, a heading above the value): the value is what is next to it.
    let el: HTMLElement = parent;
    while (el.parentElement && el.parentElement !== document.body
      && (getComputedStyle(el).display.startsWith("inline") || clean(el.innerText) === near)) {
      el = el.parentElement;
    }
    return portion(clean(el.innerText), Number(args.chars));
  }
  return { text: null };
}

/** The visible part of the page as a PNG, with how many page pixels one
 * picture pixel is, which a later click by position scales back by. */
export async function look(page: PageActions, wc: WebContents, cdp: TabCdp): Promise<Record<string, unknown>> {
  await page.settle(wc);
  const { width, height } = await cdp.agent<{ width: number; height: number }>(cdp.main, "viewport", {}, pageText);
  let image = await wc.capturePage();
  const wide = pictureWidth(width);
  if (image.getSize().width !== wide) image = image.resize({ width: wide });
  cdp.lookScale = width / image.getSize().width;
  return { png: image.toPNG().toString("base64"), width: image.getSize().width, height: image.getSize().height };
}

/** The text around `near` (or the whole page's), once it is there. */
export async function readText(page: PageActions, cdp: TabCdp, args: Record<string, unknown>, waitS: number): Promise<Record<string, unknown>> {
  const start = Number(args.start ?? 0);
  if (!Number.isSafeInteger(start) || start < 0) throw new Error("start must be a nonnegative safe integer.");
  const late = waitLimit(waitS * 1000);
  for (;;) {
    page.checkStop();
    const part = await cdp
      .agent<{ text: string; start: number; end: number; total_chars: number } | { text: null }>(
        cdp.main, "read", { near: args.near ?? "", chars: TEXT_CHARS, page_chars: PAGE_CHARS, start }, pageText)
      .catch(() => ({ text: null } as const));
    if (part.text !== null) return part;
    if (cdp.dialog) throw new Error(page.describeDialog(cdp.dialog));
    if (late()) throw new Error(`"${args.near}" didn't appear on the page within ${waitS}s.`);
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
}
