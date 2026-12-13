"""Run with pytest after installing the Playwright Chromium browser."""

import os
import threading

import pytest
from werkzeug.serving import make_server

from city.web import create
from tests.test_city import OWNER, Workspace


def test_refresh_and_mentions(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    w = Workspace(tmp_path)
    other = w.do("project", name="Research lab")["id"]
    server = make_server("127.0.0.1", 0, lambda *_: [])
    port = server.server_port
    server.app = create(w.store, OWNER, port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with playwright.sync_playwright() as pw:
            from pathlib import Path

            executable = os.getenv("SLOP_TEST_CHROMIUM")
            if not Path(executable or pw.chromium.executable_path).exists():
                pytest.skip("Playwright chromium not installed")
            browser = pw.chromium.launch(executable_path=executable)
            for width in (1280, 390, 320):
                mobile = width < 720
                page = browser.new_page(
                    viewport={"width": width, "height": 760},
                    has_touch=mobile,
                    is_mobile=mobile,
                )
                page.set_default_timeout(5000)
                errors = []
                page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{port}/")
                page.fill("#secret", OWNER)
                page.click("#entry button")
                page.wait_for_selector("#app")
                if mobile:
                    page.tap("#menu")
                    page.tap("#shade", position={"x": width - 5, "y": 140})
                    assert not page.locator("#side").is_visible()
                    page.tap(".projectJump")
                else:
                    page.click("#side [data-a=projects]")
                page.click(f'[data-a=switch][data-id="{other}"]')
                page.wait_for_url(f"**?p={other}&c=*")
                page.reload()
                page.wait_for_selector("#app")
                assert other in page.url
                assert (
                    "Research lab"
                    in page.locator("#side [data-a=projects]").inner_text()
                )
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                assert (
                    page.locator("#send").bounding_box()["x"]
                    + page.locator("#send").bounding_box()["width"]
                    <= width
                )
                page.fill("#body", "@アマテラス")
                page.wait_for_selector('#suggest [data-id="135himiko"]')
                assert not errors, errors
                page.close()
            browser.close()
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
