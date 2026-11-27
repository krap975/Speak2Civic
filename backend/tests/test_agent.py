import asyncio
import shutil
import time
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from app import agent
from app.browser import BrowserController
from app.demo import DEMO_HOME, DEMO_SERVICES, DEMO_SIGNIN
from app.main import create_app
from app.policy import DESTINATIONS, PolicyViolation
from app.session import AgentSession, PrivateMode, State


@pytest.mark.parametrize(("utterance", "topic"), [
    ("Where do I find driving licence details?", "transport"),
    ("கல்வி உதவித்தொகை எங்கே கிடைக்கும்?", "education"),
    ("Maruthuvam sevai enga kidaikkum?", "health"),
    ("I need the Tamil Nadu portal", "tamil-nadu"),
])
def test_interpret_languages(utterance, topic):
    assert agent.interpret(utterance).topics[0] == topic


@pytest.mark.parametrize("utterance", [
    "OTP abcdef for health", "password dummy-value", "pay for licence",
    "ஆதார் விவரம்", "hospital 123456", "mail test@example.test",
])
def test_sensitive_text_is_filtered(utterance):
    assert agent.interpret(utterance).blocked


def snapshot(destination, links=None, sensitive=False):
    return {
        "destination": destination, "links": links or [], "headings": 1,
        "scrollPercent": 0, "requiresControl": sensitive, "canGoBack": False,
        "context": {"url": DESTINATIONS[destination].url, "title": "Public", "headings": [], "text": [],
                    "elements": [{"kind": "link", "label": key, "identifier": f"catalog:{key}"} for key in (links or [])],
                    "destination": destination, "can_go_back": False, "scroll_percent": 0} if destination in DESTINATIONS else None,
    }


async def wait_for_job(session):
    await asyncio.wait_for(asyncio.shield(session.job), timeout=10)
    return session.status()


