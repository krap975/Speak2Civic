import asyncio
import os
from enum import StrEnum

import httpx
from playwright.async_api import Error

from . import agent, conversation
from .browser import BrowserController, BrowserUnavailable
from .policy import CATALOG, DESTINATIONS, SERVICE_PAGES, related_pages, PolicyViolation
from .reasoning import recommend, failure_kind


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
    def __init__(self, browser: BrowserController, desktop_enabled: bool, watch_enabled: bool = False,
                 action_budget: int | None = None, task_timeout: float | None = None):
        self.action_budget = int(os.environ.get("AGENT_ACTION_BUDGET", agent.MAX_STEPS)) if action_budget is None else action_budget
        self.task_timeout = float(os.environ.get("AGENT_TASK_TIMEOUT_SECONDS", 120)) if task_timeout is None else task_timeout
        if not 1 <= self.action_budget <= 32 or not 0 < self.task_timeout <= 300:
            raise ValueError("Agent budget must be 1..32 and timeout must be >0..300 seconds")
        self.memory = conversation.Memory()
        self.provider_status = {"mode": "deterministic", "status": "keyless" if not os.environ.get("GEMINI_API_KEY") else "not_requested"}
        self._remembered_actions = 0
        self.task: agent.TaskState | None = None
        self.browser = browser
        self.desktop_enabled = desktop_enabled
        self.watch_enabled = watch_enabled
        self.watch_stop = asyncio.Event()
        self.watch_closed = asyncio.Event()
        self.watch_closed.set()
        self.private_ready = False
        self.job = None
        self.planning_task = None
        self.cancel = asyncio.Event()
        self.handoff_pending = False
        self.conversation: list[dict] = []
        self.turn = 0
        self.state = State.IDLE
        self.lock = asyncio.Lock()
        self._shutdown_lock = asyncio.Lock()
        self._closing = False
        self.snapshot = None
        self.recommendation = None
        self.activity: list[str] = []
        self.desktop_stop = asyncio.Event()
        self.desktop_closed = asyncio.Event()
        self.desktop_closed.set()

    def _record(self, message: str):
        self.activity = [*self.activity[-19:], message]

    def _sync_memory(self):
        public = self.state != State.PRIVATE and not self.handoff_pending
        self.memory.public_context = agent.PageContext.model_validate(self.snapshot["context"]) if public and self.snapshot and self.snapshot.get("context") else None
        if public and self.memory.public_context:
            context = self.memory.public_context
            scope = related_pages(self.memory.current_goal)
            pages = [page for page in self.memory.evidence_pages if page.destination in scope] if context.destination in scope else []
            self.memory.evidence_pages = [page for page in pages if page.url != context.url] + [context]
            self.memory.evidence_pages = self.memory.evidence_pages[-3:]
        if self.task:
            fresh = self.task.completed_actions[self._remembered_actions:]
            self.memory.completed_steps = [*self.memory.completed_steps, *fresh][-32:]
            self._remembered_actions = len(self.task.completed_actions)
            self.memory.task_status = self.task.progress
        else:
            self.memory.task_status = self.state.lower()
        if self.state == State.RUNNING:
            self.memory.task_status = "running"
        elif self.state == State.ERROR:
            self.memory.task_status = "failed"
        if not public:
            self.memory.public_context = None
            self.memory.evidence_pages = []
            self.memory.pending_question = None
            self.memory.task_status = "private"

    def status(self):
        self._sync_memory()
        return {
            "provider": self.provider_status,
            "memory": self.memory.model_dump(),
            "task": self.task.model_dump() if self.task else None,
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
        if self._closing:
            raise PolicyViolation("The assistant is shutting down.")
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
            before = self.snapshot["destination"] if self.snapshot else None
            try:
                if operation == "navigate":
                    await self.browser.navigate(CATALOG[target].url)
                elif operation == "click":
                    await self.browser.click(target)
                elif operation == "scroll":
                    await self.browser.scroll(target)
                elif operation == "back":
                    await self.browser.back()

                if self.handoff_pending:
                    return self.status()
                self._require_public()
                snapshot = await self.browser.inspect()
                if self.handoff_pending:
                    return self.status()
                if snapshot["requiresControl"]:
                    await self._take_control(snapshot["destination"])
                    return self.status()
                self.snapshot = snapshot
                if operation in ("navigate", "click"):
                    self.memory.current_goal = target
                    self.memory.selected_service = target
                    self.memory.pending_question = None
                    self.task = None
                    self._remembered_actions = 0
                    self.memory.completed_steps = [agent.CompletedAction(
                        action=agent.ToolCall(operation="navigate", destination=target) if operation == "navigate" else
                               agent.ToolCall(operation="click", identifier=f"catalog:{target}"),
                        before=before, after=snapshot["destination"], verified=snapshot["destination"] == target)]
                if operation == "guide":
                    links = [key for key in snapshot["links"] if key in DESTINATIONS and key != snapshot["destination"]]
                    self._require_public()
                    self.planning_task = asyncio.create_task(recommend(links))
                    try:
                        self.recommendation = await self.planning_task or next(iter(links), None)
                    except asyncio.CancelledError:
                        if not self.handoff_pending and not self.cancel.is_set():
                            raise
                        if not self.handoff_pending:
                            self.state = State.IDLE
                        return self.status()
                    finally:
                        self.planning_task = None
                self.state = State.COMPLETED
                self._record(ACTIVITY[operation])
                return self.status()
            except (PolicyViolation, BrowserUnavailable, Error, httpx.HTTPError, TimeoutError):
                if self.handoff_pending:
                    return self.status()
                # An unsuccessful handoff must still leave the assistant paused.
                if self.state != State.PRIVATE:
                    self.state = State.ERROR
                self._record("The operation could not be completed.")
                if operation != "guide":
                    self.snapshot = None
                raise

    async def _take_control(self, destination: str | None):
        self.state = State.PRIVATE
        self.browser.suspended = True
        if self.task:
            self.task.context = None
            self.task.progress = "waiting"
            self.task.termination_reason = "private_takeover"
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
        destination = self.snapshot["destination"] if self.snapshot else None
        self.snapshot = None
        if self.task:
            self.task.context = None
        self.watch_stop.set()
        self.browser.suspended = True
        self.cancel.set()
        if self.planning_task:
            self.planning_task.cancel()
        try:
            async with self.lock:
                if self.state != State.PRIVATE:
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

    def _respond(self, code: str):
        language = self.memory.language
        self._say("assistant", code)
        self.conversation[-1].update(text=conversation.MESSAGES[language][code], sources=[], language=language)
        if code == "preference":
            destination = DESTINATIONS["tamil-nadu"]
            self.conversation[-1]["sources"] = [{"url": destination.url, "label": destination.label}]

    async def converse(self, text: str, language: agent.Language | None = None, demo: bool = False):
        self._require_public()
        recognized = agent.interpret(text)
        turn = conversation.classify(text, self.memory)
        if language is not None:
            self.memory.language = language
        if turn.language:
            self.memory.language = turn.language
        self.memory.last_turn = turn.kind
        if recognized.jurisdiction == "Tamil Nadu":
            self.memory.state = "Tamil Nadu"
        if turn.kind in ("documents", "fees", "eligibility", "procedure", "next"):
            self.memory.requested_information = turn.kind
        if demo:
            return await self.start_agent("", True)
        if turn.kind == "sensitive":
            self._respond("sensitive")
            return self.status()
        self._say("user", turn.kind, turn.topic)
        if turn.kind == "stop":
            await self.stop_agent()
            self._respond("stopped")
            return self.status()
        active = self.job and not self.job.done()
        if turn.kind in ("new_task", "clarification"):
            if self.planning_task:
                self.cancel.set()
                self.planning_task.cancel()
            if active:
                self.cancel.set()
                await self.job
            self._require_public()
            # Pass only a recognized catalog label into the existing task loop.
            return await self.start_agent(turn.topic.replace("-", " "), False, recognized)
        if turn.kind in ("preference", "clarification_state"):
            self.memory.state = "Tamil Nadu"
            self.memory.pending_question = None if self.memory.current_goal else "service"
            self._respond("preference")
            if turn.kind == "clarification_state" and self.memory.current_goal and not active:
                return await self.start_agent(self.memory.current_goal.replace("-", " "), False)
            if self.memory.pending_question:
                self._respond("service")
            return self.status()
        if turn.kind in ("ask_state", "clarify"):
            if turn.topic:
                self.memory.current_goal = turn.topic
                self.memory.selected_service = turn.topic
            self.memory.pending_question = "state" if turn.kind == "ask_state" else "service"
            self._respond(self.memory.pending_question)
            return self.status()
        if active:
            self._respond("busy")
            return self.status()
        if turn.kind == "continue" and self.memory.current_goal and self.task and self.task.progress != "completed":
            return await self.start_agent(self.memory.current_goal.replace("-", " "), self.memory.current_goal.startswith("demo-"))
        if turn.kind == "back":
            if not self.snapshot or not self.snapshot["canGoBack"]:
                self._respond("unverified")
                return self.status()
            before = self.snapshot["destination"]
            await self.execute("back")
            self._require_public()
            if self.snapshot:
                self.memory.completed_steps = [*self.memory.completed_steps, agent.CompletedAction(
                    action=agent.ToolCall(operation="back"), before=before,
                    after=self.snapshot["destination"], verified=before != self.snapshot["destination"])][-32:]
        async with self.lock:
            self._require_public()
            self.cancel = asyncio.Event()
            if self.snapshot or getattr(self.browser, "page", None) is not None:
                observed = await self.browser.inspect()
                if self.handoff_pending or self.cancel.is_set():
                    return self.status()
                if observed["requiresControl"]:
                    self._say("assistant", "handoff")
                    await self._take_control(observed["destination"])
                    return self.status()
                self.snapshot = observed
            self._sync_memory()
            kind = self.memory.requested_information if turn.kind == "language" else "next" if turn.kind == "back" else turn.kind
            reply = await self._ground_current(kind)
            if reply is not None and self.state != State.PRIVATE and not self.handoff_pending and not self.cancel.is_set():
                self._publish_reply(reply)
            return self.status()

    def _publish_reply(self, reply: dict):
        if reply.get("needs_exploration") and self.task and self.task.progress == "completed" and related_pages(self.memory.current_goal):
            self.task.progress = "waiting"
            self.task.termination_reason = "insufficient_evidence"
            self.state = State.IDLE
            self._record("Public page reached, but the requested information remains unverified.")
        self._say("assistant", "guidance")
        reply = {key: value for key, value in reply.items() if key not in ("needs_exploration", "next_action")}
        self.conversation[-1].update(reply)
        self.provider_status = {"mode": reply.get("response_mode", "deterministic"), "status": reply.get("diagnostic", "not_requested")}
        self._record(f"Public answer: {self.provider_status['mode']} ({self.provider_status['status']}).")

    async def _ground_current(self, kind: str):
        try:
            async with asyncio.timeout(min(self.task_timeout, 90)):
                return await self._grounded_loop(kind)
        except TimeoutError:
            self._record("Public answer timed out; no generated claims were accepted.")
            return {"text": conversation.MESSAGES[self.memory.language]["unverified"], "language": self.memory.language,
                    "sources": [], "response_mode": "deterministic", "diagnostic": "timeout"}

    async def _grounded_loop(self, kind: str):
        visited = {page.destination for page in self.memory.evidence_pages}
        reply = None
        for index in range(3):  # At most two further approved navigations per question.
            if self.cancel.is_set() or self.handoff_pending:
                return None
            self._require_public()
            self._sync_memory()
            self.planning_task = asyncio.create_task(conversation.guidance(
                kind, self.memory.public_context, self.memory.language, self.memory.current_goal,
                bool(os.environ.get("GEMINI_API_KEY")), self.memory.evidence_pages, self.memory.service_variant, self.memory.state))
            try:
                reply = await self.planning_task
            except asyncio.CancelledError:
                if self.handoff_pending:
                    return None
                if not self.cancel.is_set():
                    raise
                self._respond("stopped")
                return None
            finally:
                self.planning_task = None
            if self.cancel.is_set() or self.handoff_pending:
                return None
            self._require_public()
            proposed = reply.get("next_action")
            pages = related_pages(self.memory.current_goal)
            if not reply.get("needs_exploration") or not pages or index == 2:
                break
            if self.task and self.task.remaining_budget <= 0:
                break
            preferred = [page for page in pages if ("fee" in page if kind == "fees" else "document" in page if kind == "documents" else False)]
            target = next((page for page in (*preferred, *pages) if page not in visited), None)
            if proposed:
                candidate = agent.ToolCall.model_validate(proposed)
                if candidate.operation == "navigate" and candidate.destination in pages and candidate.destination not in visited:
                    target = candidate.destination
                elif candidate.operation == "click" and candidate.identifier and candidate.identifier[8:] in pages and candidate.identifier[8:] not in visited and self._safe_step(candidate, (self.memory.current_goal,), []):
                    target = candidate.identifier[8:]
            if not target:
                break
            visited.add(target)
            step = agent.ToolCall(operation="navigate", destination=target)
            if not self._safe_step(step, (self.memory.current_goal,), []):
                break
            before = self.snapshot["destination"] if self.snapshot else None
            if self.task:
                self.task.remaining_budget -= 1
            self._record(f"Checking additional official evidence: {CATALOG[target].label}.")
            try:
                await self.browser.navigate(CATALOG[target].url)
                if self.cancel.is_set() or self.handoff_pending:
                    return None
                self._require_public()
                observed = await self.browser.inspect()
                if self.cancel.is_set() or self.handoff_pending:
                    return None
                self.snapshot = observed
                if observed["requiresControl"]:
                    self._say("assistant", "handoff")
                    await self._take_control(observed["destination"])
                    return None
                if observed["destination"] not in pages:
                    raise PolicyViolation("The evidence page left the service scope.")
                completed = agent.CompletedAction(action=step, before=before, after=observed["destination"], verified=True)
                if self.task:
                    self.task.completed_actions.append(completed)
                    self._update_context()
                else:
                    self.memory.completed_steps = [*self.memory.completed_steps, completed][-32:]
                self._sync_memory()
            except (PolicyViolation, BrowserUnavailable, Error, httpx.HTTPError, TimeoutError):
                if self.handoff_pending or self.cancel.is_set():
                    return None
                self._record("Additional official page unavailable; retaining previously observed evidence.")
                reply["diagnostic"] = "source_unavailable"
                break
        return reply

    async def start_agent(self, text: str, demo: bool, intent_override: agent.Intent | None = None):
        self._require_public()
        async with self.lock:
            self._require_public()
            if self.job and not self.job.done():
                raise PolicyViolation("The assistant is already running.")
            intent = (intent_override or agent.interpret(text)) if not demo else agent.Intent()
            if intent.blocked:
                self._say("assistant", "sensitive")
                return self.status()
            if not demo and not intent.topics:
                self._say("assistant", "unsupported")
                return self.status()
            self.cancel = asyncio.Event()
            self.recommendation = None
            self._say("user", "demo" if demo else "request", intent.topics[0] if intent.topics else None)
            self.memory.current_goal = intent.topics[0] if intent.topics else "demo-signin"
            self.memory.selected_service = self.memory.current_goal
            self.memory.pending_question = None
            self.memory.completed_steps = []
            self.memory.evidence_pages = []
            self.memory.requested_information = intent.requested_information
            self.memory.service_variant = intent.service_variant
            self.browser.observation_focus = intent.service_variant
            if intent.jurisdiction == "Tamil Nadu":
                self.memory.state = "Tamil Nadu"
            self._remembered_actions = 0
            self.task = agent.TaskState(goals=list(intent.topics) if not demo else ["demo-signin"],
                                        demo=demo, remaining_budget=self.action_budget)
            self.state = State.RUNNING
            self.job = asyncio.create_task(self._run_agent(intent.topics, demo))
            return self.status()

    async def stop_agent(self):
        self._require_public()
        self.cancel.set()
        if self.planning_task:
            self.planning_task.cancel()
        return self.status()

    async def _next_model_step(self, topics, visited):
        self._require_public()
        model = asyncio.create_task(agent.propose(topics, self.snapshot, visited,
                                                self.task.remaining_budget if self.task else self.action_budget))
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

    def _end_task(self, reason: str, progress: str = "failed"):
        if reason == "clarification_required":
            self.memory.pending_question = "service"
        self.task.termination_reason = reason
        self.task.progress = progress
        self.state = State.COMPLETED if progress == "completed" else State.IDLE if progress in ("stopped", "waiting") else State.ERROR
        self._record(f"Task ended: {reason.replace('_', ' ')}.")
        if progress == "completed":
            self._say("assistant", "opened", self.snapshot["destination"])
        elif progress == "stopped":
            self._say("assistant", "stopped")
        elif progress == "failed":
            self._say("assistant", "failed")

    def _update_context(self):
        self.task.context = agent.PageContext.model_validate(self.snapshot["context"]) if self.snapshot and self.snapshot.get("context") else None

    def _goal_reached(self):
        return bool(self.snapshot and self.snapshot["destination"] in self.task.goals)

    async def _run_agent(self, topics: tuple[str, ...], demo: bool):
        async with self.lock:
            try:
                async with asyncio.timeout(self.task_timeout):
                    await self._execution_loop(topics, demo)
                    if not demo and self.task.progress == "completed" and not self.cancel.is_set():
                        self._sync_memory()
                        reply = await self._ground_current(self.memory.requested_information)
                        if reply is not None and not self.cancel.is_set() and not self.handoff_pending and self.state != State.PRIVATE:
                            self._publish_reply(reply)
            except TimeoutError:
                self.snapshot = None
                self.task.context = None
                if self.state != State.PRIVATE:
                    self._end_task("timeout")
                else:
                    self._record("Private browser startup timed out; assistant remains paused.")
            except PrivateMode:
                self._end_task("private_takeover", "waiting")
            except (PolicyViolation, BrowserUnavailable, Error, httpx.HTTPError, ValueError):
                self.snapshot = None
                self.task.context = None
                if self.handoff_pending:
                    self._end_task("private_takeover", "waiting")
                elif self.state != State.PRIVATE:
                    self._end_task("browser_error")
                else:
                    self._record("Private browser could not start; assistant remains paused.")

    async def _execution_loop(self, topics, demo):
        visited = []
        seen = set()
        use_model = bool(os.environ.get("GEMINI_API_KEY")) and not demo
        demo_path = ("demo-home", "demo-services", "demo-signin")
        # Re-observe an existing page rather than trusting a previous task's snapshot.
        if (self.snapshot or getattr(self.browser, "page", None) is not None) and not self.cancel.is_set():
            self._require_public()
            observed = await self.browser.inspect()
            if self.cancel.is_set():
                self._end_task("private_takeover" if self.handoff_pending else "cancelled", "waiting" if self.handoff_pending else "stopped")
                return
            self.snapshot = observed
            self._update_context()
            visited.append(self.snapshot["destination"])
        while True:
            if self.cancel.is_set():
                self._end_task("private_takeover" if self.handoff_pending else "cancelled", "waiting" if self.handoff_pending else "stopped")
                return
            self._require_public()
            if not self.task.remaining_budget:
                self._end_task("action_budget_exhausted")
                return
            if self.snapshot and self.snapshot["requiresControl"]:
                self._say("assistant", "handoff")
                await self._take_control(self.snapshot["destination"])
                return
            if self._goal_reached():
                self._end_task("goal_reached", "completed")
                return
            current = self.snapshot
            goal = demo_path[min(len(visited), 2)] if demo else topics[0]
            step = agent.choose_fallback(goal, current)
            if use_model and self.task.remaining_budget > 1:
                try:
                    proposed = await self._next_model_step(topics, visited)
                    if proposed is None:
                        continue
                    if self._safe_step(proposed, topics, []):
                        step = proposed
                    else:
                        use_model = False
                        self._record("Rejected unsafe model action; using the public catalog.")
                except agent.MODEL_ERRORS as error:
                    self.provider_status = {"mode": "deterministic", "status": failure_kind(error)}
                    self._record(f"Public planning fallback: {failure_kind(error)}.")
                    use_model = False
                    self._record("Gemini unavailable. Continuing with the public catalog.")
            if self.cancel.is_set():
                continue
            self._require_public()
            before = current["destination"] if current else None
            fingerprint = (before, current.get("scrollPercent") if current else None,
                           step.model_dump_json())
            if fingerprint in seen:
                self._end_task("repeated_action")
                return
            seen.add(fingerprint)
            target = step.destination if step.operation == "navigate" else step.identifier.removeprefix("catalog:") if step.operation == "click" else None
            if target and target in visited:
                self._end_task("navigation_loop")
                return
            self.task.remaining_budget -= 1
            self._record(f"Step {self.action_budget - self.task.remaining_budget}: {step.operation}; {self.task.remaining_budget} actions remaining.")
            if step.operation == "takeover":
                self.task.completed_actions.append(agent.CompletedAction(action=step, before=before, after=None, verified=True))
                await self._take_control(before)
                return
            if step.operation == "clarify":
                self.task.completed_actions.append(agent.CompletedAction(action=step, before=before, after=before, verified=True))
                self._record("Please choose a specific public service topic to continue.")
                self._end_task("clarification_required", "waiting")
                return
            if step.operation in ("finish", "complete"):
                # A model assertion is never evidence of completion.
                self._end_task("goal_reached" if self._goal_reached() else "unverified_completion",
                               "completed" if self._goal_reached() else "failed")
                return
            if step.operation == "navigate":
                await self.browser.navigate(CATALOG[target].url)
            elif step.operation == "click":
                await self.browser.click_identifier(step.identifier)
            elif step.operation == "scroll":
                await self.browser.scroll(step.direction)
            elif step.operation == "back":
                await self.browser.back()
            # Drain an issued browser operation, but never observe after a stop or takeover request.
            if self.cancel.is_set():
                continue
            self._require_public()
            self.snapshot = await self.browser.inspect()
            if self.cancel.is_set():
                self.snapshot = None
                self.task.context = None
                continue
            self._update_context()
            after = self.snapshot["destination"]
            verified = (after == target or self._goal_reached()) if target else True
            if step.operation == "scroll":
                verified = before == after and current["scrollPercent"] != self.snapshot["scrollPercent"]
            elif step.operation == "back":
                verified = before != after
            self.task.completed_actions.append(agent.CompletedAction(action=step, before=before, after=after, verified=verified))
            navigation_loop = step.operation in ("navigate", "click", "back") and after in visited
            if step.operation in ("navigate", "click", "back"):
                visited.append(after)
                self._record(f"Opened {CATALOG[after].label}.")
            if step.operation == "guide":
                self._record("Use the public service links; request private control for forms or sign-in.")
            if self.snapshot["requiresControl"]:
                self._say("assistant", "handoff")
                await self._take_control(after)
                return
            if navigation_loop:
                self._end_task("navigation_loop")
                return
            if not verified:
                self._end_task("no_progress")
                return
            if self._goal_reached():
                self._end_task("goal_reached", "completed")
                return
            if demo:
                try:
                    await asyncio.wait_for(self.cancel.wait(), timeout=0.55)
                except TimeoutError:
                    pass

    def _safe_step(self, step: agent.ToolCall, topics: tuple[str, ...], visited: list[str]) -> bool:
        page = self.snapshot
        if step.operation in ("finish", "complete", "clarify", "takeover"):
            return True
        if step.operation in ("scroll", "inspect", "guide"):
            return bool(page)
        if step.operation == "back":
            return bool(page and page["canGoBack"])
        if step.operation == "click":
            identifiers = [item["identifier"] for item in (page.get("context") or {}).get("elements", []) if item["kind"] == "link"] if page else []
            return bool(step.identifier in identifiers and step.identifier.startswith("catalog:")
                        and step.identifier[8:] in DESTINATIONS and step.identifier[8:] in page["links"])
        return step.destination in DESTINATIONS and step.destination not in visited and step.destination in (*topics, *related_pages(self.memory.current_goal), "india", "services", "categories")

    async def shutdown(self):
        async with self._shutdown_lock:
            if self._closing:
                return
            self._closing = True
            self.cancel.set()
            self.desktop_stop.set()
            self.watch_stop.set()
            if self.planning_task:
                self.planning_task.cancel()
                await asyncio.gather(self.planning_task, return_exceptions=True)
            if self.job:
                await asyncio.gather(self.job, return_exceptions=True)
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
