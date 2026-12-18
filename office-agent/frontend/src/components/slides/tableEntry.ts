/** The native picture can grow rows beyond their declared heights. Use its actual
 * edges for hit testing and paint just the focused cell over the saved slide.
 * The first input restores normal table layout without replacing the caret's DOM. */
export function tableEntry(table: HTMLElement | null, picture?: string | null) {
  const prefix = "data:image/svg+xml;base64,";
  if (!(table instanceof HTMLTableElement) || !picture?.startsWith(prefix)) return;
  const svg = new DOMParser().parseFromString(atob(picture.slice(prefix.length)), "image/svg+xml");
  const native = svg.querySelector('[data-native="table"]');
  if (!native) return;
  const xs = new Set<number>();
  const ys = new Set<number>();
  for (const edge of native.querySelectorAll("line")) {
    for (const end of ["1", "2"]) {
      xs.add(Number(edge.getAttribute("x" + end)));
      ys.add(Number(edge.getAttribute("y" + end)));
    }
  }
  const tracks = (edges: Set<number>) => {
    const sorted = [...edges].sort((a, b) => a - b);
    return sorted.slice(1).map((edge, i) => `${edge - sorted[i]}px`).join(" ");
  };
  if (ys.size !== table.rows.length + 1 || [...table.rows].some(row => row.cells.length !== xs.size - 1)) return;

  const overlay = document.createElement("style");
  overlay.textContent = `
    .slide { background: transparent !important; }
    .slide > :not(table:has([contenteditable])) { visibility: hidden; }
    table:has([contenteditable]) { display: grid; grid-template: ${tracks(ys)} / ${tracks(xs)}; }
    colgroup { display: none; }
    tr { display: contents; }
    td, th { min-height: 0; overflow: auto; align-content: center; padding: 0 9.6px !important; line-height: 1.2; }
    :is(td, th):not(:focus) { opacity: 0; }
    :is(td, th):focus { background-color: white; }
  `;
  table.getRootNode().appendChild(overlay);
  table.addEventListener("input", () => overlay.remove(), { once: true });
}
