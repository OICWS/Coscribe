import { chat } from "../../lib/chatCopy";
import { useState, type RefObject } from "react";
import "./interactiveVisuals.css";

const SVG_NS = "http://www.w3.org/2000/svg";

function diagramSnapshot(svg: SVGSVGElement, edges: SVGSVGElement, width: number, height: number) {
  const diagram = svg.closest(".visual-diagram");
  if (!diagram) return edges;
  const frame = document.createElementNS(SVG_NS, "svg");
  frame.setAttribute("width", String(width));
  frame.setAttribute("height", String(height));
  frame.setAttribute("viewBox", `0 0 ${width} ${height}`);
  frame.style.background = edges.style.background;
  frame.append(edges);
  const bounds = svg.getBoundingClientRect();
  for (const button of diagram.querySelectorAll("button")) {
    const box = button.getBoundingClientRect();
    const style = getComputedStyle(button);
    const x = box.left - bounds.left;
    const y = box.top - bounds.top;
    const rect = document.createElementNS(SVG_NS, "rect");
    rect.setAttribute("x", String(x));
    rect.setAttribute("y", String(y));
    rect.setAttribute("width", String(box.width));
    rect.setAttribute("height", String(box.height));
    rect.setAttribute("rx", "6");
    rect.setAttribute("fill", style.backgroundColor);
    rect.setAttribute("stroke", style.borderColor);
    const label = document.createElementNS(SVG_NS, "text");
    label.setAttribute("x", String(x + box.width / 2));
    label.setAttribute("y", String(y + box.height / 2));
    label.setAttribute("text-anchor", "middle");
    label.setAttribute("dominant-baseline", "central");
    label.setAttribute("font-size", style.fontSize);
    label.setAttribute("font-family", style.fontFamily);
    label.setAttribute("fill", style.color);
    label.textContent = button.textContent;
    frame.append(rect, label);
  }
  return frame;
}

/** The legend and slice labels are HTML beside the plot, so a picture of the SVG alone would
 * have colours nobody can name; they are redrawn as SVG rows under it. */
function withLegend(frame: SVGSVGElement, body: HTMLElement, width: number, height: number) {
  const entries = [...body.querySelectorAll<HTMLElement>(".chat-pie li, .chat-chart-legend button, .visual-plot-legend button")]
    .filter((entry) => entry.getAttribute("aria-pressed") !== "false")
    .map((entry) => {
      const swatch = entry.querySelector(".chat-chart-swatch");
      return { color: swatch ? getComputedStyle(swatch).color : "currentColor",
        text: [...entry.children].filter((part) => part !== swatch).map((part) => part.textContent?.trim()).filter(Boolean).join(" · ")
          || entry.textContent?.trim() || "" };
    });
  if (!entries.length) return { frame, width, height };
  const font = getComputedStyle(body);
  const measure = document.createElement("canvas").getContext("2d");
  if (measure) measure.font = `13px ${font.fontFamily}`;
  const widest = Math.max(...entries.map(({ text }) => measure?.measureText(text).width ?? text.length * 8));
  const full = Math.ceil(Math.max(width, 42 + widest));
  const row = 22;
  const total = height + 12 + entries.length * row;
  const outer = document.createElementNS(SVG_NS, "svg");
  outer.setAttribute("xmlns", SVG_NS);
  outer.setAttribute("width", String(full));
  outer.setAttribute("height", String(total));
  outer.setAttribute("viewBox", `0 0 ${full} ${total}`);
  outer.style.background = frame.style.background;
  outer.append(frame);
  entries.forEach(({ color, text }, i) => {
    const y = height + 12 + i * row;
    const box = document.createElementNS(SVG_NS, "rect");
    for (const [key, value] of [["x", "12"], ["y", String(y + 5)], ["width", "11"], ["height", "11"], ["rx", "3"], ["fill", color]]) box.setAttribute(key, value);
    const label = document.createElementNS(SVG_NS, "text");
    for (const [key, value] of [["x", "30"], ["y", String(y + 15)], ["font-size", "13"], ["font-family", font.fontFamily], ["fill", font.color]]) label.setAttribute(key, value);
    label.textContent = text;
    outer.append(box, label);
  });
  return { frame: outer, width: full, height: total };
}

