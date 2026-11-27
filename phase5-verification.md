# Phase 5 verification

Implemented November 27, 2026, extending Phase 3 and Phase 4 commit `8c1b359`. Phase 6 is not included.

## Implementation

- Added `backend/app/conversation.py`: typed session memory, deterministic multilingual turn routing, clarification state, localized conversational templates and extractive evidence selection. Raw user messages are classified and discarded; only catalog IDs, allowed preferences and fixed intent/question codes are retained.
- Extended `AgentSession` rather than replacing its task loop. New service requests use the existing eight-action bounded loop; questions and language/state updates reuse context. Repeated questions and Continue on a completed task do not navigate again. Back uses the existing controller. Switching an active task cancels/drains it before starting a fresh task. Continue after stop/failure establishes a new bounded public task and re-observes the page.
- Memory contains goal/service, language, Tamil Nadu preference, current public PageContext, up to 32 completed actions, pending service/state clarification and task status. Direct public navigation updates the selected service. The existing session endpoint returns this memory beside task progress. History remains capped at 20 structured entries; public answers contain at most two bounded excerpts, not unrestricted chat transcripts.
- `/api/agent/run` retains its request shape and demo flag. Language is now optional: omission preserves the session language, while an explicit textual language switch takes precedence. API clients remain compatible.
- Guidance is grounded in freshly observed anonymous public context. Official source URLs are constructed from the existing catalog only after checking the context destination and URL. Document questions always state that a complete checklist cannot be verified. Missing evidence produces uncertainty, not invented documents, fees, eligibility or procedures. Simulated pages are labeled practice and never cited as official sources.
- Optional Gemini guidance is constrained to selecting excerpt indices. Typed response validation rejects model-written facts, URLs, translations, extra fields and invalid indices. Failure falls back to deterministic extraction. No raw utterance, private page information or unrestricted conversation history is sent to Gemini. Existing Phase 4 action policy is unchanged.
- The chat displays clarification prompts, selected service/state, progress and official links. English/Tamil/Tanglish templates and follow-up phrases persist across turns. Source excerpts retain their original language for fidelity.
- Voice UI now exposes ready/listening/processing/speaking/paused states and Interrupt. Explicit listening cancels speech, pauses audio in other app tabs, waits for speech to drain and rechecks privacy/epoch state after asynchronous setup. Each spoken follow-up requires explicit mic activation; speech never auto-opens the microphone. Text input remains available for contextual commands during a task and when local recognition is unavailable.
- Private control clears public memory context/pending clarification, immediately suspends audio and cancels conversational planning. Separate private Chromium isolation, redirect validation, keyless navigation and offline simulated workflows are preserved. Resume never reads or continues authenticated state.

## Actual verification

Local Windows, Python 3.12.16 in ignored `.venv312`, pinned backend requirements, Playwright 1.55 Chromium and the existing npm lockfile. HTTP and Gemini fixtures are controlled/mocked; speech APIs are simulated in real Chromium. No real microphone input, external portal browsing or paid Gemini request was needed.

| Check | Actual result |
| --- | --- |
| `cd frontend; npm.cmd ci` | Passed: 89 packages installed; npm reported one existing high severity advisory |
| `cd frontend; npm.cmd run build` | Passed TypeScript and Vite; 1,630 modules, 13.84 seconds |
| `cd backend; ../.venv312/Scripts/python.exe -m pytest -q -o cache_dir=../.phase5-pytest-cache` | **96 passed**, **58.57 seconds**, no skips |
| `git diff --check` | Passed |

One backend warning remains: the existing Starlette/AnyIO `BlockingPortal` deprecation. The cache override avoids the pre-existing permissions problem in `backend/.pytest_cache`.

New backend tests cover multi-turn memory, no navigation restart for follow-ups, document grounding, official sources, missing evidence, service/state clarification, persistent languages, Tamil/Tanglish routing, task switching while active, Back, Stop/Continue, guidance cancellation, private gating, session isolation, raw/sensitive text exclusion, malformed/malicious Gemini responses, state portal routing and keyless operation. Existing Phase 3/4 browser, redirect, bounded-loop, privacy, API and simulated-portal tests also passed.

New Chromium tests run the production UI with all HTTPS requests intercepted locally. They verify processing/listening/speaking states, source links, speech-to-follow-up dispatch, explicit-only mic activation, no simultaneous synthesis/recording, interruption, private audio suspension and text fallback without speech recognition. Build the frontend before running these UI tests; they skip if no production build exists. No tests were skipped in the recorded run.

Development checks initially found two test-fixture issues: a takeover POST omitted the required JSON content type, and a speech stub was defined without invocation. Both fixtures were corrected; the final full suite passed.

## Remaining limitations

- Conversational intent routing supports a bounded set of English, Tamil and Tanglish phrases and existing service topics; it is not unrestricted natural-language reasoning. Only Tamil Nadu is stored as a state preference. A preference does not prove state-specific requirements or expand the approved URL catalog.
- Guidance is deliberately extractive. Tamil/Tanglish conversational framing is localized, but quoted source text stays in its original language. This phase does not provide validated translation of arbitrary official prose or guarantee a complete document checklist.
- The observer's existing size limits, direct-text-node omissions and heuristic sensitive-text filtering remain. It cannot recognize every unlabeled personal detail in public prose. Anonymous approved pages and private isolation remain essential boundaries.
- Actual speech recognition, Tamil voice availability, device permissions and acoustic echo behavior vary by browser/device. Tests use speech mocks; no real microphone or production language-pack installation was tested. The mic stays off until explicitly activated, so hands-free continuous conversation and spoken barge-in during processing are not enabled; Interrupt, Stop and text commands provide cancellation.
- A dispatched public browser action may drain before cancellation completes, as in Phase 4; no follow-up extraction/planning is permitted after a private request. Authenticated-session resumption remains excluded.
- The pre-existing npm advisory was reported, not resolved through an unrelated dependency upgrade. Docker/VNC deployment and the deployment-only `tests/ui_smoke.py` were not run; Docker was not required for this phase.
