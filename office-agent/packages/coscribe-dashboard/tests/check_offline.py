"""Open one installed CLI export in Chromium with the network disabled."""

import json
import os
import shutil
import subprocess
import tempfile
from html import escape
from pathlib import Path

from coscribe_dashboard import build_dashboard, render_dashboard
from playwright.sync_api import Browser, expect, sync_playwright


def check_placement(browser: Browser, folder: Path) -> None:
    page = Path(__file__).parent / "sample/provenance.html"
    embedded = render_dashboard(page, page.read_bytes()).decode()
    output = folder / "provenance.offline.html"
    assert build_dashboard(page, output)["ok"]
    overlaps = []
    for mode in ("embedded", "exported"):
        for width in (800, 360):
            tab = browser.new_page(offline=True, viewport={"width": width, "height": 440})
            if mode == "embedded":
                tab.set_content(
                    '<body style="margin:0"><iframe sandbox="allow-scripts" '
                    f'style="border:0;width:100%;height:100%" srcdoc="{escape(embedded)}"></iframe>'
                )
                frame = tab.frames[1]
            else:
                tab.goto(output.as_uri())
                frame = tab.main_frame
            why = frame.locator(".cs-why")
            dialog = frame.get_by_role("dialog")
            for selector in ("#amount", "#count"):
                tab.mouse.click(8, 280)
                target = frame.locator(selector)
                # Hover visible text without auto-scrolling the wide table on a narrow screen.
                x, y = target.evaluate("""el => {
                    const range = document.createRange();
                    range.selectNodeContents(el);
                    const t = range.getBoundingClientRect();
                    return [t.left + 4, t.top + t.height / 2];
                }""")
                tab.mouse.move(x, y)
                expect(why).to_be_visible()
                dx, dy = target.evaluate("""el => {
                    const range = document.createRange();
                    range.selectNodeContents(el);
                    const t = range.getBoundingClientRect();
                    const b = document.querySelector('.cs-why').getBoundingClientRect();
                    if (b.left < 0 || b.top < 0 || b.right > innerWidth || b.bottom > innerHeight)
                        throw Error("Source button outside viewport");
                    return [Math.min(t.right,b.right) - Math.max(t.left,b.left),
                            Math.min(t.bottom,b.bottom) - Math.max(t.top,b.top)];
                }""")
                if dx > 0 and dy > 0:
                    overlaps.append((mode, width, selector, dx, dy))
                if selector == "#amount":
                    why.click()
                    expect(dialog).to_contain_text("Formula sum")
                else:
                    tab.keyboard.press("Tab")
                    expect(why).to_be_focused()
                    tab.keyboard.press("Enter")
                    expect(dialog).not_to_contain_text("Formula")
                expect(dialog).to_be_visible()
                expect(dialog).to_contain_text("Q3 sales")
                expect(dialog).to_contain_text("Source example.csv")
                expect(dialog).to_contain_text("Rows 1")
            tab.close()
    assert not overlaps, overlaps


def main() -> None:
    page = Path(__file__).parent / "sample/sales.html"
    chrome = os.environ.get("PLAYWRIGHT_CHROMIUM_PATH") or shutil.which("google-chrome")
    assert chrome, "Chrome or Chromium is required for the offline export test"
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        output = Path(tmp) / "alone.html"
        assert json.loads(subprocess.check_output(["coscribe-dashboard", "check", page]))["ok"]
        subprocess.run(["coscribe-dashboard", "build", page, "-o", output], check=True)
        assert list(output.parent.iterdir()) == [output]

        browser = playwright.chromium.launch(executable_path=chrome)
        tab = browser.new_page(offline=True)
        requests: list[str] = []
        failures: list[str] = []
        tab.on("request", lambda request: requests.append(request.url))
        tab.on("requestfailed", lambda request: failures.append(request.url))
        tab.on("pageerror", lambda error: failures.append(str(error)))
        tab.goto(output.as_uri())
        expect(tab.locator("[data-figure]")).to_have_text("42")
        expect(tab.locator("[data-source] p")).to_have_text(["北京 30", "Paris 12"])
        tab.locator("[data-figure]").hover()
        tab.get_by_role("button", name="i", exact=True).click()
        expect(tab.get_by_role("dialog")).to_contain_text("orders.csv")
        assert not failures, failures
        assert requests == [output.as_uri()], requests
        check_placement(browser, Path(tmp))
        browser.close()


if __name__ == "__main__":
    main()
