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
3. Select **Resume Assistant** and confirm. The private browser closes, its state is discarded, and the assistant becomes available again.

### Real public information

- Type “Where do I find driving licence information?”, “கல்வி உதவித்தொகை எங்கே கிடைக்கும்?”, or “Maruthuvam sevai enga kidaikkum?”. Keyless mode matches supported public topics locally.
- Use **Speak** with a Chromium browser that supports on-device Web Speech recognition and has the selected language pack. Tanglish uses the English (India) recognizer and accepts mixed-language intent keywords. Text input is always available.
- Turn **Voice on** for spoken replies. Available voices and Tamil pronunciation depend on the browser and operating system.
- Open **Public page controls** in the browser panel to choose a destination directly. **Interrupt** stops speech/listening and cancels an active task. A public page load already in progress drains before control changes.

### Desktop and mobile workspace

Desktop shows the conversation beside the browser. On phones and smaller tablets, use **Conversation** and **Browser** to switch views. The microphone and text input stay near the bottom; each spoken follow-up requires a new tap. **Expand browser** provides a larger, keyboard-accessible viewer without restarting its stream. **Reconnect browser viewer** reloads the viewer if its connection is lost. The activity timeline and manual public-page controls are collapsible.

Ask follow-ups such as “What documents do I need?”, “Explain this page”, “Go back”, or “Explain in Tamil”. Official sources appear as links in the conversation. Guidance states when the current page cannot establish requirements. Missing on-device speech support or microphone permission does not prevent text input.

### Optional Gemini

Copy `.env.example` to ignored `.env` for Compose, or set `GEMINI_API_KEY` and `GEMINI_MODEL` in the local backend process environment. The default is `gemini-3.5-flash`; model availability depends on the provider/account and remains configurable. `GEMINI_TIMEOUT_SECONDS` sets the total per-call deadline (default 30, maximum 60 seconds), including at most three attempts for transient failures. Authentication/model-not-found errors are not retried. No alternative paid model is silently selected. The practice demo and guided navigation work without a key.

Gemini can plan approved browser actions and generate concise explanations/translations backed by actual public evidence. Each factual claim needs a known evidence ID and an exact source quotation; unsupported numbers, unknown references, unsafe actions and failed support reviews cause deterministic fallback. The chat labels **Gemini explanation** versus **Guided answer** and lets you expand official evidence. Provider diagnostics distinguish authentication, quota, unavailable model, overload, timeout, network and malformed/ungrounded responses without logging keys, transcripts or private content.

### Service-specific requests and grounded follow-ups

Try “I want to apply for a learner's licence in Tamil Nadu”, “Enakku passport apply pannanum”, “How to update my Aadhaar?”, or “I need an income certificate in Tamil Nadu”. Follow with “What documents do I need?”, “How much does it cost?”, or “Explain this in Tamil”. The session keeps the service, jurisdiction and requested information instead of treating each message as a new category search.

The reviewed catalog includes Parivahan licence information/fees, Passport Seva public information pages, UIDAI public update information and Tamil Nadu eSevai certificate/service lists. If evidence is missing, the assistant can inspect at most two additional approved service pages within the remaining task budget. It never invents URLs or enables page scripts to work around missing content. Some Passport Seva pages currently expose only a JavaScript shell, so the assistant reports missing evidence and offers official links/private control instead of fabricating a checklist. Published fee rows do not establish a complete current total or every jurisdiction's conditions.

For reproducible local public-site checks, run `python scripts/verify_phase7_live.py` from `backend` with the backend dependencies and Playwright installed. It tests four service journeys and their follow-ups, logs bounded public evidence/results, and exercises repeated cleanup. If a Gemini key exists in that process environment, it also performs a live generation check using the configured model; otherwise it explicitly reports that live Gemini was not run. Do not put keys in command arguments, commits or reports. See [phase7-verification.md](phase7-verification.md) for actual live results and limitations.

### Privacy and limits

Speak2Civic is a single-user local application. The assistant can fetch only specific public HTTPS pages and validates every redirect. It does not execute portal scripts, submit forms, or automate sign-in, OTPs, CAPTCHAs, payments, or official submissions. Public pages that depend on JavaScript may look different in the read-only browser.

Keep personal information out of the assistant input. Session memory retains catalog goals, allowed language/state preferences and up to three bounded public evidence pages. Chat retains structured intent codes and attributed public answers rather than raw user transcripts. The model receives recognized service/question context and sanitized official evidence, with no credentials or private page data. On-device speech is required for microphone input. Private handoff clears public evidence and pauses microphone controls and browser/model operations.

**Take Private Control** opens a separate browser and display at the approved public entry page. The private browser is operated by the user and can follow links like a normal browser. **Resume Assistant** explains and confirms closure of that private browser, discarding its cookies, form state, and navigation history. The public viewer never attaches to the private display. The shell never reads the private viewer's content or address.

## Develop and test

Build the frontend first with `npm ci && npm run build` from `frontend`, so the production-UI browser tests have current assets. Then, from a Python 3.12 environment:

```sh
cd backend
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest
```

Use Node.js 24 for the frontend. For development without Docker, start `uvicorn app.main:app --port 8000 --no-access-log` from `backend` and `npm run dev` from `frontend`. This runs headless Chromium and the public demo. The UI explicitly reports when no live viewer is connected; chat, navigation and the demo remain available. Docker Compose supplies both interactive desktops. Production-UI tests skip if no build exists; the Phase 6 viewport tests save controlled-fixture screenshots in ignored `.phase6-artifacts/`.

With Compose running, run `python tests/ui_smoke.py http://localhost:8080` from `backend` to check the web UI and both desktop streams with a mocked microphone.

See [architecture.md](architecture.md) for the runtime and privacy boundaries.
