import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

const fixtures = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "tests", "fixtures");

test("dropping a file onto the composer attaches it like the file picker does", async ({ page }) => {
  await page.goto(freshThreadPath("drop"));
  await waitForConnected(page);

  const composer = page.getByTestId("composer");

  // Playwright has no OS-level drag-and-drop API -- the standard way to
  // exercise a drop handler is to build a real DataTransfer in-page (with
  // a real File, not a mock) and dispatch the same dragenter/dragover/drop
  // sequence a browser fires during an actual drag, directly at the
  // target element.
  await composer.evaluate((el) => {
    const file = new File(["dropped file contents"], "dropped.txt", { type: "text/plain" });
    const dataTransfer = new DataTransfer();
    dataTransfer.items.add(file);
    for (const type of ["dragenter", "dragover", "drop"]) {
      el.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer }));
    }
  });

  await expect(page.getByText("dropped.txt")).toBeVisible();
});

test("a file dragged anywhere over the window shows a drop frame, and a drop beside the message box attaches it", async ({ page }) => {
  await page.goto(freshThreadPath("window-drop"));
  await waitForConnected(page);

  const drag = (type: string, selector: string) =>
    page.locator(selector).first().evaluate(
      (el, kind) => {
        const dataTransfer = new DataTransfer();
        dataTransfer.items.add(new File(["from the window"], "window-dropped.txt", { type: "text/plain" }));
        el.dispatchEvent(new DragEvent(kind, { bubbles: true, cancelable: true, dataTransfer }));
      },
      type,
    );

  await drag("dragenter", "body");
  await expect(page.getByTestId("drop-overlay")).toBeVisible();
  await drag("drop", "body");
  await expect(page.getByTestId("drop-overlay")).toHaveCount(0);
  await expect(page.getByText("window-dropped.txt")).toBeVisible();
});

test("a drag that carries no file shows no drop frame", async ({ page }) => {
  await page.goto(freshThreadPath("window-drag-text"));
  await waitForConnected(page);
  await page.locator("body").evaluate((el) => {
    const dataTransfer = new DataTransfer();
    dataTransfer.setData("text/plain", "just text");
    el.dispatchEvent(new DragEvent("dragenter", { bubbles: true, cancelable: true, dataTransfer }));
  });
  await expect(page.getByTestId("drop-overlay")).toHaveCount(0);
});

test("pasting a large block of text collapses into a removable pill instead of filling the textarea", async ({
  page,
}) => {
  await page.goto(freshThreadPath("paste"));
  await waitForConnected(page);

  const longText = "line of pasted content\n".repeat(60); // well past both the char and line thresholds
  const textarea = page.locator("textarea");
  await textarea.click();

  await textarea.evaluate((el, text) => {
    const dataTransfer = new DataTransfer();
    dataTransfer.setData("text/plain", text);
    el.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData: dataTransfer }));
  }, longText);

  await expect(page.getByText(/Pasted \(/)).toBeVisible();
  await expect(textarea).toHaveValue("");

  // A short paste, by contrast, should be left alone entirely -- no new
  // pill added (the one pill already on screen is from the long paste
  // above; pastes stack like file/image attachments do, so the right
  // check is "still exactly one", not "none"). Note this only checks the
  // threshold decision itself, not that the text actually lands in the
  // box: a script-dispatched ClipboardEvent isn't a trusted user action,
  // so the browser's own default paste-insert never fires for it
  // regardless of whether our handler calls preventDefault(), which makes
  // "does normal paste-insertion still work" untestable this way -- real
  // typing/paste already covers that path, unchanged here.
  await textarea.evaluate((el) => {
    const dataTransfer = new DataTransfer();
    dataTransfer.setData("text/plain", "short paste");
    el.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData: dataTransfer }));
  });
  await expect(page.getByText(/Pasted \(/)).toHaveCount(1);
});

