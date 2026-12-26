// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { slideExport } from "./slides";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it.each([
  [960, 720, 1440, 1080],
  [1280, 720, 1920, 1080],
  [360, 720, 540, 1080],
  [1600, 600, 1920, 720],
])("exports a %i × %i slide to a proportional %i × %i PNG", async (w, h, outW, outH) => {
  vi.stubGlobal("Image", class {
    naturalWidth = w;
    naturalHeight = h;
    decode() { return Promise.resolve(); }
  });
  const drawImage = vi.fn();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ drawImage } as unknown as CanvasRenderingContext2D);
  let size: number[] = [];
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation(function (this: HTMLCanvasElement, done, type) {
    size = [this.width, this.height];
    done(new Blob([], { type }));
  });

  const result = await slideExport("t", "deck.pptx", "png", 0, "slide.svg");

  expect(size).toEqual([outW, outH]);
  expect(drawImage).toHaveBeenCalledWith(expect.anything(), 0, 0, outW, outH);
  expect(result.name).toBe("deck - slide 1.png");
  expect(result.blob.type).toBe("image/png");
});