@pytest.mark.asyncio
async def test_keyless_real_route_uses_catalog_only(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    browser = AsyncMock(spec=BrowserController)
    browser.inspect.return_value = snapshot("education")
    model = AsyncMock()
    monkeypatch.setattr(agent, "propose", model)
    session = AgentSession(browser, False)
    await session.start_agent("கல்வி உதவித்தொகை", False)
    result = await wait_for_job(session)
    assert result["state"] == State.COMPLETED
    browser.navigate.assert_awaited_once_with(DESTINATIONS["education"].url)
    model.assert_not_awaited()


@pytest.mark.asyncio
async def test_bounded_validated_model_calls(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder")
    browser = AsyncMock(spec=BrowserController)
    browser.inspect.side_effect = [snapshot("india", ["services"]), snapshot("services", ["transport"]), snapshot("transport")]
    model = AsyncMock(side_effect=[
        agent.ToolCall(operation="navigate", destination="india"),
        agent.ToolCall(operation="click", identifier="catalog:services"),
        agent.ToolCall(operation="navigate", destination="https://example.test"),
    ])
    monkeypatch.setattr(agent, "propose", model)
    session = AgentSession(browser, False)
    await session.start_agent("driving licence", False)
    result = await wait_for_job(session)
    assert result["state"] == State.COMPLETED
    assert result["page"]["destination"] == "transport"
    assert model.await_count <= agent.MAX_STEPS
    assert all(call.args[0] == ("transport",) for call in model.await_args_list)
    assert [call.args[0] for call in browser.click_identifier.await_args_list] == ["catalog:services", "catalog:transport"]
    browser.navigate.assert_awaited_once_with(DESTINATIONS["india"].url)


@pytest.mark.asyncio
async def test_stop_cancels_model_without_browser_side_effect(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder")
    entered = asyncio.Event()
    ended = asyncio.Event()

    async def blocked(*_args):
        entered.set()
        try:
            await asyncio.Future()
        finally:
            ended.set()

    monkeypatch.setattr(agent, "propose", blocked)
    browser = AsyncMock(spec=BrowserController)
    session = AgentSession(browser, False)
    await session.start_agent("licence", False)
    await entered.wait()
    await session.stop_agent()
    assert (await wait_for_job(session))["state"] == State.IDLE
    assert ended.is_set()
    browser.navigate.assert_not_awaited()


@pytest.mark.asyncio
async def test_handoff_drains_watch_and_blocks_agent(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    browser = AsyncMock(spec=BrowserController)
    session = AgentSession(browser, True, True)
    watch = session.connect_watch()
    handoff = asyncio.create_task(session.take_control())
    await watch.wait()
    assert session.connect_watch() is None
    with pytest.raises(PrivateMode):
        await session.start_agent("health", False)
    browser.handoff.assert_not_awaited()
    session.watch_closed.set()
    assert (await handoff)["state"] == State.PRIVATE
    await session.resume()
    assert session.connect_watch() is not None


def test_demo_runs_end_to_end_and_blocks_private_commands(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    if executable := shutil.which("chromium"):
        monkeypatch.setenv("CHROMIUM_EXECUTABLE", executable)
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("PRIVATE_DISPLAY", raising=False)

    def network_forbidden(_request):
        pytest.fail("The local demo unexpectedly attempted portal network access")

    browser = BrowserController(httpx.MockTransport(network_forbidden))
    with TestClient(create_app(browser)) as client:
        refused = client.post("/api/agent/run", json={"text": "OTP fake-secret", "language": "en-IN"})
        assert refused.json()["conversation"][-1]["message"] == "sensitive"
        assert "fake-secret" not in refused.text
        result = client.post("/api/agent/run", json={"demo": True})
        assert result.status_code == 202
        assert result.json()["state"] == "RUNNING"
        # Two isolated Chromium processes can start slowly on Windows CI.
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            state = client.get("/api/session").json()
            if state["desktopReady"]:
                break
            assert state["state"] != "ERROR"
            time.sleep(0.05)
        assert state["state"] == "PRIVATE" and state["desktopReady"]
        assert state["page"] is None
        assert [entry for entry in state["activity"] if entry.startswith("Opened ")] == [
            "Opened Practice portal.", "Opened Practice services directory.", "Opened Practice sign-in.",
        ]
        assert client.post("/api/agent/run", json={"demo": True}).status_code == 409
        assert client.post("/api/privacy/resume", json={"authorized": False}).status_code == 422
        assert client.post("/api/privacy/resume", json={"authorized": True}).json()["state"] == "IDLE"


@pytest.mark.asyncio
async def test_dummy_login_stays_in_private_browser(monkeypatch):
    if executable := shutil.which("chromium"):
        monkeypatch.setenv("CHROMIUM_EXECUTABLE", executable)
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("PRIVATE_DISPLAY", raising=False)
    browser = BrowserController()
    try:
        for url in (DEMO_HOME, DEMO_SERVICES, DEMO_SIGNIN):
            await browser.navigate(url)
        assert (await browser.inspect())["requiresControl"]
        await browser.handoff("demo-signin")
        # Test code simulates human input. The product does not access this page.
        page = browser.context.pages[0]
        await page.get_by_label("Demo passphrase").fill("practice-demo")
        await page.get_by_role("button", name="Check dummy passphrase").click()
        assert "Practice sign-in complete" in await page.get_by_role("status").inner_text()
        with pytest.raises(PolicyViolation):
            await browser.inspect()
        await browser.discard_private()
        assert page.is_closed()
    finally:
        await browser.close()


@pytest.mark.asyncio
async def test_gemini_function_declaration_and_public_only_payload(monkeypatch):
    generate = AsyncMock(return_value={"candidates": [{"content": {"parts": [{
        "functionCall": {
            "name": "browser_step",
            "args": {"operation": "click", "identifier": "catalog:services"},
        },
    }]}}]})
    monkeypatch.setattr(agent, "generate", generate)
    page = {**snapshot("india", ["services", "demo-home"]), "raw": "untrusted page message"}
    result = await agent.propose(("services",), page, [])
    assert result.operation == "click" and result.identifier == "catalog:services"
    payload, = generate.await_args.args
    assert payload["toolConfig"]["functionCallingConfig"]["mode"] == "ANY"
    assert "untrusted page message" not in str(payload)
    assert "demo-home" not in str(payload)


@pytest.mark.asyncio
async def test_stop_during_browser_load_drains_and_prevents_later_steps(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    started = asyncio.Event()
    finish = asyncio.Event()
    browser = AsyncMock(spec=BrowserController)
    browser.inspect.return_value = snapshot("demo-home", ["demo-services"])

    async def load(_url):
        started.set()
        await finish.wait()

    browser.navigate.side_effect = load
    session = AgentSession(browser, False)
    await session.start_agent("", True)
    await started.wait()
    await session.stop_agent()
    assert not session.job.done()
    finish.set()
    result = await wait_for_job(session)
    assert result["state"] == State.IDLE
    browser.navigate.assert_awaited_once_with(DEMO_HOME)
    browser.click.assert_not_awaited()
    browser.handoff.assert_not_awaited()
