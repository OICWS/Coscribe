import { useState, type RefObject } from "react";
import { numberSetting, type Settings } from "./interactiveData";
import { receptiveFieldHtml } from "./receptiveField";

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

function snapshot(svg: SVGSVGElement) {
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
  clone.style.background = getComputedStyle(svg.closest("section") ?? svg).backgroundColor;
  const markup = new XMLSerializer().serializeToString(diagramSnapshot(svg, clone, width, height));
  return { markup, width, height };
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

export function VisualExport({ title, body, receptive }: {
  title: string; body: RefObject<HTMLDivElement | null>; receptive?: Settings;
}) {
  const [status, setStatus] = useState("");
  async function handle(format: Format) {
    setStatus("");
    if (format === "html" && receptive) {
      const html = receptiveFieldHtml(title, {
        kernel: numberSetting(receptive, "kernel", 3, 3, 5) >= 4 ? 5 : 3,
        stride: Math.round(numberSetting(receptive, "stride", 1, 1, 2)),
        layers: Math.round(numberSetting(receptive, "layers", 2, 1, 6)),
      });
      save(new Blob([html], { type: "text/html;charset=utf-8" }), "receptive-field.html");
      return;
    }
    const visual = body.current?.querySelector<SVGSVGElement>("svg");
    if (!visual) {
      setStatus("Open the chart view to export it.");
      return;
    }
    const file = title.replace(/[<>:"/\\|?*\u0000-\u001f]/g, "-").trim() || "visual";
    try {
      const { markup, width, height } = snapshot(visual);
      const svg = new Blob([markup], { type: "image/svg+xml;charset=utf-8" });
      if (format === "svg") save(svg, `${file}.svg`);
      else if (format === "html") save(new Blob([htmlSnapshot(title, markup)], { type: "text/html;charset=utf-8" }), `${file}.html`);
      else {
        const image = png(svg, width, height);
        if (format === "copy") {
          await navigator.clipboard.write([new ClipboardItem({ "image/png": image })]);
          setStatus("Image copied.");
        } else save(await image, `${file}.png`);
      }
    } catch {
      setStatus("Could not export this visual.");
    }
  }
  return <details className="visual-export">
    <summary aria-label="Export visual" title="Export visual">
      <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
        <circle cx="5" cy="12" r="1.6" /><circle cx="12" cy="12" r="1.6" /><circle cx="19" cy="12" r="1.6" />
      </svg>
    </summary>
    <div className="visual-export-menu">
      <button type="button" onClick={() => void handle("copy")}>Copy as image</button>
      <button type="button" onClick={() => void handle("svg")}>Download SVG</button>
      <button type="button" onClick={() => void handle("png")}>Download PNG</button>
      <button type="button" onClick={() => void handle("html")}>{receptive ? "Download interactive HTML" : "Download HTML snapshot"}</button>
      {status && <span role="status">{status}</span>}
    </div>
  </details>;
}
