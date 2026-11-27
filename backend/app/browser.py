import asyncio
import os
import logging
from urllib.parse import urljoin

import httpx
from playwright.async_api import BrowserContext, Error, Page, Route, async_playwright

from .observer import OBSERVE, build_context
from .demo import DOCUMENTS, PRIVATE_SIGNIN
from .policy import CATALOG, DEMO_DESTINATIONS, PolicyViolation, approved_url

LOGGER = logging.getLogger(__name__)

MAX_DOCUMENT_BYTES = 6 * 1024 * 1024
MAX_REDIRECTS = 4
CSP = "default-src 'none'; style-src 'none'; base-uri 'none'; form-action 'none'; sandbox allow-same-origin"
INSPECT = """(destinations) => {
    const visible = el => el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})
        && !el.closest('form,[hidden],[aria-hidden=true]');
    const hyperlinks = new Set(
        [...document.querySelectorAll('a[href]')]
            .filter(visible).map(link => link.href)
    );
    const sensitive = document.querySelector([
        'input[type=password]', 'input[autocomplete=one-time-code]',
        'input[autocomplete^=cc-]', 'input[name*=aadhaar i]',
        'input[name*=otp i]', 'input[name*=captcha i]',
        'iframe[src*=captcha i]'
    ].join(','));
    return {
        links: destinations.filter(([, url]) => hyperlinks.has(url)).map(([key]) => key),
        headings: document.querySelectorAll('h1, h2, h3').length,
        scrollPercent: Math.min(100, Math.round(
            window.scrollY * 100 / Math.max(1, document.documentElement.scrollHeight - innerHeight)
        )),
        requiresControl: Boolean(sensitive)
    };
}"""


class BrowserUnavailable(Exception):
    pass


