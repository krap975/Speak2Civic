# Phase 3 verification

Implemented on November 27, 2026. Scope is dynamic public HTML understanding; Phase 4 is not included.

## Implementation

The existing anonymous, exact-catalog HTTPS fetcher, redirect checks, inert Playwright public browser, session lock, private Chromium isolation and keyless fallback are retained. `backend/app/observer.py` provides a fixed DOM projection, sensitive-text filtering and Pydantic `PageContext` / `PublicElement` models. Context includes the current approved URL, title, visible headings, public text snippets, visible links/buttons and navigation state. Only approved links have stable catalog identifiers. Hidden/form/editable content, arbitrary attributes, input values, page scripts, storage and cookies are excluded. Sensitive pages trigger handoff without producing text context. Visible link filtering also applies to permitted click targets.

The observer runs through public `inspect()` only and rejects private controller state before DOM access. Sessions clear context on handoff and retain existing request cancellation and isolation. Model dispatch checks the public session gate. Gemini receives bounded context with a system instruction treating page content as untrusted data. Its tool schema and server validation continue to prohibit arbitrary code, URLs, forms and submissions. No raw HTML or utterance is sent.

## Local verification

Used Python 3.12.16 in ignored `.venv312`, pinned `backend/requirements-dev.txt`, Playwright 1.55 Chromium, and npm. The default Python 3.10 cannot run the existing StrEnum-based app, so a local Python 3.12 environment was created. No Docker was used.

- `npm ci`: succeeded; npm reported one high severity dependency advisory. Dependencies were not upgraded as part of this backend phase.
- `cd frontend; npm run build`: passed TypeScript checking and Vite production build (1,630 modules).
- Backend full run before the final bounds test: **40 passed**, one Starlette/AnyIO deprecation warning, 59.24 seconds.
- Final `cd backend; ../.venv312/Scripts/python.exe -m pytest -q`: **41 passed**, one Starlette/AnyIO deprecation warning, **46.83 seconds**.
- Two earlier runs: 39 passed, one demo readiness timeout each. The demo reached private mode, but the two Windows Chromium processes exceeded the original ten-second test polling deadline. Increased only that test deadline to sixty seconds; the full run then passed.

Tests exercise real local Chromium with mock HTTP documents: visible extraction, typed round-trip context, stable identifiers, exclusion of hidden/form/sensitive text, bounded context, prompt injection passed as data, rejected unsafe model destinations, private observation/model blocking, mocked Gemini payloads, redirect policy, session cancellation, API privacy and the offline keyless demo.

## Remaining limitations

- Exact catalog URLs remain mandatory. Observation does not enable JavaScript-rendered portals or unrestricted navigation. Buttons are descriptive only.
- Text extraction intentionally uses direct text nodes to avoid inadvertently including nested controls; deeply nested labels may be omitted. Context counts and per-field limits can omit relevant information.
- Text filtering is conservative and heuristic: it drops numeric and sensitive-looking lines. It cannot reliably recognize every unlabeled personal name or prose identifier. Anonymous approved public documents and private-browser isolation remain essential boundaries; this is not a general-purpose PII detector.
- Gemini was mocked; no paid/live model request or external portal navigation was needed.
- `tests/ui_smoke.py` requires a running frontend/backend plus public/private VNC desktop services. That deployment smoke script was not run in this local Windows phase. API and actual Chromium integration tests cover the keyless navigation and private handoff locally.
- Docker startup was intentionally not run, per this phase's instruction.
