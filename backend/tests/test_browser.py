import os
import shutil

import httpx
import pytest

from app.browser import BrowserController
from app.policy import DESTINATIONS, PolicyViolation, approved_url

HOME = DESTINATIONS["india"].url
SERVICES = DESTINATIONS["services"].url


@pytest.mark.parametrize("url", [
    "http://www.india.gov.in/",
    "https://www.india.gov.in.evil.test/",
    "https://www.india.gov.in@evil.test/",
    "https://www.india.gov.in:8443/",
    "https://www.india.gov.in/?otp=123456",
    "https://www.india.gov.in/login",
    "https://www.india.gov.in/%73ervices",
    "https://evil.test/",
    "file:///etc/passwd",
])
def test_reject_unapproved_url(url):
    with pytest.raises(PolicyViolation):
        approved_url(url)


def test_approve_catalog_url():
    assert approved_url(HOME) == HOME


@pytest.fixture
def chromium(monkeypatch):
    system_chromium = shutil.which("chromium")
    if system_chromium and not os.environ.get("CHROMIUM_EXECUTABLE"):
        monkeypatch.setenv("CHROMIUM_EXECUTABLE", system_chromium)
    monkeypatch.delenv("DISPLAY", raising=False)


def html(text):
    return httpx.Response(200, text=text, headers={"Content-Type": "text/html"})


@pytest.mark.asyncio
async def test_sanitized_inspection_navigation_and_clicks(chromium):
    requested = []

    def respond(request):
        requested.append(str(request.url))
        assert request.method == "GET"
        assert "cookie" not in request.headers
        if str(request.url) == HOME:
            return html("""
                <h1>Mock page</h1>
                <script>fetch('https://external.test/tracker')</script>
                <iframe src="https://external.test/"></iframe>
                <img src="https://external.test/pixel">

                <input value="private-test-value" autocomplete="one-time-code">
                <a href="/services" onclick="document.forms[0].submit()">Services</a>
                <a href="/login">Sign in</a>
                <form action="/services" method="POST"><button>Submit</button></form>
            """ + "<p>Test content</p>" * 160)
        return html("<h1>Public services</h1>")

    browser = BrowserController(httpx.MockTransport(respond))
    try:
        await browser.navigate(HOME)
        assert await browser.inspect() == {
            "destination": "india", "links": ["services"], "headings": 1,
            "scrollPercent": 0, "requiresControl": True, "canGoBack": False,
        }
        with pytest.raises(PolicyViolation):
            await browser.click("tamil-nadu")
        await browser.scroll("down")
        assert (await browser.inspect())["scrollPercent"] > 0
        await browser.click("services")
        assert (await browser.inspect())["destination"] == "services"
        await browser.back()
        assert not (await browser.inspect())["canGoBack"]
        assert requested == [HOME, SERVICES, HOME]
    finally:
        await browser.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("unsafe", [False, True])
async def test_revalidate_every_redirect(chromium, unsafe):
    requested = []
    helplines = DESTINATIONS["helplines"].url

    def respond(request):
        requested.append(str(request.url))
        if str(request.url) == HOME:
            return httpx.Response(302, headers={"Location": "/services"})
        if str(request.url) == SERVICES:
            location = "https://www.india.gov.in.evil.test/" if unsafe else helplines
            return httpx.Response(307, headers={"Location": location})
        return html("<h1>Helplines</h1>")

    browser = BrowserController(httpx.MockTransport(respond))
    try:
        if unsafe:
            with pytest.raises(PolicyViolation):
                await browser.navigate(HOME)
            assert requested == [HOME, SERVICES]
        else:
            await browser.navigate(HOME)
            assert (await browser.inspect())["destination"] == "helplines"
            assert requested == [HOME, SERVICES, helplines]
    finally:
        await browser.close()


@pytest.mark.asyncio
async def test_resume_discards_the_private_browser_context(chromium):
    browser = BrowserController(httpx.MockTransport(lambda request: html("<h1>Public page</h1>")))
    try:
        await browser.navigate(HOME)
        public_page = browser.page
        await browser.handoff(None)
        assert public_page.is_closed()
        assert browser.page is None
        private_context = browser.context
        private_page = private_context.pages[0]
        await private_page.set_content('<input type="password" value="test-only-secret">')
        with pytest.raises(PolicyViolation):
            await browser.inspect()
        with pytest.raises(PolicyViolation):
            await browser.navigate(HOME)
        await browser.discard_private()
        assert private_page.is_closed()
        await browser.navigate(HOME)
        assert browser.context is not private_context
        assert not (await browser.inspect())["requiresControl"]
    finally:
        await browser.close()
