/** The ten layouts of the New slide dialog (design §7), as sections in the current slide's own
 * colours and font, so a new slide matches the deck coscribe made. Each heading is the slide's
 * title (`id="title"`), which the deck's outline reads. */

import { slideCanvas } from "./slides";

export interface SlideLook {
  pageSize?: string | null;
  background: string;
  text: string;
  muted: string;
  accent: string;
  font: string;
}

export interface SlideLayout {
  name: string;
  source: string;
}

const escape = (text: string) => text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");

function luminance(hex: string) {
  const colour = hex.length === 4 ? hex.replace(/[0-9a-f]/gi, "$&$&") : hex;
  const [r, g, b] = [1, 3, 5].map((start) => {
    const c = parseInt(colour.slice(start, start + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** Keep the layout's preferred ink when legible. Black or white always reaches 4.5:1. */
export function defaultInk(background: string, preferred: string) {
  const bg = luminance(background) + 0.05;
  const ink = luminance(preferred) + 0.05;
  if (Math.max(ink / bg, bg / ink) >= 4.5) return preferred;
  return 1.05 / bg > bg / 0.05 ? "#FFFFFF" : "#000000";
}

export function slideLayouts(look: SlideLook): SlideLayout[] {
  const canvas = slideCanvas(look.pageSize);
  const sx = canvas.width / 1920;
  const sy = canvas.height / 1080;
  const font = (size: number) => Math.round(size * Math.min(sx, sy));
  const box = (x: number, y: number, w: number, h: number) =>
    `left:${x * sx}px;top:${y * sy}px;width:${w * sx}px;height:${h * sy}px`;
  const sizeMarker = look.pageSize ? ` data-page-size="${escape(look.pageSize)}"` : "";
  const section = (body: string) =>
    `<section${sizeMarker} style="background:${look.background};color:${look.text};font-family:${escape(look.font)}">${body}</section>`;
  const heading = (text: string) => `<h2 id="title" style="${box(160, 110, 1600, 110)};font-size:${font(72)}px">${text}</h2>`;
  const body = (text: string, x = 160, y = 280, w = 1600, h = 200, size = 40) =>
    `<p style="${box(x, y, w, h)};font-size:${font(size)}px;color:${look.muted}">${text}</p>`;
  return [
    { name: "Blank", source: section("") },
    {
      name: "Title",
      source: section(
        `<h1 id="title" style="${box(160, 360, 1600, 160)};font-size:${font(112)}px">Presentation title</h1>` +
          body("A one-line subtitle for the presentation.", 160, 550, 1600, 70, 44),
      ),
    },
    {
      name: "Section",
      source: section(
        `<p style="${box(160, 380, 800, 50)};font-size:${font(30)}px;letter-spacing:4px;color:${defaultInk(look.background, look.accent)};font-weight:700">SECTION 01</p>` +
          `<h1 id="title" style="${box(160, 440, 1600, 150)};font-size:${font(104)}px">Section title</h1>`,
      ),
    },
    { name: "Title + body", source: section(heading("Heading") + body("Body copy goes here. Double-click any text to edit it in place.")) },
    {
      name: "Bullets",
      source: section(
        heading("Key points") +
          `<ul style="${box(160, 280, 1600, 520)};font-size:${font(44)}px;color:${look.muted}"><li>First point</li><li>Second point</li><li>Third point</li></ul>`,
      ),
    },
    {
      name: "Two columns",
      source: section(
        heading("Compare") +
          `<h3 style="${box(160, 280, 760, 70)};font-size:${font(52)}px">Left</h3>` +
          body("Left column copy.", 160, 370, 760, 300, 38) +
          `<h3 style="${box(1000, 280, 760, 70)};font-size:${font(52)}px">Right</h3>` +
          body("Right column copy.", 1000, 370, 760, 300, 38),
      ),
    },
    { name: "Table", source: section(heading("Summary") + table(look, `${box(160, 280, 1600, 360)};font-size:${font(36)}px`)) },
    {
      name: "Quote",
      source: section(
        `<h2 id="title" style="${box(260, 340, 1400, 260)};font-size:${font(72)}px;text-align:center">“A memorable line worth a whole slide.”</h2>` +
          `<p style="${box(260, 640, 1400, 60)};font-size:${font(32)}px;text-align:center;color:${look.muted}">— Attribution</p>`,
      ),
    },
    {
      name: "Image + caption",
      source: section(
        `<x-shape data-shape="rect" style="${box(480, 120, 960, 600)};background:#E5E7EB"/>` +
          `<p id="title" style="${box(480, 750, 960, 60)};font-size:${font(32)}px;text-align:center;color:${look.muted}">Caption for the image.</p>`,
      ),
    },
    { name: "Closing", source: section(`<h1 id="title" style="${box(160, 430, 1600, 160)};font-size:${font(112)}px">Thank you</h1>`) },
  ];
}

function table(look: SlideLook, style: string): string {
  const header = ["Item", "Status", "Owner"].map((text) => `<th style="background:${look.accent};color:${defaultInk(look.accent, "#FFFFFF")}">${text}</th>`).join("");
  const row = "<tr><td></td><td></td><td></td></tr>";
  return `<table style="${style};border-color:#CBD2DC"><tr>${header}</tr>${row}${row}</table>`;
}
