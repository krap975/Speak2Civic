# Speak2Civic

Speak2Civic helps Indian citizens explore official government services through guided browser controls and spoken guidance. Phase 1 provides a catalog of public pages, a sanitized browser summary, and interactive private control.

## Start locally

```sh
docker compose up --build
```

Open http://localhost:8080. Choose an official destination and select **Open**. Select **Take Control** to operate Chromium through noVNC. **Resume** closes the private browser and returns the assistant to its ready state.

The app starts without an API key. To enable Gemini's optional public-link recommendation, copy `.env.example` to `.env` and set `GEMINI_API_KEY`. The assistant stays within its public catalog. Use private control when the website requires authentication, CAPTCHA, payment, or submission.

## Verify

```sh
cd backend
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest
```

From `frontend`, run `npm ci && npm run build`. For keyless local development outside Docker, run `uvicorn app.main:app --port 8000 --no-access-log` from `backend` and `npm run dev` from `frontend`. Docker Compose supplies the interactive browser desktop.

See [architecture.md](architecture.md) for the Phase 1 security and runtime design.
