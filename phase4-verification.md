# Phase 4 verification

Implemented November 27, 2026, extending Phase 3 commit `1d293c0`. Phase 5 is outside this change.

## Implementation

- Extended the existing `ToolCall`, Gemini function declaration and `AgentSession`; retained the Phase 3 observer, exact URL catalog, anonymous fetcher, redirect validation and inert Playwright renderer.
- Added navigate, observed-identifier click, scroll, back, inspect, fixed guidance, clarification, private takeover and completion actions. Operation-specific validation forbids extra or unrelated arguments. No model JavaScript, free-form URLs, credential entry, form/button execution, CAPTCHA, payment or submission tools exist.
- The loop re-observes an existing public page before planning, sends sanitized typed context and remaining budget to Gemini, validates output, dispatches an approved operation and verifies the resulting browser state. With no open page, the initial context is null until approved navigation. Observed goal pages determine success; model completion claims cannot manufacture success. Sensitive-page handoff takes precedence over goal completion.
- Added typed task state containing recognized goal IDs, current public context, completed actions and verification outcomes, remaining budget, progress and termination reason. It is returned through the existing session endpoint. The frontend shows progress beside its existing activity timeline. Timeline messages are fixed server text and catalog labels, never model/page prose.
- Default limits: eight actions and 120 seconds. Configure `AGENT_ACTION_BUDGET` (1–32) and `AGENT_TASK_TIMEOUT_SECONDS` (>0–300); examples contain no secrets. Invalid configuration fails startup. Tests can override limits through the session constructor.
- Repeated action/state combinations and navigation revisits stop the task. Failed navigation/scroll/back verification terminates without claiming success. Invalid or unavailable model actions switch to deterministic catalog navigation; the last available action also uses the deterministic fallback. Each permitted attempted action consumes budget.
- Private requests immediately suspend the controller and session gate, clear public context, cancel planning and stop the public watch stream. An issued browser operation drains under the existing lock but is not followed by observation. Suspension is rechecked after browser startup, between DOM projection stages and before redirect requests. Manual guidance model requests are also cancelled. Private browser isolation is retained; resume discards it and never resumes an authenticated session.

## Verification environment and commands

Local Windows, Python 3.12.16 in the ignored `.venv312`, pinned backend development requirements and Playwright 1.55 Chromium. Controlled HTTP fixtures are served through the existing mock transport at approved public HTTPS catalog URLs. Gemini responses/planning are mocked. No live portal or paid Gemini request is needed.

Backend command from `backend`:

```powershell
../.venv312/Scripts/python.exe -m pytest -q -o cache_dir=../.phase4-pytest-cache
```

The cache override avoids a pre-existing local permissions problem with `backend/.pytest_cache`.

Frontend command from `frontend`:

```powershell
npm.cmd run build
```

Final results:

| Check | Actual result |
| --- | --- |
| Full backend suite | **69 passed**, **48.05 seconds** |
| Frontend production build | Passed TypeScript checking and Vite bundling; 1,630 modules, 18.26 seconds |
| Whitespace validation | `git diff --check` passed |

The backend emitted one existing Starlette/AnyIO deprecation warning about `BlockingPortal`. Development runs passed 60, 65 and 68 tests as edge-case coverage was added. An initial migration run exposed legacy destination-based click expectations and a test that expected observation after a pending takeover; those tests were updated for observed identifiers and the stronger privacy boundary.

Coverage includes a real Chromium multi-step route through observed link identifiers; structured action rejection; invalid-model fallback; repeated-action and navigation-loop detection; total task timeout and planning cancellation; observed goal completion and false completion rejection; scroll/back verification; guidance/inspection; clarification; budget exhaustion; automatic and requested private takeover; takeover while a model or public operation is in flight; projection-stage/startup/redirect suspension; malicious webpage instructions treated as data; existing API/privacy/redirect regressions; and the keyless simulated portal.

## Limitations

- Goals remain recognized catalog information topics. Reaching an information page does not mean completing an official application. Unsupported requests retain the existing clarification flow; clarification starts a new task rather than resuming a suspended plan.
- Exact approved URLs and anonymous inert HTML remain mandatory. JavaScript-driven public portals and arbitrary navigation are not enabled. Direct model navigation also retains the existing topic/directory restriction.
- Repeat/revisit checks are deliberately conservative and may stop legitimate deliberate revisits. Guidance is a fixed safety-oriented message; free-form generated advice is not exposed.
- An already-issued browser operation may drain before handoff obtains the session lock. No subsequent observation/planning/action is allowed after the private request; the total task timeout also bounds a stalled agent operation. Manual browser operations retain their existing per-operation timeouts.
- Phase 3 context-size limits, direct-text-node omissions and heuristic sensitive-text filtering remain. The observer is not a general-purpose PII recognizer; approved anonymous public documents and private isolation remain essential boundaries.
- Gemini behavior is tested through mocks, not a live model. Desktop VNC streaming and the deployment-only `tests/ui_smoke.py` require the desktop stack and were not run. Docker was not required or run.
