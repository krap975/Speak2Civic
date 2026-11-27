import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.browser import BrowserController, BrowserUnavailable
from app.main import create_app
from app.session import AgentSession, State


def mock_browser(*, sensitive=False):
    browser = AsyncMock(spec=BrowserController)
    browser.inspect.return_value = {
        "destination": "india",
        "links": ["services"],
        "headings": 1,
        "scrollPercent": 0,
        "requiresControl": sensitive,
        "canGoBack": False,
    }
    return browser


def test_health_catalog_and_keyless_action(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    browser = mock_browser()
    with TestClient(create_app(browser)) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/api/health").headers["Cache-Control"] == "no-store"
        assert client.get("/api/session").json()["state"] == "IDLE"
        assert "india" in client.get("/api/destinations").json()
        response = client.post("/api/action", json={"operation": "navigate", "target": "india"})
        assert response.json()["state"] == "COMPLETED"
        assert response.json()["page"]["destination"] == "india"
        browser.navigate.assert_awaited_once_with("https://www.india.gov.in/")
        guidance = client.post("/api/action", json={"operation": "guide"}).json()
        assert guidance["recommendation"] == "services"


def test_private_gate_and_explicit_resume(monkeypatch):
    browser = mock_browser()
    ai = AsyncMock()
    monkeypatch.setattr("app.session.recommend", ai)
    app = create_app(browser, desktop_url="ws://127.0.0.1:1")
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect), client.websocket_connect("/api/desktop"):
            pass
        client.post("/api/action", json={"operation": "navigate", "target": "india"})
        state = client.post("/api/privacy/take-control", json={}).json()
        assert state["state"] == "PRIVATE"
        assert state["page"] is None
        assert state["recommendation"] is None
        for operation, target in [
            ("navigate", "india"), ("click", "services"), ("scroll", "down"),
            ("back", None), ("inspect", None), ("guide", None),
        ]:
            response = client.post("/api/action", json={"operation": operation, "target": target})
            assert response.status_code == 409
        assert client.post("/api/action", json={"operation": "screenshot"}).status_code == 422
        browser.inspect.assert_awaited_once()
        browser.navigate.assert_awaited_once()
        browser.click.assert_not_awaited()
        browser.scroll.assert_not_awaited()
        browser.back.assert_not_awaited()
        ai.assert_not_awaited()
        for body in [{}, {"authorized": False}, {"authorized": "true"}, {"authorized": 1}]:
            assert client.post("/api/privacy/resume", json=body).status_code == 422
        assert client.get("/api/session").json()["state"] == "PRIVATE"
        assert client.post("/api/privacy/resume", json={"authorized": True}).json()["state"] == "IDLE"
        browser.discard_private.assert_awaited_once()


def test_sensitive_page_auto_handoff_and_failed_handoff_stays_private():
    browser = mock_browser(sensitive=True)
    browser.handoff.side_effect = BrowserUnavailable("mock internal detail")
    with TestClient(create_app(browser)) as client:
        response = client.post("/api/action", json={"operation": "navigate", "target": "india"})
        assert response.status_code == 502
        assert "mock internal detail" not in response.text
        assert client.get("/api/session").json()["state"] == "PRIVATE"
        browser.handoff.assert_awaited_once_with("india")


def test_unsafe_input_and_cross_origin_requests_are_rejected():
    browser = mock_browser()
    with TestClient(create_app(browser)) as client:
        body = {"operation": "navigate", "target": "https://example.test"}
        assert client.post("/api/action", json=body).status_code == 400
        response = client.post("/api/action", json={"secret": "do-not-reflect"})
        assert response.status_code == 422
        assert "do-not-reflect" not in response.text
        assert client.post("/api/privacy/take-control", json={}, headers={
            "Origin": "https://external.test",
        }).status_code == 403
        assert client.post("/api/privacy/take-control", content="{}").status_code == 415
        assert client.get("/health", headers={"Host": "external.test"}).status_code == 400
        browser.navigate.assert_not_awaited()


def test_failed_navigation_sets_error():
    browser = mock_browser()
    browser.navigate.side_effect = BrowserUnavailable("private exception detail")
    with TestClient(create_app(browser)) as client:
        response = client.post("/api/action", json={"operation": "navigate", "target": "india"})
        assert response.status_code == 502
        assert "private exception detail" not in response.text
        assert client.get("/api/session").json()["state"] == "ERROR"


@pytest.mark.asyncio
async def test_running_operation_drains_before_handoff_and_desktop_closes_before_resume():
    browser = mock_browser()
    entered = asyncio.Event()
    release = asyncio.Event()

    async def navigate(_url):
        entered.set()
        await release.wait()

    browser.navigate.side_effect = navigate
    session = AgentSession(browser, desktop_enabled=True)
    running = asyncio.create_task(session.execute("navigate", "india"))
    await entered.wait()
    assert session.status()["state"] == State.RUNNING
    handoff = asyncio.create_task(session.take_control())
    await asyncio.sleep(0)
    browser.handoff.assert_not_awaited()
    release.set()
    assert (await running)["page"] is None
    browser.inspect.assert_not_awaited()
    assert (await handoff)["state"] == State.PRIVATE
    stop = await session.connect_desktop()
    assert stop and await session.connect_desktop() is None
    resume = asyncio.create_task(session.resume())
    await stop.wait()
    browser.discard_private.assert_not_awaited()
    session.desktop_closed.set()
    assert (await resume)["state"] == State.IDLE
    assert await session.connect_desktop() is None


def test_desktop_frames_are_private_and_resume_closes_websocket(monkeypatch):
    from contextlib import asynccontextmanager
    from threading import Event

    uploaded = Event()

    class Upstream:
        async def send(self, frame):
            assert frame == b"test-user-input"
            uploaded.set()

        async def __aiter__(self):
            yield b"test-desktop-frame"
            await asyncio.Future()

    @asynccontextmanager
    async def upstream_connection(*_args, **_kwargs):
        yield Upstream()

    monkeypatch.setattr("app.main.connect", upstream_connection)
    with TestClient(create_app(mock_browser(), "ws://127.0.0.1:6080")) as client:
        assert client.post("/api/privacy/take-control", json={}).status_code == 200
        with pytest.raises(WebSocketDisconnect), client.websocket_connect(
            "/api/desktop", headers={"Origin": "https://external.test"},
        ):
            pass
        with client.websocket_connect("/api/desktop", subprotocols=["binary"]) as socket:
            assert socket.receive_bytes() == b"test-desktop-frame"
            socket.send_bytes(b"test-user-input")
            assert uploaded.wait(timeout=2)
            assert client.post("/api/privacy/resume", json={"authorized": True}).json()["state"] == "IDLE"
            with pytest.raises(WebSocketDisconnect):
                socket.receive_bytes()
        with pytest.raises(WebSocketDisconnect), client.websocket_connect("/api/desktop"):
            pass
