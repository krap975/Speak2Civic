# Speak2Civic

Speak2Civic helps people find public information on official Indian government websites. Ask in English, Tamil, or Tanglish, watch the assistant navigate, and take control for interactions that require personal information.

## Start on your PC

Install Docker Desktop (Windows or macOS), or Docker Engine with the Compose plugin (Linux). Start Docker, then run:

```sh
git clone https://github.com/krap975/Speak2Civic.git
cd Speak2Civic
docker compose up --build
```

Open **http://localhost:8080**. The first build downloads Chromium and other dependencies. Keep the app bound to localhost. Stop it with Ctrl+C, then run `docker compose down` to remove the containers. If a low-disk Docker installation struggles to build both images, free Docker disk space and build the services one at a time with `docker compose build frontend` and `docker compose build backend`, then run `docker compose up`. If your network uses a trusted TLS-inspection CA, supply its PEM bundle as the `build_ca` BuildKit secret for both services. The Dockerfiles keep that build certificate out of the images.

### Keyless demo

1. Select **Try the simulated portal**. The assistant opens a fictional public portal, follows the practice service link, and reaches the practice sign-in page.
2. When **Private control** appears, enter the dummy passphrase `practice-demo` in the browser panel and select **Check dummy passphrase**. Use dummy information only. The simulation checks the input inside the private page and makes no server request.
3. Select **Resume**. The private browser closes and the assistant becomes available again.

### Real public information

- Type “Where do I find driving licence information?”, “கல்வி உதவித்தொகை எங்கே கிடைக்கும்?”, or “Maruthuvam sevai enga kidaikkum?”. Keyless mode matches supported public topics locally.
- Use **Speak** with a Chromium browser that supports on-device Web Speech recognition and has the selected language pack. Tanglish uses the English (India) recognizer and accepts mixed-language intent keywords. Text input is always available.
- Turn **Voice on** for spoken replies. Available voices and Tamil pronunciation depend on the browser and operating system.
- Choose an official public destination directly from the browser panel. **Stop** cancels reasoning and prevents subsequent steps. A public page load already in progress drains before control changes.

### Optional Gemini

Copy `.env.example` to `.env` and set `GEMINI_API_KEY` in that file. The default model is `gemini-flash-latest`. Set `GEMINI_MODEL` to use a different Gemini model that supports function calling. Recreate the backend with `docker compose up -d --force-recreate backend`. Gemini selects among recognized concepts and returns a structured browser tool call. If the call fails or requests an unsupported step, Speak2Civic falls back to the local catalog. The practice demo always runs locally.

### Privacy and limits

Speak2Civic is a single-user local application. The assistant can fetch only specific public HTTPS pages and validates every redirect. It does not execute portal scripts, submit forms, or automate sign-in, OTPs, CAPTCHAs, payments, or official submissions. Public pages that depend on JavaScript may look different in the read-only browser.

Keep personal information out of the assistant input. Conversations retain topic labels and fixed responses in memory. The model receives only approved catalog identifiers, with no raw transcript, webpage content, or credentials. On-device speech is required for microphone input. The assistant pauses its microphone controls and browser/model operations for private handoff.

**Take Control** opens a separate browser and display at the approved public entry page. The private browser is operated by the user and can follow links like a normal browser. Resume explicitly closes that private browser, discarding its cookies, form state, and navigation history. The public viewer never attaches to the private display.

## Develop and test

From a Python 3.12 environment:

```sh
cd backend
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest
```

From `frontend`, use Node.js 24 and run `npm ci && npm run build`. For development without Docker, start `uvicorn app.main:app --port 8000 --no-access-log` from `backend` and `npm run dev` from `frontend`. This runs headless Chromium and the public demo. Docker Compose supplies both interactive desktops.

With Compose running, run `python tests/ui_smoke.py http://localhost:8080` from `backend` to check the web UI and both desktop streams with a mocked microphone.

See [architecture.md](architecture.md) for the runtime and privacy boundaries.
