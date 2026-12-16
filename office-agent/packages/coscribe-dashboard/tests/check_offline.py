"""Open one installed CLI export in Chromium with the network disabled."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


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
        browser.close()


if __name__ == "__main__":
    main()
