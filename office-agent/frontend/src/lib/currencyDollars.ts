const FENCE = /^\s{0,3}(`{3,}|~{3,})/;
// "$5", "$1,200.50", "$3M" followed by a space, punctuation or the end: an amount, never math.
const PRICE = /^\$\d[\d,]*(?:\.\d+)?(?:[kKmMbB]n?)?(?=$|\s|[.,;:!?)\]%])/;

/** Single `$`s that can't be inline math, escaped. remark-math pairs any two dollars on a line, so
 * "$619,900 … $401,300" became a formula. Here a `$` opens math only with a non-space after it and
 * when it starts no amount, and closes only with a non-space before it and no digit after it, as
 * Pandoc reads dollars. */
function escapeLonePart(part: string): string {
  const singles: number[] = [];
  for (let i = 0; i < part.length; i++) {
    if (part[i] !== "$") continue;
    if (part[i + 1] === "$") {
      i++;
      continue;
    }
    if (part[i - 1] !== "\\") singles.push(i);
  }
  const lone = new Set<number>();
  for (let k = 0; k < singles.length; k++) {
    const open = singles[k];
    if (!/\S/.test(part[open + 1] ?? "") || PRICE.test(part.slice(open))) {
      lone.add(open);
      continue;
    }
    const close = singles.slice(k + 1).findIndex((at) => /\S/.test(part[at - 1]) && !/\d/.test(part[at + 1] ?? ""));
    if (close < 0) lone.add(open);
    else k += close + 1;
  }
  // By code unit, as the positions above are: an emoji is two of them.
  return part.split("").map((ch, i) => (lone.has(i) ? "\\$" : ch)).join("");
}

/** The text with each dollar that is no inline math escaped, outside code blocks and code spans, so
 * prices stay text while `$x^2$` and `$$…$$` still render as math. */
export function escapeCurrencyDollars(text: string): string {
  if (!text.includes("$")) return text;
  let fence: string | null = null;
  return text
    .split("\n")
    .map((line) => {
      const marker = FENCE.exec(line)?.[1];
      if (fence) {
        if (marker && marker[0] === fence[0] && marker.length >= fence.length) fence = null;
        return line;
      }
      if (marker) {
        fence = marker;
        return line;
      }
      return line.split(/(`+[^`]*`+)/).map((part, i) => (i % 2 ? part : escapeLonePart(part))).join("");
    })
    .join("\n");
}
