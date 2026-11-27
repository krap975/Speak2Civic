"""Run against a running local desktop stack: python tests/ui_smoke.py URL."""

import asyncio
import os
import shutil
import sys

from playwright.async_api import async_playwright, expect
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus


async def main(base):
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or shutil.which("chromium"),
        )
        page = await browser.new_page()
        await page.add_init_script("""
            window.SpeechRecognition = class {
                processLocally = false;
                static async available() { return 'available'; }
                start() {
                    window.testRecognition = this;
                    window.testCapture = this.processLocally ? 'local' : 'remote';
                }
                abort() { window.testCapture = 'aborted'; }
            };
        """)
        await page.goto(base)
        status = page.get_by_label("Assistant status", exact=True)
        await expect(status).to_have_text("Ready")
        await expect(page.get_by_role("heading", name="How can I help you today?")).to_be_visible()
        await page.get_by_role("combobox", name="Assistant language").select_option("tanglish")
        await page.get_by_role("button", name="Speak", exact=True).click()
        await page.wait_for_function("window.testCapture === 'local'")
        await page.evaluate("""window.testRecognition.onresult({
            results: [[{transcript: 'OTP dummy-speech-value'}]]
        })""")
        await expect(page.get_by_text("Private details inga solladheenga.", exact=False)).to_be_visible()
        await expect(page.get_by_text("dummy-speech-value", exact=False)).to_have_count(0)
        await page.get_by_role("button", name="Speak", exact=True).click()
        await page.wait_for_function("window.testCapture === 'local'")
        watch = page.frame_locator('iframe[title="Read-only browser"]')
        await expect(watch.locator("#noVNC_status")).to_contain_text("Connected", timeout=12000)
        await page.get_by_role("button", name="Try the simulated portal").click()
        await page.wait_for_function("window.testCapture === 'aborted'")
        await expect(status).to_have_text("Private control", timeout=15000)
        await expect(page.get_by_role("button", name="Speak", exact=True)).to_be_disabled()
        await expect(page.get_by_role("textbox", name="Ask about a public service")).to_be_disabled()
        await expect(page.locator('iframe[title="Read-only browser"]')).to_have_count(0)
        private = page.frame_locator('iframe[title="Private browser"]')
        await expect(private.locator("#noVNC_status")).to_contain_text("Connected", timeout=15000)
        await expect(private.locator("#noVNC_container canvas")).to_be_visible()
        try:
            async with connect(base.replace("http://", "ws://").rstrip("/") + "/api/watch", proxy=None):
                raise AssertionError("The public viewer connected during private mode")
        except InvalidStatus as error:
            assert error.response.status_code == 403
        await page.get_by_role("button", name="Resume Assistant", exact=True).click()
        await page.get_by_role("dialog", name="Resume the assistant?").get_by_role("button", name="Resume Assistant", exact=True).click()
        await expect(status).to_have_text("Ready")
        await expect(page.locator('iframe[title="Private browser"]')).to_have_count(0)
        await page.get_by_text("Activity timeline", exact=True).click()
        await expect(page.get_by_text("Opened Practice sign-in.", exact=True).last).to_be_visible()
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080"))
    print("Keyless UI demo, public/private noVNC, and mocked microphone pause passed")
