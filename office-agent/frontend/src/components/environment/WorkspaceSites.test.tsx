// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { NetworkAccess } from "../../types/settings";
vi.hoisted(() => { window.matchMedia ??= (query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList; });
import { type NetworkDraft, useNetworkDraft } from "./drafts";
import { SitesSection } from "./WorkspaceSections";

let root: ReturnType<typeof createRoot>;
let network: NetworkDraft;

beforeEach(() => vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true));
afterEach(async () => {
  await act(async () => root.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

function Sites({ initial }: { initial: NetworkAccess }) {
  network = useNetworkDraft(initial);
  return <SitesSection network={network} secrets={[]} chosen={new Set()} />;
}

/** Edit workspace > Sites, opened on what was saved. */
const open = async (initial: NetworkAccess) => {
  document.body.replaceChildren();
  root = createRoot(document.body.appendChild(document.createElement("div")));
  await act(async () => root.render(<Sites initial={initial} />));
};
const addSite = async (site: string) => {
  const field = document.querySelector<HTMLInputElement>('input[placeholder="example.com"]')!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(field, site);
    field.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => { field.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); });
};
const shown = (site: string) => document.querySelector(`[aria-label^="${site} in the browser"]`)?.textContent;

const ANY: NetworkAccess = { mode: "limited", domains: ["*"] };
const LISTED: NetworkAccess = { mode: "limited", domains: ["other.org"] };

it.each([["any site", ANY], ["listed sites", LISTED]])("saves a new site at the level shown for it, with %s", async (_name, initial) => {
  await open(initial);
  await addSite("mail.example.com");
  expect(shown("mail.example.com")).toBe("Ask each time");
  expect(network.current.browser).toEqual({ "mail.example.com": "ask" });

  const saved = network.current;
  await act(async () => root.unmount());
  await open(saved);
  expect(shown("mail.example.com")).toBe("Ask each time");
  await addSite("example.com");
  await act(async () => network.setLevel("example.com", "allow"));
  expect(shown("mail.example.com")).toBe("Ask each time");
  expect(network.current.browser).toEqual({ "mail.example.com": "ask", "example.com": "allow" });
});

it("saves a new site shown as its parent's Ask each time", async () => {
  await open({ ...LISTED, domains: ["example.com"], browser: { "example.com": "ask" } });
  await addSite("mail.example.com");
  expect(shown("mail.example.com")).toBe("Ask each time");
  expect(network.current.browser).toEqual({ "example.com": "ask", "mail.example.com": "ask" });
});

it.each([["allow", "Use without asking"], ["off", "Not in the browser"]] as const)("leaves a new site to its parent's %s", async (level, label) => {
  await open({ ...LISTED, domains: ["example.com"], browser: { "example.com": level } });
  await addSite("mail.example.com");
  expect(shown("mail.example.com")).toBe(label);
  expect(network.current).toEqual({ mode: "limited", domains: ["example.com", "mail.example.com"], browser: { "example.com": level } });
});
