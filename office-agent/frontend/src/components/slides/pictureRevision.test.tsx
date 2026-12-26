// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { SlideThumb } from "./SlideStrip";
import { useSlideDeck } from "./useSlideDeck";

const stamp = (c: string) => c.repeat(64);

afterEach(() => vi.unstubAllGlobals());

it("keeps only decoded unchanged pictures, refreshes changed or uncertain slides, retries a failed read", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let revisions: (string | null)[] = [stamp("a"), stamp("b"), null];
  vi.stubGlobal("fetch", async () => Response.json({ slides: revisions.map(pictureRevision => ({ pictureRevision })) }));
  const host = document.createElement("div");
  const root = createRoot(host);
  function Probe({ refresh, path = "deck.pptx" }: { refresh: string; path?: string }) {
    const { deck, srcOf } = useSlideDeck("thread", path, refresh, 0);
    return <>{deck?.slides.map((_, i) => <SlideThumb key={i} src={srcOf(i)} />)}</>;
  }
  const render = async (refresh: string, path?: string) => act(async () => root.render(<Probe refresh={refresh} path={path} />));
  const images = () => [...host.querySelectorAll("img")];
  const hrefs = () => images().map(el => el.getAttribute("src"));
  const loaded = (i: number) => act(() => {
    const el = images()[i];
    Object.defineProperties(el, { complete: { configurable: true, value: true }, naturalWidth: { configurable: true, value: 100 }, currentSrc: { configurable: true, value: el.src } });
    el.dispatchEvent(new Event("load"));
  });
  await render("first");
  const old = hrefs();
  loaded(0); loaded(1); loaded(2);
  await render("unrelated tool finished");
  const unchanged = hrefs();
  expect(unchanged.slice(0, 2)).toEqual(old.slice(0, 2));
  expect(unchanged[2]).not.toEqual(old[2]);
  revisions = [stamp("c"), stamp("b"), null];
  await render("saved");
  expect(hrefs()[0]).not.toEqual(old[0]);
  expect(hrefs()[1]).toEqual(old[1]);
  const failed = hrefs()[0];
  act(() => images()[0].dispatchEvent(new Event("error")));
  expect(images()).toHaveLength(2);
  await render("retry");
  expect(images()).toHaveLength(3);
  expect(hrefs()[0]).not.toEqual(failed);
  loaded(0);
  const retried = hrefs()[0];
  await render("unchanged after retry");
  expect(hrefs()[0]).toEqual(retried);
  await render("other file", "another.pptx");
  expect(hrefs().every(value => value?.includes("another.pptx"))).toBe(true);
  act(() => root.unmount());
});
