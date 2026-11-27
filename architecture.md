# Phase 1 architecture

The React app uses the same-origin FastAPI API. Compose publishes the frontend on loopback and runs a single in-memory backend session. Nginx serves the UI and noVNC assets. Xvfb provides the browser display. x11vnc and websockify listen inside the backend container, and a state-gated WebSocket lets the user control the display during handoff.

The assistant opens a curated catalog of public HTTPS URLs. Playwright intercepts Chromium's requests. The backend fetches approved HTML with a fresh cookie-free client, revalidates each redirect, and loads the document with scripts, forms, and subresources blocked. Public link clicks follow catalog destinations directly. Page inspection returns catalog IDs, counts, and scroll position. Gemini receives approved link IDs only when a user requests guidance and a key is configured.

Agent work moves from IDLE to RUNNING, then to COMPLETED, ERROR, or PRIVATE. Handoff clears the public summary and opens a fresh, user-operated Chromium context at the current official entry point. The human desktop follows normal browser behavior during this period. The assistant has no screenshot, DOM, or AI path into that context. Resume requires an explicit boolean and closes the desktop stream and private context before returning to IDLE. Browser windows, cookies, and form state from private control are discarded on resume.

Phase 1 is a local, single-user prototype. Speech synthesis offers English and Tamil guidance. Microphone capture and English, Tamil, and Tanglish intent handling belong to Phase 2.
