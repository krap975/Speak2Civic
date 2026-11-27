import asyncio
import os
from contextlib import asynccontextmanager
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from playwright.async_api import Error
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from .browser import BrowserController, BrowserUnavailable
from .agent import Language
from .policy import CATALOG, PolicyViolation
from .session import AgentSession, PrivateMode


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal["navigate", "click", "scroll", "back", "inspect", "guide"]
    target: str | None = None


class AgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(default="", max_length=350)
    language: Language | None = None
    demo: StrictBool = False


class Resume(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    authorized: StrictBool


def valid_origin(request: Request | WebSocket) -> bool:
    origin = request.headers.get("origin")
    host = request.headers.get("host")
    return origin is None or origin in (f"http://{host}", f"https://{host}")


def create_app(browser=None, desktop_url: str | None = None, watch_url: str | None = None):
    session = AgentSession(browser or BrowserController(), bool(desktop_url), bool(watch_url))

    @asynccontextmanager
    async def lifespan(_app):
        yield
        await session.shutdown()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.middleware("http")
    async def protect_local_session(request: Request, call_next):
        if not valid_origin(request):
            return JSONResponse({"detail": "This request must come from the local app."}, status_code=403)
        if request.method == "POST" and request.headers.get("content-type", "").split(";")[0] != "application/json":
            return JSONResponse({"detail": "Use an application/json request."}, status_code=415)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_body(_request, _error):
        return JSONResponse({"detail": "Invalid request."}, status_code=422)

    @app.exception_handler(PolicyViolation)
    async def denied(_request, error):
        return JSONResponse({"detail": str(error)}, status_code=400)

    @app.exception_handler(PrivateMode)
    async def paused(_request, error):
        return JSONResponse({"detail": str(error)}, status_code=409)

    async def unavailable(_request, _error):
        return JSONResponse({"detail": "The browser or guidance service is unavailable."}, status_code=502)

    # Keep third-party exception details, which may include URLs, out of responses.
    for exception_type in (BrowserUnavailable, Error, httpx.HTTPError, TimeoutError):
        app.add_exception_handler(exception_type, unavailable)

    @app.get("/api/health")
    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/api/session")
    async def status():
        return session.status()

    @app.get("/api/destinations")
    async def destinations():
        return {key: item.label for key, item in CATALOG.items()}

    @app.post("/api/action")
    async def action(request: Action):
        if request.operation in {"navigate", "click"}:
            if request.target not in CATALOG:
                raise HTTPException(400, "Select an approved public destination.")
        elif request.operation == "scroll":
            if request.target not in {"up", "down"}:
                raise HTTPException(400, "Select a scroll direction.")
        elif request.target is not None:
            raise HTTPException(400, "This action takes no destination.")
        return await session.execute(request.operation, request.target)

    @app.post("/api/agent/run", status_code=202)
    async def run_agent(request: AgentRequest):
        return await session.converse(request.text, request.language, request.demo)

    @app.post("/api/agent/stop")
    async def stop_agent():
        return await session.stop_agent()

    @app.post("/api/privacy/take-control")
    async def take_control():
        return await session.take_control()

    @app.post("/api/privacy/resume")
    async def resume(request: Resume):
        if request.authorized is not True:
            raise HTTPException(422, "Explicit authorization is required.")
        return await session.resume()

    @app.websocket("/api/desktop")
    @app.websocket("/api/watch")
    async def desktop(socket: WebSocket):
        watching = socket.url.path == "/api/watch"
        upstream_url = watch_url if watching else desktop_url
        if not valid_origin(socket) or not upstream_url:
            await socket.close(code=1008)
            return
        stop = session.connect_watch() if watching else await session.connect_desktop()
        if stop is None:
            await socket.close(code=1008)
            return

        async def upload(upstream):
            while not stop.is_set():
                await upstream.send(await socket.receive_bytes())

        async def download(upstream):
            async for frame in upstream:
                if stop.is_set():
                    return
                if isinstance(frame, bytes):
                    await socket.send_bytes(frame)

        protocol = "binary" if "binary" in socket.scope.get("subprotocols", []) else None
        try:
            await socket.accept(subprotocol=protocol)
            async with connect(upstream_url, proxy=None, open_timeout=4, close_timeout=1) as upstream:
                tasks = [
                    asyncio.create_task(upload(upstream)),
                    asyncio.create_task(download(upstream)),
                    asyncio.create_task(stop.wait()),
                ]
                try:
                    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
        except (WebSocketDisconnect, WebSocketException, OSError, TimeoutError):
            pass
        finally:
            try:
                await socket.close()
            except (WebSocketDisconnect, RuntimeError, OSError):
                pass
            finally:
                (session.watch_closed if watching else session.desktop_closed).set()

    return app


app = create_app(
    desktop_url=os.environ.get("DESKTOP_WS_URL"), watch_url=os.environ.get("WATCH_WS_URL"),
)
