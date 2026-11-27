import asyncio
from enum import StrEnum

import httpx
from playwright.async_api import Error

from .browser import BrowserController, BrowserUnavailable
from .policy import DESTINATIONS, PolicyViolation
from .reasoning import recommend


class State(StrEnum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    PRIVATE = "PRIVATE"
    COMPLETED = "COMPLETED"
    ERROR = "ERROR"


class PrivateMode(Exception):
    pass


ACTIVITY = {
    "navigate": "Opened an approved public page.",
    "click": "Followed an approved public link.",
    "back": "Returned to the previous public page.",
    "scroll": "Scrolled the public page.",
    "inspect": "Refreshed the public page summary.",
    "guide": "Updated the suggested next step.",
}


class AgentSession:
    def __init__(self, browser: BrowserController, desktop_enabled: bool):
        self.browser = browser
        self.desktop_enabled = desktop_enabled
        self.state = State.IDLE
        self.lock = asyncio.Lock()
        self.snapshot = None
        self.recommendation = None
        self.activity: list[str] = []
        self.desktop_stop = asyncio.Event()
        self.desktop_closed = asyncio.Event()
        self.desktop_closed.set()

    def _record(self, message: str):
        self.activity = [*self.activity[-19:], message]

    def status(self):
        return {
            "state": self.state,
            "page": self.snapshot,
            "recommendation": self.recommendation,
            "activity": self.activity,
            "desktopAvailable": self.desktop_enabled,
        }

    def _require_public(self):
        if self.state == State.PRIVATE:
            raise PrivateMode("Resume the assistant before using browser actions.")

    async def execute(self, operation: str, target: str | None = None):
        async with self.lock:
            self._require_public()
            self.state = State.RUNNING
            self.recommendation = None
            try:
                if operation == "navigate":
                    await self.browser.navigate(DESTINATIONS[target].url)
                elif operation == "click":
                    await self.browser.click(target)
                elif operation == "scroll":
                    await self.browser.scroll(target)
                elif operation == "back":
                    await self.browser.back()

                snapshot = await self.browser.inspect()
                if snapshot["requiresControl"]:
                    await self._take_control(snapshot["destination"])
                    return self.status()
                self.snapshot = snapshot
                if operation == "guide":
                    links = [key for key in snapshot["links"] if key != snapshot["destination"]]
                    self.recommendation = await recommend(links) or next(iter(links), None)
                self.state = State.COMPLETED
                self._record(ACTIVITY[operation])
                return self.status()
            except (PolicyViolation, BrowserUnavailable, Error, httpx.HTTPError, TimeoutError):
                # An unsuccessful handoff must still leave the assistant paused.
                if self.state != State.PRIVATE:
                    self.state = State.ERROR
                self._record("The operation could not be completed.")
                if operation != "guide":
                    self.snapshot = None
                raise

    async def _take_control(self, destination: str | None):
        self.state = State.PRIVATE
        self.snapshot = None
        self.recommendation = None
        self.desktop_stop = asyncio.Event()
        self._record("Private control started.")
        await self.browser.handoff(destination)

    async def take_control(self):
        async with self.lock:
            if self.state != State.PRIVATE:
                destination = self.snapshot["destination"] if self.snapshot else None
                await self._take_control(destination)
            return self.status()

    async def resume(self):
        async with self.lock:
            if self.state != State.PRIVATE:
                raise PolicyViolation("The assistant is already available.")
            self.desktop_stop.set()
            await self.desktop_closed.wait()
            await self.browser.discard_private()
            self.state = State.IDLE
            self._record("Assistant resumed in a fresh browser session.")
            return self.status()

    async def connect_desktop(self):
        async with self.lock:
            if (
                self.state != State.PRIVATE or not self.desktop_enabled
                or not self.desktop_closed.is_set() or self.desktop_stop.is_set()
            ):
                return None
            self.desktop_closed.clear()
            return self.desktop_stop
