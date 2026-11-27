import asyncio
import os
from enum import StrEnum

import httpx
from playwright.async_api import Error

from . import agent
from .browser import BrowserController, BrowserUnavailable
from .policy import CATALOG, DESTINATIONS, PolicyViolation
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
    def __init__(self, browser: BrowserController, desktop_enabled: bool, watch_enabled: bool = False):
        self.browser = browser
        self.desktop_enabled = desktop_enabled
        self.watch_enabled = watch_enabled
        self.watch_stop = asyncio.Event()
        self.watch_closed = asyncio.Event()
        self.watch_closed.set()
        self.private_ready = False
        self.job = None
        self.cancel = asyncio.Event()
        self.handoff_pending = False
        self.conversation: list[dict] = []
        self.turn = 0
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
            "desktopReady": self.private_ready,
            "watchAvailable": self.watch_enabled and self.state != State.PRIVATE,
            "agentActive": self.job is not None and not self.job.done(),
            "geminiConfigured": bool(os.environ.get("GEMINI_API_KEY")),
            "conversation": self.conversation,

        }

    def _require_public(self):
        if self.state == State.PRIVATE or self.handoff_pending:
            raise PrivateMode("Resume the assistant before using browser actions.")

    async def execute(self, operation: str, target: str | None = None):
        self._require_public()
        if self.job and not self.job.done():
            raise PolicyViolation("Stop or finish the current assistant run first.")
        async with self.lock:
            self._require_public()
            if self.job and not self.job.done():
                raise PolicyViolation("Stop or finish the current assistant run first.")
            self.state = State.RUNNING
            self.recommendation = None
            try:
                if operation == "navigate":
                    await self.browser.navigate(CATALOG[target].url)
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
                    links = [key for key in snapshot["links"] if key in DESTINATIONS and key != snapshot["destination"]]
                    self._require_public()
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
        self.private_ready = False
        self.watch_stop.set()
        await self.watch_closed.wait()
        await self.browser.handoff(destination)
        self.private_ready = True

    async def take_control(self):
        self.handoff_pending = True
        self.cancel.set()
        try:
            async with self.lock:
                if self.state != State.PRIVATE:
                    destination = self.snapshot["destination"] if self.snapshot else None
                    await self._take_control(destination)
                return self.status()
        finally:
            self.handoff_pending = False

    def connect_watch(self):
        if (
            not self.watch_enabled or self.state == State.PRIVATE or self.handoff_pending
            or not self.watch_closed.is_set() or self.watch_stop.is_set()
        ):
            return None
        self.watch_closed.clear()
        return self.watch_stop

    def _say(self, role: str, message: str, topic: str | None = None):
        self.turn += 1
        self.conversation = [*self.conversation[-19:], {
            "id": self.turn, "role": role, "message": message, "topic": topic,
        }]

    async def start_agent(self, text: str, demo: bool):
        self._require_public()
        async with self.lock:
            self._require_public()
            if self.job and not self.job.done():
                raise PolicyViolation("The assistant is already running.")
            intent = agent.interpret(text) if not demo else agent.Intent()
            if intent.blocked:
                self._say("assistant", "sensitive")
                return self.status()
            if not demo and not intent.topics:
                self._say("assistant", "unsupported")
                return self.status()
            self.cancel = asyncio.Event()
            self.recommendation = None
            self._say("user", "demo" if demo else "request", intent.topics[0] if intent.topics else None)
            self.state = State.RUNNING
            self.job = asyncio.create_task(self._run_agent(intent.topics, demo))
            return self.status()

    async def stop_agent(self):
        self._require_public()
        self.cancel.set()
        return self.status()

    async def _next_model_step(self, topics, visited):
        self._require_public()
        model = asyncio.create_task(agent.propose(topics, self.snapshot, visited))
        stop = asyncio.create_task(self.cancel.wait())
        try:
            await asyncio.wait((model, stop), return_when=asyncio.FIRST_COMPLETED)
            if self.cancel.is_set():
                return None
            return model.result()
        finally:
            for task in (model, stop):
                if not task.done():
                    task.cancel()
            await asyncio.gather(model, stop, return_exceptions=True)

    async def _run_agent(self, topics: tuple[str, ...], demo: bool):
        async with self.lock:
            visited = []
            use_model = bool(os.environ.get("GEMINI_API_KEY")) and not demo
            demo_path = ("demo-home", "demo-services", "demo-signin")
            try:
                for index in range(agent.MAX_STEPS):
                    if self.cancel.is_set():
                        break
                    current = self.snapshot
                    if demo and index == len(demo_path):
                        break
                    goal = demo_path[index] if demo else topics[0]
                    step = agent.choose_fallback(goal, current)
                    if use_model and index < agent.MAX_STEPS - 1:
                        try:
                            proposed = await self._next_model_step(topics, visited)
                            if proposed is None:
                                break
                            if self._safe_step(proposed, topics, visited):
                                step = proposed
                            else:
                                use_model = False
                        except agent.MODEL_ERRORS:
                            self._record("Gemini unavailable. Continuing with the public catalog.")
                            use_model = False
                    if self.cancel.is_set():
                        break
                    if step.operation == "finish":
                        if demo:
                            continue
                        break
                    destination = step.destination
                    if step.operation == "click":
                        await self.browser.click(destination)
                    else:
                        await self.browser.navigate(CATALOG[destination].url)
                    self.snapshot = await self.browser.inspect()
                    visited.append(self.snapshot["destination"])
                    self._record(f"Opened {CATALOG[self.snapshot['destination']].label}.")
                    if self.cancel.is_set():
                        break
                    if self.snapshot["requiresControl"]:
                        self._say("assistant", "handoff")
                        await self._take_control(self.snapshot["destination"])
                        return
                    if not demo and self.snapshot["destination"] in topics:
                        break
                    if demo:
                        # Give the user time to see each page in the read-only desktop.
                        try:
                            await asyncio.wait_for(self.cancel.wait(), timeout=0.55)
                        except TimeoutError:
                            pass
                if self.cancel.is_set():
                    self.state = State.IDLE
                    self._say("assistant", "stopped")
                    self._record("Assistant run stopped.")
                elif self.snapshot and (demo or self.snapshot["destination"] in topics):
                    self.state = State.COMPLETED
                    self._say("assistant", "opened", self.snapshot["destination"])
                else:
                    self.state = State.ERROR
                    self._say("assistant", "failed")
                    self._record("No requested destination was reached.")
            except (PolicyViolation, BrowserUnavailable, Error, httpx.HTTPError, TimeoutError):
                if self.state != State.PRIVATE:
                    self.state = State.ERROR
                    self.snapshot = None
                self._say("assistant", "failed")
                self._record("The assistant could not complete this run.")

    def _safe_step(self, step: agent.ToolCall, topics: tuple[str, ...], visited: list[str]) -> bool:
        page = self.snapshot
        if step.operation == "finish":
            return step.destination is None and bool(page and page["destination"] in topics)
        if step.destination not in DESTINATIONS or step.destination in visited:
            return False
        if step.operation == "click":
            return bool(page and step.destination in page["links"])
        return step.destination in (*topics, "india", "services", "categories")

    async def shutdown(self):
        self.cancel.set()
        self.desktop_stop.set()
        self.watch_stop.set()
        if self.job:
            await self.job
        await self.browser.close()

    async def resume(self):
        async with self.lock:
            if self.state != State.PRIVATE:
                raise PolicyViolation("The assistant is already available.")
            self.desktop_stop.set()
            await self.desktop_closed.wait()
            await self.browser.discard_private()
            self.state = State.IDLE
            self.private_ready = False
            self.watch_stop = asyncio.Event()
            self._record("Assistant resumed in a fresh browser session.")
            return self.status()

    async def connect_desktop(self):
        async with self.lock:
            if (
                self.state != State.PRIVATE or not self.desktop_enabled or not self.private_ready
                or not self.desktop_closed.is_set() or self.desktop_stop.is_set()
            ):
                return None
            self.desktop_closed.clear()
            return self.desktop_stop
