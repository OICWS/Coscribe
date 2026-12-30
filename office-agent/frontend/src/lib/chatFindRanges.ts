const graphemes = new Intl.Segmenter(undefined, { granularity: "grapheme" });

/** DOM range offsets address the original UTF-16 string. A lowercase
 * grapheme can occupy more or fewer units; a match inside such a grapheme
 * highlights that original grapheme, not part of the one next to it. */
function sourceOffsets(source: string) {
  const starts: number[] = [], ends: number[] = [];
  for (const { index, segment } of graphemes.segment(source)) {
    const length = segment.toLocaleLowerCase().length;
    for (let i = 0; i < length; i++) {
      starts.push(index + (length === segment.length ? i : 0));
      ends.push(index + (length === segment.length ? i + 1 : segment.length));
    }
  }
  return { starts, ends };
}

/** Matches stay within each text node; folding only affects comparison. */
export function findChatRanges(root: HTMLElement, query: string): Range[] {
  const needle = query.toLocaleLowerCase();
  const ranges: Range[] = [];
  if (!needle) return ranges;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const source = node.nodeValue ?? "", text = source.toLocaleLowerCase();
    let at = text.indexOf(needle);
    if (at < 0) continue;
    const offsets = text.length === source.length ? null : sourceOffsets(source);
    for (; at !== -1; at = text.indexOf(needle, at + needle.length)) {
      const range = document.createRange();
      range.setStart(node, offsets ? offsets.starts[at] : at);
      range.setEnd(node, offsets ? offsets.ends[at + needle.length - 1] : at + needle.length);
      ranges.push(range);
    }
  }
  return ranges;
}