function snapshot(svg: SVGSVGElement, body: HTMLElement) {
  const clone = svg.cloneNode(true) as SVGSVGElement;
  const bounds = svg.getBoundingClientRect();
  const width = Math.ceil(bounds.width);
  const height = Math.ceil(bounds.height);
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  clone.setAttribute("width", String(width));
  clone.setAttribute("height", String(height));
  const original = [svg, ...svg.querySelectorAll("*")];
  [clone, ...clone.querySelectorAll("*")].forEach((node, index) => {
    const style = getComputedStyle(original[index]);
    for (const key of ["color", "fill", "stroke", "stroke-width", "stroke-opacity", "stroke-dasharray",
      "font-family", "font-size", "font-weight", "dominant-baseline", "text-anchor"]) {
      if (node instanceof SVGElement) node.style.setProperty(key, style.getPropertyValue(key));
    }
  });
  // Spreadsheet charts paint their surface on the figure, not the surrounding chat section.
  const surface = svg.closest("figure.chat-chart") ?? svg.closest("section") ?? svg;
  clone.style.background = getComputedStyle(surface).backgroundColor;
  const figure = withLegend(diagramSnapshot(svg, clone, width, height), body, width, height);
  return { markup: new XMLSerializer().serializeToString(figure.frame), width: figure.width, height: figure.height };
}

function save(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

async function png(svg: Blob, width: number, height: number) {
  const url = URL.createObjectURL(svg);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const canvas = document.createElement("canvas");
    const scale = Math.min(2, 4096 / Math.max(width, height));
    canvas.width = Math.ceil(width * scale);
    canvas.height = Math.ceil(height * scale);
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Canvas unavailable");
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    return await new Promise<Blob>((resolve, reject) => canvas.toBlob((blob) => {
      if (blob) resolve(blob);
      else reject(new Error("Image export unavailable"));
    }));
  } finally {
    URL.revokeObjectURL(url);
  }
}

type Format = "svg" | "png" | "copy" | "html";

function htmlSnapshot(title: string, markup: string) {
  const doc = document.implementation.createHTMLDocument(title);
  doc.documentElement.lang = "en";
  const heading = doc.createElement("h1");
  heading.textContent = title;
  const figure = doc.createElement("figure");
  const svg = new DOMParser().parseFromString(markup, "image/svg+xml").documentElement;
  figure.append(doc.importNode(svg, true));
  doc.body.append(heading, figure);
  return `<!doctype html>\n${doc.documentElement.outerHTML}`;
}

export function VisualExport({ title, body }: { title: string; body: RefObject<HTMLElement | null> }) {
  const [status, setStatus] = useState<Parameters<typeof chat>[0] | null>(null);
  async function handle(format: Format) {
    setStatus(null);
    const root = body.current;
    const visual = root?.querySelector<SVGSVGElement>("svg");
    if (!root || !visual) {
      setStatus("needChart");
      return;
    }
    const file = title.replace(/[<>:"/\\|?*\u0000-\u001f]/g, "-").trim() || "visual";
    try {
      const { markup, width, height } = snapshot(visual, root);
      const svg = new Blob([markup], { type: "image/svg+xml;charset=utf-8" });
      if (format === "svg") save(svg, `${file}.svg`);
      else if (format === "html") save(new Blob([htmlSnapshot(title, markup)], { type: "text/html;charset=utf-8" }), `${file}.html`);
      else {
        const image = png(svg, width, height);
        if (format === "copy") {
          await navigator.clipboard.write([new ClipboardItem({ "image/png": image })]);
          setStatus("copiedImage");
        } else save(await image, `${file}.png`);
      }
    } catch {
      setStatus("exportError");
    }
  }
  return <details className="visual-export">
    <summary aria-label={chat("export")} title={chat("export")}>
      <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
        <circle cx="5" cy="12" r="1.6" /><circle cx="12" cy="12" r="1.6" /><circle cx="19" cy="12" r="1.6" />
      </svg>
    </summary>
    <div className="visual-export-menu">
      <button type="button" onClick={() => void handle("copy")}>{chat("asImage")}</button>
      <button type="button" onClick={() => void handle("svg")}>{chat("svg")}</button>
      <button type="button" onClick={() => void handle("png")}>{chat("png")}</button>
      <button type="button" onClick={() => void handle("html")}>{chat("snapshotHtml")}</button>
      {status && <span role="status">{chat(status)}</span>}
    </div>
  </details>;
}
