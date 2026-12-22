"""Run against the loopback demo with python -m tests.browser."""

import sys

from playwright.sync_api import expect, sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome" if "--chrome" in sys.argv else None)
    for width in (1280, 390):
        p = browser.new_page(viewport={"width": width, "height": 920})
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.on(
            "console",
            lambda msg: errors.append(msg.text) if msg.type == "error" else None,
        )
        p.goto("http://127.0.0.1:8765")
        expect(p.locator("#count")).to_have_text("7 of 7 records")
        loaded = p.evaluate(
            "document.fonts.ready.then(fs => [...fs].filter(f => f.status === 'loaded')"
            ".map(f => f.family.replaceAll('\"', '')))"
        )
        assert {"Geist", "Geist Mono"} <= set(loaded), loaded
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if "--capture" in sys.argv:
            p.screenshot(path=f"docs/demo-{width}.png", full_page=True)
        p.locator("#query").fill("nobody")
        expect(p.locator("#list")).to_contain_text("No matches")
        p.locator("#create").click()
        p.get_by_label("Document title").fill("Example NDA")
        p.get_by_label("Signer name").fill("Sam")
        p.get_by_label("Signer email").fill("invalid")
        p.get_by_text("Create simulation").click()
        assert p.locator("dialog").is_visible()
        p.get_by_label("Signer email").fill("sam@example.org")
        p.get_by_text("Create simulation").click()
        p.get_by_text("Example NDA").click()
        p.get_by_text("Simulate · completed").click()
        p.locator("#filter").select_option("completed")
        expect(p.locator("#count")).to_have_text("4 of 8 records")
        p.locator("#reset").click()
        expect(p.locator("#count")).to_have_text("7 of 7 records")
        assert not errors, errors
        assert not errors, errors
        p.route("**/data.txt", lambda route: route.fulfill(json=[]))
        p.reload()
        expect(p.locator("#list")).to_contain_text("No envelopes yet")
        assert not p.locator("#create").is_visible()
        p.route("**/data.txt", lambda route: route.fulfill(status=503))
        p.reload()
        expect(p.locator("#mode")).to_have_text("unavailable")
        p.close()
        print(width, "passed")
    browser.close()
