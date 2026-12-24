/** One run of a rendered page's text and its height on the page, as a share from the top. */
export interface PageRun {
  text: string;
  top: number;
}

const squash = (text: string) => text.replace(/\s+/g, "").toLowerCase();

/** What to look for in the rendered pages: the match's text without the ellipses a cut-down
 * match carries, and without spacing, since the PDF breaks lines and splits runs where the
 * document did not. A long text is tried in full first, then by its start alone. */
export function needles(text: string): string[] {
  const bare = squash(text.replace(/^…|…$/g, ""));
  return [...new Set([bare, bare.slice(0, 48), bare.slice(0, 16)])].filter(Boolean);
}

/** Where on a page `needle` starts, as a share from the top, or null when the page lacks it. */
export function findOnPage(runs: PageRun[], needle: string): number | null {
  let joined = "";
  const starts: number[] = [];
  for (const run of runs) {
    starts.push(joined.length);
    joined += squash(run.text);
  }
  const at = joined.indexOf(needle);
  if (at < 0) return null;
  let index = 0;
  while (index + 1 < starts.length && starts[index + 1] <= at) index += 1;
  return runs[index].top;
}