test("clicking a pending paste pill previews its full text before sending", async ({ page }) => {
  await page.goto(freshThreadPath("paste-preview"));
  await waitForConnected(page);

  const longText = "line of pasted content\n".repeat(60);
  const textarea = page.locator("textarea");
  await textarea.click();
  await textarea.evaluate((el, text) => {
    const dataTransfer = new DataTransfer();
    dataTransfer.setData("text/plain", text);
    el.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData: dataTransfer }));
  }, longText);

  // Real, user-reported bug: the pill had no way to see what it held --
  // no click handler, no title, nothing -- before this fix.
  await page.getByRole("button", { name: /Pasted \(/ }).click();
  await expect(page.getByText("line of pasted content", { exact: false }).first()).toBeVisible();

  // Click-outside (the backdrop) closes it, same convention as ImageLightbox.
  await page.mouse.click(10, 10);
  await expect(page.getByRole("button", { name: /Pasted \(/ })).toBeVisible();
});

test("a sent paste shows its real text in the chat log, not a generic placeholder", async ({ page }) => {
  await page.goto(freshThreadPath("paste-sent"));
  await waitForConnected(page);

  // Real, user-reported bug: displayText fell back to the literal string
  // "(attachment sent)" whenever the typed textarea was empty, even though
  // outgoingText (what the model actually received) already carried the
  // full pasted text -- the chat log showed a placeholder with no way to
  // see what was actually sent.
  const longText = "paste-content-marker line\n".repeat(60);
  const textarea = page.locator("textarea");
  await textarea.click();
  await textarea.evaluate((el, text) => {
    const dataTransfer = new DataTransfer();
    dataTransfer.setData("text/plain", text);
    el.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData: dataTransfer }));
  }, longText);

  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByText("(attachment sent)")).not.toBeVisible();
  await expect(page.getByText("paste-content-marker line", { exact: false }).first()).toBeVisible();
  // 60 repeats of a 26-char line is well past LONG_MESSAGE_COLLAPSE_CHARS
  // (1000), so it should render collapsed behind "Show more".
  const showMore = page.getByRole("button", { name: "Show more" });
  await expect(showMore).toBeVisible();
  await showMore.click();
  await expect(page.getByRole("button", { name: "Show less" })).toBeVisible();
});

test("the keyboard stays in a pasted text's preview, and Escape goes back to the message", async ({ page }) => {
  await page.goto(freshThreadPath("paste-keys"));
  await waitForConnected(page);
  await page.locator("textarea").evaluate((el) => {
    const data = new DataTransfer();
    data.setData("text/plain", "line of pasted content\n".repeat(60));
    el.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData: data }));
  });
  const pasted = page.getByRole("button", { name: /^Pasted \(/ });
  await pasted.focus();
  await page.keyboard.press("Enter");
  const preview = page.getByRole("dialog", { name: "Preview pasted content" });
  await expect(preview).toBeVisible();
  for (const key of ["Tab", "Enter", "Shift+Tab", "Enter"]) await page.keyboard.press(key);
  await expect(preview).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(preview).toHaveCount(0);
  await expect(pasted).toBeFocused();
});

test("a file dropped on an open PDF is not attached to the message behind it", async ({ page }) => {
  await page.goto(freshThreadPath("drop-on-pdf"));
  await waitForConnected(page);
  await page.locator("input[type=file]").setInputFiles(path.join(fixtures, "sample.pdf"));
  await page.getByRole("button", { name: "Open sample.pdf" }).click();
  const pdf = page.getByRole("dialog", { name: "sample.pdf" });
  await expect(pdf.locator("img").first()).toBeVisible();
  let uploads = 0;
  page.on("request", (request) => void (uploads += Number(new URL(request.url()).pathname === "/api/upload")));
  const drag = (type: string) =>
    pdf.locator("img").first().evaluate((el, kind) => {
      const data = new DataTransfer();
      data.items.add(new File(["for later"], "stray.txt", { type: "text/plain" }));
      el.dispatchEvent(new DragEvent(kind, { bubbles: true, cancelable: true, dataTransfer: data }));
    }, type);
  await drag("dragenter");
  await expect(page.getByTestId("drop-overlay")).toHaveCount(0);
  await drag("drop");
  await page.keyboard.press("Escape");
  await expect(pdf).toHaveCount(0);
  await expect(page.getByTestId("composer").getByRole("button", { name: /^Open / })).toHaveCount(1);
  expect(uploads).toBe(0);
});
