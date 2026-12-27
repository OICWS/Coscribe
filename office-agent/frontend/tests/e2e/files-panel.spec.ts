import { execFileSync } from "node:child_process";
import { createHash, randomUUID } from "node:crypto";
import { mkdirSync, readFileSync, utimesSync, unlinkSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { basename, dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { currentFileDownloadUrl, threadFileDownloadUrl } from "../../src/lib/rest";
import { freshThreadPath, waitForConnected } from "./helpers";

const workspace = process.env.COSCRIBE_E2E_WORKSPACE ?? "";
test.skip(!workspace, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");
test.use({ viewport: { width: 1440, height: 900 } });

test("the Files panel finds a file by name, draws markdown and pages, and shows code as highlighted source", async ({ page }) => {
  const id = Math.random().toString(36).slice(2, 8);
  const folder = join(workspace, `files-${id}`);
  mkdirSync(folder, { recursive: true });
  writeFileSync(join(folder, `notes-${id}.md`), "# Weekly notes\n\nAll **done**.\n");
  writeFileSync(join(folder, `tool-${id}.py`), "def hello():\n    return 1\n");
  writeFileSync(join(folder, `page-${id}.html`), "<h1>Hello page</h1><script>document.body.textContent = 'SCRIPT RAN'</script>");

  await page.goto(freshThreadPath("files"));
  await waitForConnected(page);
  await page.locator("textarea").fill("Reply with just the word ok.");
  await page.keyboard.press("Enter");
  await page.getByTitle("Files", { exact: true }).click();
  const panel = page.getByRole("region", { name: "Files", exact: true });

  const filter = panel.getByLabel("Filter files");
  await filter.fill(`notes-${id}`);
  await panel.getByRole("button", { name: new RegExp(`notes-${id}\\.md`) }).click();
  await expect(panel.getByRole("heading", { name: "Weekly notes" })).toBeVisible();
  await panel.getByTitle("View source").click();
  await expect(panel.getByTestId("code-view")).toContainText("# Weekly notes");
  await expect(panel.getByRole("tab", { name: `notes-${id}.md` })).toBeVisible();

  await filter.fill(`tool-${id}`);
  await panel.getByRole("button", { name: new RegExp(`tool-${id}\\.py`) }).click();
  await expect(panel.getByTestId("code-view")).toContainText("def hello():");
  // The preview tab is replaced by the next file opened.
  await expect(panel.getByRole("tab")).toHaveCount(1);

  await filter.fill(`page-${id}`);
  await panel.getByRole("button", { name: new RegExp(`page-${id}\\.html`) }).click();
  const frame = page.frameLocator(`iframe[title="files-${id}/page-${id}.html"]`);
  await expect(frame.getByRole("heading", { name: "Hello page" })).toBeVisible();
  // Shown, never run.
  await expect(frame.locator("body")).not.toContainText("SCRIPT RAN");

  // The tree hides from the menu, and Ctrl+P (Go to file) brings it back with the filter focused.
  await panel.getByTitle("More").click();
  await panel.getByRole("menuitem", { name: "Show file tree" }).click();
  await expect(filter).toBeHidden();
  await panel.getByRole("tab").first().click();
  await page.keyboard.press("Control+p");
  await expect(panel.getByLabel("Filter files")).toBeFocused();
});

test("conversation files show sent attachments and use the same preview as the workspace tree", async ({ page }) => {
  const name = `brief-${Math.random().toString(36).slice(2, 8)}.md`;
  await page.goto(freshThreadPath("conversation-files"));
  await waitForConnected(page);
  await page.locator("input[type=file]").setInputFiles({
    name,
    mimeType: "text/markdown",
    buffer: Buffer.from("# Project brief"),
  });
  await expect(page.getByRole("button", { name: `Remove ${name}` })).toBeVisible();
  await page.locator("textarea").fill("Read this brief.");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByRole("button", { name: "Send", exact: true })).toBeVisible();

  await page.getByTitle("Files", { exact: true }).click();
  const panel = page.getByRole("region", { name: "Files", exact: true });
  const scope = panel.getByLabel("File scope");
  await expect(scope).toHaveValue("workspace");
  await scope.selectOption("conversation");
  const file = panel.getByRole("button", { name: new RegExp(`${name}.*Attached`) });
  await expect(file).toBeVisible();
  await file.click();
  await expect(panel.getByRole("heading", { name: "Project brief" })).toBeVisible();

  unlinkSync(join(workspace, ".coscribe", "uploads", "documents", name));
  await scope.selectOption("workspace");
  await scope.selectOption("conversation");
  await expect(panel.getByText("No files recorded in this conversation yet.")).toBeVisible();
  await expect(file).toHaveCount(0);
});

test("a CSV saved on a Chinese system shows its characters and downloads unchanged", async ({ page }) => {
  const name = `stock-${randomUUID().slice(0, 8)}.csv`;
  // GB18030: 仓库,数量 / 北架B,27 / 𠀀区,18 / ḿ,9. The last two are where a browser's own reading differs or fails.
  const bytes = Buffer.from("b2d6bfe22ccafdc1bf0d0ab1b1bcdc422c32370d0a95328236c7f82c31380d0a8135f4372c390d0a", "hex");
  writeFileSync(join(workspace, name), bytes);
  try {
    await page.goto(freshThreadPath("csv-encoding"));
    await waitForConnected(page);
    // The Files button comes with the conversation's first message.
    await page.locator("textarea").fill("Reply with just the word ok.");
    await page.keyboard.press("Enter");
    await page.getByTitle("Files", { exact: true }).click();
    const panel = page.getByRole("region", { name: "Files", exact: true });
    await panel.getByLabel("Filter files").fill(name);
    await panel.getByRole("button", { name: new RegExp(name) }).click();
    await expect(panel.getByRole("columnheader")).toHaveText(["仓库", "数量"]);
    await expect(panel.getByRole("cell")).toHaveText(["北架B", "27", "𠀀区", "18", "ḿ", "9"]);
    const thread = new URL(page.url()).searchParams.get("thread")!;
    const download = await page.request.get(threadFileDownloadUrl(thread, name));
    expect((await download.body()).equals(bytes)).toBe(true);
  } finally {
    unlinkSync(join(workspace, name));
  }
});

function originals(path: string) {
  if (path.endsWith(".pptx")) {
    // Keep real source pages so the viewer needs no external Office renderer.
    const agent = resolve(dirname(fileURLToPath(import.meta.url)), "../../..");
    const build = (title: string) => {
      const page = `<section><p id="title" style="left:160px;top:60px;width:900px;height:80px;font-size:40px">${title}</p></section>`;
      execFileSync("python", [
        "frontend/tests/e2e/fixtures/build_section_deck.py", workspace, basename(path, ".pptx"), page,
      ], { cwd: agent });
      return readFileSync(path);
    };
    const b = build("Updated regional review B");
    unlinkSync(path);
    return [build("Regional review A"), b];
  }
  const bytes = (label: string) => execFileSync("python", ["-c", `
import sys
from io import BytesIO
from openpyxl import Workbook

buf = BytesIO()
doc = Workbook()
doc.active["A1"] = sys.argv[1]
doc.save(buf)
sys.stdout.buffer.write(buf.getvalue())
`, label]);
  return [bytes("Regional review A"), bytes("Updated regional review B")];
}

const sha = (bytes: Buffer) => createHash("sha256").update(bytes).digest("hex");

async function openOriginal(page: Page, name: string) {
  await page.goto(freshThreadPath("download"));
  await waitForConnected(page);
  if (name.endsWith(".pptx")) {
    await page.locator("textarea").fill(`send [[stub-tool SendUserFile {"paths":["${name}"]}]] [[stub-say Ready.]]`);
    // Before its availability check resolves, the Result card opens the OS app.
    const available = page.waitForResponse(response =>
      response.request().method() === "HEAD" && response.ok() &&
      new URL(response.url()).searchParams.get("path") === name);
    await page.keyboard.press("Enter");
    await (await available).finished();
    await expect(page.getByRole("button", { name: "Send", exact: true })).toBeVisible();
    await page.getByRole("group", { name: "Result", exact: true }).getByRole("button").click();
    await page.getByRole("button", { name: "Expand Viewer" }).click();
    await expect(page.getByRole("button", { name: "Slide 1" }).first()).toBeVisible();
    return async () => {
      await page.getByRole("button", { name: "Download", exact: true }).click();
      await page.getByText("PowerPoint, current fonts (.pptx)", { exact: true }).click();
    };
  }
  await page.locator("textarea").fill("Start [[stub-say Ready.]]");
  await page.keyboard.press("Enter");
  await page.getByTitle("Files", { exact: true }).click();
  const files = page.getByRole("region", { name: "Files", exact: true });
  await files.getByLabel("Filter files").fill(name);
  await files.getByRole("button", { name: new RegExp(name) }).click();
  return async () => {
    await files.getByTitle("More").click();
    await files.getByRole("menuitem", { name: "Download", exact: true }).click();
  };
}

for (const ext of ["pptx", "xlsx"]) {
  test(`#1609 original download follows same-path replacements and removal (${ext})`, async ({ page }) => {
    const name = `regional-review-${randomUUID().slice(0, 8)}.${ext}`;
    const path = join(workspace, name);
    const [a, b] = originals(path);
    expect(sha(a)).not.toBe(sha(b));
    const replace = (bytes: Buffer) => {
      writeFileSync(path, bytes);
      // A real Last-Modified in the past gives Chromium a heuristic freshness lifetime.
      utimesSync(path, 1600000000, 1600000000);
    };
    replace(a);
    const click = await openOriginal(page, name);
    const thread = new URL(page.url()).searchParams.get("thread")!;
    const current = new URL(currentFileDownloadUrl(thread, name), page.url()).href;
    const requests: string[] = [];
    page.on("request", request => {
      if (request.method() === "GET" && request.url().includes("/files/download?")) requests.push(request.url());
    });
    const save = async (bytes: Buffer) => {
      const [download] = await Promise.all([page.waitForEvent("download"), click()]);
      expect(download.suggestedFilename()).toBe(name);
      const hash = sha(readFileSync(await download.path()));
      test.info().annotations.push({ type: "SHA-256", description: hash });
      expect.soft(hash).toBe(sha(bytes));
    };
    await save(a);
    replace(b);
    await save(b);
    await save(b);
    unlinkSync(path);
    const downloads: string[] = [];
    page.on("download", file => downloads.push(file.suggestedFilename()));
    if (ext === "xlsx") {
      const originalUrl = page.url();
      const missing = page.waitForResponse(response => response.url() === current && response.status() === 404);
      await click();
      expect((await missing).request().isNavigationRequest()).toBe(false);
      const files = page.getByRole("region", { name: "Files", exact: true });
      await expect(files.getByRole("alert")).toContainText("moved or deleted");
      expect(page.url()).toBe(originalUrl);
      await expect(files.getByRole("tab", { name })).toBeVisible();
      await files.getByTitle("More").click();
      await expect(files.getByRole("menuitem", { name: "Download" })).toBeVisible();
    } else {
      await click();
      await expect.soft(page.getByText(/No file|download failed/i).first()).toBeVisible({ timeout: 3000 });
    }
    expect(downloads).toEqual([]);
    expect(requests).toEqual([current, current, current, current]);
  });
}

// Use an HTTP origin, not Playwright routing (which disables the browser cache).
test("original download bypasses an entry cached before the server upgrade", async ({ page }) => {
  const name = "review.xlsx";
  const [a, b] = originals(name);
  let upgraded = false;
  let hits = 0;
  const server = createServer((req, res) => {
    if (!req.url?.startsWith("/api/")) {
      res.writeHead(200, { "Content-Type": "text/html" }).end("<title>Upgrade</title>");
      return;
    }
    hits++;
    res.setHeader("Last-Modified", new Date(1600000000000).toUTCString());
    if (upgraded) res.setHeader("Cache-Control", "no-store");
    res.end(upgraded ? b : a);
  });
  await new Promise<void>(resolve => server.listen(0, "127.0.0.1", resolve));
  try {
    const address = server.address();
    if (!address || typeof address === "string") throw new Error("No TCP port");
    await page.goto(`http://127.0.0.1:${address.port}/`);
    const read = async (url: string) => {
      const bytes = await page.evaluate(async path => {
        const response = await fetch(path);
        return Array.from(new Uint8Array(await response.arrayBuffer()));
      }, url);
      return sha(Buffer.from(bytes));
    };
    const old = "/api/threads/review/files/download?path=review.xlsx";
    expect(await read(old)).toBe(sha(a));
    upgraded = true;
    expect(await read(old)).toBe(sha(a));
    expect(hits).toBe(1);
    const current = threadFileDownloadUrl("review", name);
    expect(await read(current)).toBe(sha(b));
    expect(await read(current)).toBe(sha(b));
    expect(hits).toBe(3);
  } finally {
    server.close();
  }
});

for (const replace of [true, false]) {
  test(`a PDF response pins the composer to the visible revision (replace: ${replace})`, async ({ page, context }) => {
    const print = await context.newPage();
    const revision = async (label: string) => {
      await print.setContent(`<h1 style="font-size:64px">Revision ${label}</h1>`);
      return print.pdf({ format: "Letter" });
    };
    const a = await revision("A");
    const b = await revision("B");
    await print.close();
    const digest = (data: Buffer) => createHash("sha256").update(data).digest("hex");
    expect(digest(a)).not.toBe(digest(b));
    const file = join(workspace, "dispatch.pdf");
    writeFileSync(file, a, { flag: "wx" });
    try {
      const sent: (string | undefined)[] = [];
      page.on("websocket", (socket) => socket.on("framesent", ({ payload }) => {
        const message = JSON.parse(String(payload));
        if (message.type === "user_message") sent.push(message.open_file?.revision);
      }));
      const raw: string[] = [];
      const lookups: string[] = [];
      let release!: () => void;
      const gate = new Promise<void>((resolve) => { release = resolve; });
      await page.route("**/raw/dispatch.pdf*", async (route) => {
        const response = await route.fetch();
        raw.push(digest(await response.body()));
        await route.fulfill({ response });
      });
      await page.route("**/open-file?path=dispatch.pdf", async (route) => {
        await gate;
        const response = await route.fetch();
        lookups.push((await response.json()).revision);
        await route.fulfill({ response });
      });
      await page.goto(freshThreadPath("dispatch"));
      await waitForConnected(page);
      await page.locator("textarea").fill("[[stub-say Ready]]");
      await page.keyboard.press("Enter");
      await expect(page.getByText("Ready", { exact: true }).last()).toBeVisible();
      sent.length = 0;
      await page.getByTitle("Files", { exact: true }).click();
      const panel = page.getByRole("region", { name: "Files", exact: true });
      await panel.getByLabel("Filter files").fill("dispatch.pdf");
      const entry = panel.getByRole("button", { name: "dispatch.pdf", exact: true });
      await entry.click();
      const frame = panel.locator('iframe[title="dispatch.pdf"]');
      await expect(frame).toBeVisible();
      await expect.poll(() => raw).toContain(digest(a));
      // StrictMode may start and cancel an extra request on mount.
      const initial = [...raw];
      expect(initial.every((hash) => hash === digest(a))).toBe(true);
      await frame.dispatchEvent("load");
      if (replace) writeFileSync(file, b);
      release();
      const expected = digest(replace ? b : a);
      await expect.poll(() => lookups).toContain(expected);
      const send = async () => {
        await page.locator("textarea").fill("Check the dispatch.");
        await page.keyboard.press("Enter");
      };
      await send();
      if (replace) {
        const stale = page.getByText(/open file is stale/i);
        await expect.poll(async () => sent.length > 0 || await stale.isVisible()).toBe(true);
        expect(sent, JSON.stringify({ raw, lookups, replacement: digest(b) })).toEqual([]);
        expect(raw).toEqual(initial);
        expect(lookups.every((hash) => hash === digest(b))).toBe(true);
        await panel.getByRole("button", { name: "Close", exact: true }).click();
        await expect(frame).toHaveCount(0);
        const previous = lookups.length;
        await entry.click();
        await expect(frame).toBeVisible();
        await expect.poll(() => raw.at(-1)).toBe(digest(b));
        await expect.poll(() => lookups.length).toBeGreaterThan(previous);
        await send();
      }
      await expect.poll(() => sent).toEqual([expected]);
      const displayed = await frame.evaluate(async (element: HTMLIFrameElement) => {
        const bytes = await (await fetch(element.src)).arrayBuffer();
        return Array.from(new Uint8Array(bytes));
      });
      expect(digest(Buffer.from(displayed))).toBe(expected);
      await expect(page.getByText("OK", { exact: true }).last()).toBeVisible();
      await panel.getByTitle("More").click();
      const download = page.waitForEvent("download");
      await panel.getByRole("menuitem", { name: "Download", exact: true }).click();
      expect(digest(readFileSync(await (await download).path()))).toBe(expected);
      await panel.getByRole("button", { name: "Close", exact: true }).click();
      const manual = `manual-${randomUUID()}.pdf`;
      await page.locator("input[type=file]").setInputFiles({ name: manual, mimeType: "application/pdf", buffer: b });
      await expect(page.getByRole("button", { name: `Remove ${manual}` })).toBeVisible();
    } finally {
      unlinkSync(file);
    }
  });
}

test("keyboard switches pinned previews without reopening the file tree", async ({ page }) => {
  const id = randomUUID().slice(0, 8);
  const names = [`notes-${id}.md`, `summary-${id}.md`];
  const headings = ["Notes for review", "Summary for review"];
  for (const [i, name] of names.entries()) writeFileSync(join(workspace, name), `# ${headings[i]}\n`);
  try {
    await page.goto(freshThreadPath("keyboard-files"));
    await waitForConnected(page);
    await page.locator("textarea").fill("Reply with just the word ok.");
    await page.keyboard.press("Enter");
    await page.getByTitle("Files", { exact: true }).click();
    const panel = page.getByRole("region", { name: "Files", exact: true });
    const filter = panel.getByLabel("Filter files");
    for (const name of names) {
      await filter.fill(name);
      await panel.getByRole("button", { name, exact: true }).dblclick();
    }
    const tabs = panel.getByRole("tab");
    const notes = tabs.nth(0), summary = tabs.nth(1);
    await expect(tabs).toHaveCount(2);
    await panel.getByTitle("Hide file tree").click();
    await expect(filter).toBeHidden();

    // Enter the strip by keyboard from the selected tab's pin action.
    const pin = summary.getByTitle("Let the next file replace this tab");
    await pin.focus();
    await page.keyboard.press("Shift+Tab");
    await expect(summary).toBeFocused();
    for (const [key, index] of [["ArrowRight", 0], ["ArrowLeft", 1], ["Home", 0], ["End", 1]] as const) {
      await page.keyboard.press(key);
      await expect(tabs.nth(index)).toBeFocused();
      await expect(tabs.nth(index)).toHaveAttribute("aria-selected", "true");
      await expect(panel.getByRole("heading", { name: headings[index] })).toBeVisible();
      await expect(filter).toBeHidden();
    }
    await page.keyboard.press("Tab");
    await expect(pin).toBeFocused();
    await page.keyboard.press("ArrowLeft");
    await expect(pin).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(summary.getByTitle("Close")).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(tabs).toHaveCount(1);
    await expect(notes).toHaveAttribute("aria-selected", "true");
    await expect(panel.getByRole("heading", { name: headings[0] })).toBeVisible();
  } finally {
    for (const name of names) unlinkSync(join(workspace, name));
  }
});
