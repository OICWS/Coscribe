import { isDesignCanvas } from "./designCanvas";
import { isPptx } from "./slides";

/** A design page: an HTML file whose drawings are inline SVG. A lone .svg is a picture file, not a design. */
export const isDesign = (path: string) => /\.html?$/i.test(path);

export const isDocx = (path: string) => /\.docx$/i.test(path);

export const isXlsx = (path: string) => /\.xlsx$/i.test(path);

/** A file the viewer panel opens instead of the program it belongs to. */
export const isViewable = (path: string) => isDocx(path) || isXlsx(path) || isPptx(path) || isDesign(path) || isDesignCanvas(path) || isDocMarkdown(path);

/** A Markdown file the Doc editor opens. Whether it is a Doc (its front matter) only the server can say. */
export const isDocMarkdown = (path: string) => /\.md$/i.test(path);

/** Where in a file the viewer opens it: a Word page, a slide, a worksheet and one of its cells. */
export interface FilePlace {
  page?: number;
  slide?: number;
  sheet?: string;
  cell?: string;
  /** Text to find in the rendered document: where a Word match is, since its paragraph number
   * says nothing about its page. */
  text?: string;
  /** When it was asked for: a panel opens a place once per value, so a second click on the same
   * place, or the copy a detached window receives, opens it again only when this changes. */
  asked?: number;
}
