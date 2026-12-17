"""Browser smoke tests. Install playwright and Chrome, then set BROWSER_TESTS=1."""

import os
import socket
import threading
from time import sleep

import pytest
import uvicorn

from app import create_app

pytestmark = pytest.mark.skipif(
    os.getenv("BROWSER_TESTS") != "1", reason="Opt-in browser tests"
)


@pytest.fixture
def browser_app(tmp_path):
    from playwright.sync_api import sync_playwright

    app = create_app(tmp_path / "reports.db")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        config = uvicorn.Config(app, log_level="warning", ws="none")
        server = uvicorn.Server(config)
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                sleep(0.05)
            assert server.started
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="chrome", headless=True)
                yield browser, f"http://127.0.0.1:{sock.getsockname()[1]}"
                browser.close()
        finally:
            server.should_exit = True
            thread.join(5)


@pytest.mark.parametrize("width,height", [(1440, 980), (390, 844)])
def test_workspace(browser_app, width, height):
    browser, url = browser_app
    page = browser.new_page(
        viewport={"width": width, "height": height}, reduced_motion="reduce"
    )
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "console", lambda msg: errors.append(msg.text) if msg.type == "error" else None
    )
    page.set_default_timeout(5000)
    page.goto(url)

    def ready(selector):
        page.locator(selector).first.wait_for()
        assert not errors
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")

    def click(selector):
        page.locator(selector).first.click()

    def shot(name):
        if os.getenv("SCREEN_DIR"):
            page.screenshot(path=f"{os.environ['SCREEN_DIR']}/{name}{width}.png")

    def nav(tab):
        click(f'nav:visible [data-page="{tab}"]')

    try:
        ready(".metric")
        assert page.locator(".metric").count() == 4
        shot("overview")
        click(".metric")
        ready("dialog .passage")
        assert "13.1" in page.locator("dialog").inner_text()
        page.keyboard.press("Escape")
        nav("compare")
        ready(".comparison")
        shot("compare")
        assert "+5.65%" in page.locator("#difference").inner_text()
        click('[data-do="swap"]')
        page.get_by_text("-5.34%").wait_for()
        nav("insights")
        ready("#bars .comparison")
        assert page.locator("#bars .comparison").count() == 2
        page.fill("#riskFilter", "supplier")
        assert "supplier" in page.locator("#topics").inner_text().lower()
        nav("ask")
        page.fill("#question", "supplier concentration")
        click("#questionForm button[type=submit]")
        ready("#answer .cite")
        assert "39%" in page.locator("#answer").inner_text()
        with page.expect_download() as download:
            click("[data-do=export]")
        assert "39%" in download.value.path().read_text(encoding="utf-8")
        page.fill("#question", "volcanic eruptions")
        assert not page.locator("#answer").inner_text()
        click("#questionForm button[type=submit]")
        page.get_by_text("No matching passages").wait_for()
        click("#mode")
        ready("#settings")
        click('[data-provider="groq"] input[name="enabled"]')
        page.fill('[data-provider="groq"] input[name="key"]', "test-value-only")
        click("#settings button.primary")
        assert "Groq" in page.locator("#mode").inner_text()
        click("#mode")
        click("#local")
        if width < 861:
            click("header [data-do=menu]")
        click("#rail [data-do=add]")
        click("#pasteTab")
        page.fill("#title", "Budget <figures>")
        page.fill(
            "#text",
            "Revenue: USD 16 million.\nCosts: USD 8 million.\nRisks include delivery delays. <img src='bad'>",
        )
        click("#import button.primary")
        ready(".hero")
        assert "Budget <figures>" in page.locator(".hero").inner_text()
        assert page.locator("#view img").count() == 0
        nav("sources")
        ready(".passage")
        assert "<img" in page.locator(".passage").first.inner_text()
        page.fill("#find", "volcano")
        assert page.locator(".passage").count() == 0
        if width < 861:
            click("header [data-do=menu]")
        click("button[data-remove]")
        click("#confirm")
        ready(".metric")
        assert "Northstar" in page.locator(".hero").inner_text()
        if width < 861:
            click("header [data-do=menu]")
        click("#rail [data-do=add]")
        page.set_input_files(
            "#upload",
            {
                "name": "notes.txt",
                "mimeType": "text/plain",
                "buffer": b"Budget: USD 25 million.",
            },
        )
        click("#save")
        click("#import button.primary")
        page.locator(".hero h1").get_by_text("notes", exact=True).wait_for()
        page.reload()
        ready(".metric")
        assert "notes" in page.locator(".hero").inner_text()
        assert not errors
    except Exception:
        shot("failure")
        print(page.locator("body").inner_text()[:900], errors)
        raise
