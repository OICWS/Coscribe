// @vitest-environment jsdom
import { act, type ReactElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import "../../lib/modalDialog.test.setup";

window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
const { useDoctor } = await import("../DoctorCard");
const { ErrorBoundary } = await import("../ErrorBoundary");
const { ProblemReportDialog } = await import("./ProblemReportDialog");

interface Asked {
  words: string;
  check: boolean;
  crash?: { name: string; stack: string };
}

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
let urls: string[];
let asked: Asked[];
let saved: Blob[];
let broken: boolean;

/** Non-ASCII, a trailing newline and spaces: what a copy of the text could change. */
const fileFor = (words: string) => `{\n  "words": "${words} é 窗口 "\n}\n`;

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.useFakeTimers();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  urls = [];
  asked = [];
  saved = [];
  broken = false;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    urls.push(url);
    if (url === "/api/doctor") return Response.json({ checks: [] });
    if (broken) throw new TypeError("Failed to fetch");
    const request = JSON.parse(String(init.body)) as Asked;
    asked.push(request);
    return new Response(fileFor(request.words));
  });
  URL.createObjectURL = (blob: Blob) => {
    saved.push(blob);
    return "blob:report";
  };
  URL.revokeObjectURL = () => {};
  HTMLAnchorElement.prototype.click = () => {};
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const settle = () => act(async () => void (await vi.advanceTimersByTimeAsync(500)));
const show = async (element: ReactElement) => {
  act(() => root.render(element));
  await settle();
};
const preview = () => document.querySelector('[data-testid="problem-report-preview"]')?.textContent ?? null;
const button = (label: RegExp) => [...document.querySelectorAll("button")].find((b) => label.test(b.textContent ?? ""))!;
const press = (label: RegExp) => act(async () => button(label).click());
const type = (text: string) =>
  act(async () => {
    const box = document.querySelector("textarea")!;
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(box, text);
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });

it("saves the very bytes the preview shows, for the latest words", async () => {
  const onClose = vi.fn();
  await show(<ProblemReportDialog check={false} onClose={onClose} />);
  expect(preview()).toBe(fileFor(""));

  await type("It froze");
  expect(button(/Save report/).disabled).toBe(true);
  await settle();
  expect(preview()).toBe(fileFor("It froze"));
  const shown = [...new TextEncoder().encode(preview()!)];

  await press(/Save report/);
  expect(saved).toHaveLength(1);
  expect([...new Uint8Array(await saved[0].arrayBuffer())]).toEqual(shown);
  expect(onClose).toHaveBeenCalledTimes(1);
  // Saving asked nobody for anything: the only requests were the two that made the previews.
  expect(urls).toEqual(["/api/problem-report", "/api/problem-report"]);
});

it("keeps the words and offers another try when the server does not answer", async () => {
  broken = true;
  await show(<ProblemReportDialog check onClose={() => {}} />);
  await type("It froze");
  await settle();
  expect(document.querySelector('[role="alert"]')?.textContent).toContain("couldn’t be made");
  expect(button(/Save report/).disabled).toBe(true);

  broken = false;
  await press(/Try again/);
  await settle();
  expect(document.querySelector('[role="alert"]')).toBeNull();
  expect(preview()).toBe(fileFor("It froze"));
  expect(asked).toEqual([{ words: "It froze", check: true }]);
});

it("the crash screen offers a report with the error's type and stack, and looks at the computer once", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  const error = new RangeError("bad date");
  const Broken = () => {
    throw error;
  };
  await show(<ErrorBoundary><Broken /></ErrorBoundary>);
  await press(/Save a problem report/);
  await settle();
  await type("It froze");
  await settle();
  const crash = { name: "RangeError", stack: error.stack };
  expect(asked).toEqual([
    { words: "", check: true, crash },
    { words: "It froze", check: false, crash },
  ]);
  await press(/Cancel/);
  expect(document.querySelector("dialog")).toBeNull();
  expect(button(/Reload/)).toBeTruthy();
});

it("the check card offers a report of what it found, and Escape closes only the report", async () => {
  let run = () => {};
  const Card = () => {
    const doctor = useDoctor(() => {});
    run = doctor.run;
    return doctor.card;
  };
  await show(<Card />);
  act(() => run());
  await settle();
  await press(/Save a problem report/);
  await settle();
  expect(asked).toEqual([{ words: "", check: false }]);

  const escape = () => new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
  act(() => void document.querySelector("textarea")!.dispatchEvent(escape()));
  expect(document.querySelector("dialog")).toBeNull();
  expect(button(/Save a problem report/)).toBeTruthy();
  act(() => void window.dispatchEvent(escape()));
  expect(button(/Save a problem report/)).toBeUndefined();
});