class BrowserController:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self._close_lock = asyncio.Lock()
        self.transport = transport
        self.playwright = None
        self.browser = None
        self.private_browser = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None
        self.history: list[str] = []
        self.suspended = False
        self.private = False
        self.observation_focus: str | None = None
        self._requested_url: str | None = None
        self._document: tuple[str, bytes] | None = None

    async def _launch(self, display: str | None):
        if self.playwright is None:
            self.playwright = await async_playwright().start()
        # Do not inherit application secrets into browser processes.
        child_env = {
            key: os.environ[key] for key in
            ("HOME", "PATH", "LANG", "LC_ALL", "XAUTHORITY", "XDG_RUNTIME_DIR", "LD_LIBRARY_PATH")
            if key in os.environ
        }
        if display:
            child_env["DISPLAY"] = display
        try:
            return await self.playwright.chromium.launch(
                headless=not bool(display),
                executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None,
                env=child_env,
                args=["--no-first-run", "--disable-background-networking", "--disable-sync",
                      "--window-position=0,0", "--window-size=1280,800"],
            )
        except Error:
            raise BrowserUnavailable("Chromium could not start.") from None

    async def _start_browser(self):
        if not self.browser or not self.browser.is_connected():
            self.browser = await self._launch(os.environ.get("DISPLAY"))

    async def _agent_page(self) -> Page:
        if self.page is not None and not self.page.is_closed():
            return self.page
        await self._close_context()
        await self._start_browser()
        self.context = await self.browser.new_context(
            java_script_enabled=False, service_workers="block", accept_downloads=False,
        )
        await self.context.route("**/*", self._route_document)
        self.page = await self.context.new_page()
        self.page.set_default_timeout(8000)
        return self.page

    async def _route_document(self, route: Route):
        request = route.request
        if (
            request.method != "GET" or request.resource_type != "document"
            or request.url != self._requested_url or not request.is_navigation_request()
            or self.page is None or request.frame != self.page.main_frame
        ):
            await route.abort()
            return

        if self._document is None:
            await route.abort()
            return

        content_type, body = self._document
        await route.fulfill(
            status=200,
            headers={
                "content-type": content_type,
                "content-security-policy": CSP,
                "x-content-type-options": "nosniff",
                "referrer-policy": "no-referrer",
            },
            body=body,
        )

    async def _fetch_document(self, url: str) -> tuple[str, str, bytes]:
        # Validate before each request and keep cookies out of redirects.
        for _ in range(MAX_REDIRECTS + 1):
            if self.private or self.suspended:
                raise PolicyViolation("Public browsing is suspended.")
            url = approved_url(url)
            async with httpx.AsyncClient(
                timeout=6, follow_redirects=False, transport=self.transport,
            ) as client:
                async with client.stream("GET", url) as response:
                    if response.status_code in {301, 302, 303, 307, 308}:
                        location = response.headers.get("location")
                        if not location:
                            raise BrowserUnavailable("The portal returned an incomplete redirect.")
                        url = approved_url(urljoin(url, location))
                        continue

                    response.raise_for_status()
                    content_type = response.headers.get("content-type", "")
                    if content_type.split(";")[0].strip().lower() != "text/html":
                        raise PolicyViolation("Only public HTML pages can be opened by the assistant.")
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_DOCUMENT_BYTES:
                            raise BrowserUnavailable("The portal page exceeds the document size limit.")
                    return url, content_type, bytes(body)
        raise PolicyViolation("The portal exceeded the approved redirect limit.")

    async def _load(self, url: str) -> str:
        if self.private or self.suspended:
            raise PolicyViolation("The assistant cannot open pages during private control.")
        try:
            async with asyncio.timeout(12):
                if url in DOCUMENTS:
                    content_type, body = "text/html; charset=utf-8", DOCUMENTS[url].encode()
                else:
                    url, content_type, body = await self._fetch_document(url)
            if self.private or self.suspended:
                raise PolicyViolation("Public browsing is suspended.")
            page = await self._agent_page()
            if self.private or self.suspended:
                raise PolicyViolation("Public browsing is suspended.")
            self._requested_url = url
            self._document = (content_type, body)
            await page.goto(url, wait_until="domcontentloaded")
            if page.url != url:
                raise PolicyViolation("The page attempted to leave the approved destination.")
            return url
        except (Error, httpx.HTTPError, ValueError, TimeoutError):
            raise BrowserUnavailable("The official portal could not be loaded.") from None
        finally:
            self._requested_url = None
            self._document = None

    async def navigate(self, url: str):
        self.history.append(await self._load(url))

    async def inspect(self) -> dict:
        if self.private or self.suspended:
            raise PolicyViolation("Observation is disabled during private control.")
        if not self.page or not self.history:
            raise PolicyViolation("Open an approved public page first.")
        url = self.page.url
        if url not in DOCUMENTS:
            approved_url(url)
        data = await self.page.evaluate(
            INSPECT, [[key, item.url] for key, item in CATALOG.items()],
        )
        if self.private or self.suspended:
            raise PolicyViolation("Observation was suspended.")
        data["destination"] = next(key for key, item in CATALOG.items() if item.url == url)
        data["canGoBack"] = len(self.history) > 1
        # Sensitive pages trigger handoff without extracting their text.
        if not data["requiresControl"]:
            raw = await self.page.evaluate(OBSERVE, {"destination": data["destination"], "variant": self.observation_focus})
            if self.private or self.suspended:
                raise PolicyViolation("Observation was suspended.")
            data["context"] = build_context(raw, url, data).model_dump()
        return data

    async def click(self, destination: str):
        snapshot = await self.inspect()
        if destination not in snapshot["links"]:
            raise PolicyViolation("That approved link is unavailable on the current page.")
        # Follow the public link directly without invoking page handlers or form submission.
        await self.navigate(CATALOG[destination].url)

    async def click_identifier(self, identifier: str):
        snapshot = await self.inspect()
        allowed = {item["identifier"] for item in snapshot.get("context", {}).get("elements", [])
                   if item["kind"] == "link" and item["identifier"]}
        if identifier not in allowed or not identifier.startswith("catalog:"):
            raise PolicyViolation("That observed public link is unavailable.")
        await self.click(identifier.removeprefix("catalog:"))

    async def scroll(self, direction: str):
        if self.private or self.suspended or direction not in ("up", "down"):
            raise PolicyViolation("Public scrolling is unavailable.")
        if not self.page or not self.history:
            raise PolicyViolation("Open an approved public page first.")
        await self.page.evaluate("(distance) => window.scrollBy(0, distance)", 520 if direction == "down" else -520)

    async def back(self):
        if self.private or self.suspended:
            raise PolicyViolation("Public navigation is suspended.")
        if len(self.history) < 2:
            raise PolicyViolation("There is no previous approved page.")
        url = await self._load(self.history[-2])
        self.history.pop()
        self.history[-1] = url

    async def _dispose(self, resource, operation: str = "close"):
        if resource is None:
            return
        try:
            await getattr(resource, operation)()
        except (Error, ConnectionError):
            # Driver/browser teardown can race with already-disconnected transports.
            LOGGER.info("browser cleanup recovered operation=%s disconnected_transport=true", operation)

    async def _close_context(self):
        context, self.context = self.context, None
        self.page = None
        self.history.clear()
        await self._dispose(context)

    async def handoff(self, destination: str | None):
        self.private = True
        await self._close_context()
        self.private_browser = await self._launch(os.environ.get("PRIVATE_DISPLAY"))
        self.context = await self.private_browser.new_context(
            no_viewport=True, accept_downloads=False, permissions=[],
        )
        private_page = await self.context.new_page()
        if destination in DEMO_DESTINATIONS:
            await private_page.set_content(PRIVATE_SIGNIN)
        elif destination:
            # Human browsing starts at the public entry point in a fresh context.
            try:
                await private_page.goto(CATALOG[destination].url, wait_until="commit", timeout=6000)
            except Error:
                LOGGER.info("private entry load incomplete; assistant remains suspended")

    async def discard_private(self):
        await self._close_context()
        private, self.private_browser = self.private_browser, None
        await self._dispose(private)
        self.suspended = False
        self.private = False
        if self.browser and not self.browser.is_connected():
            self.browser = None
            driver, self.playwright = self.playwright, None
            await self._dispose(driver, "stop")

    async def close(self):
        async with self._close_lock:
            await self.discard_private()
            browser, self.browser = self.browser, None
            await self._dispose(browser)
            driver, self.playwright = self.playwright, None
            await self._dispose(driver, "stop")
