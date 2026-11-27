# Phase 7 verification

Implemented November 27, 2026, extending Phase 6 commit `a8548da`. Work remained local; Docker integration and Phase 8 were not started.

## Investigation and actual causes

- **Provider issues:** the reported `gemini-flash-latest` 503, `gemini-2.5-flash` 404 and `gemini-3.5-flash` success are user-provided observations. They could not be independently reproduced with authentication: this process had no `GEMINI_API_KEY`, and the repository had no local `.env`. A 503 generally indicates temporary provider capacity; a 404 indicates unavailable resource/model access. Account-specific causes remain unverified. See [Google's troubleshooting documentation](https://aistudio.google.com/docs/troubleshooting). Neither condition explains irrelevant excerpts on its own.
- **Extraction issues:** the old sanitizer dropped every line containing a digit, removing public fees and ages. Direct-text-node extraction missed nested paragraphs, lists and tables. Early body content could be navigation/month text. The observer now prioritizes visible main content, retains public amounts/ages/service codes, includes list context and table headers, ranks service content and deduplicates it. Forms, hidden/editable content, secrets and likely long identifiers remain excluded.
- **Stale navigation paths:** actual local GETs returned 404 for the assumed Parivahan `/parivahan/en/content/...` paths. Its official root linked current `/en/content/learners-license` and `/en/content/licensing-related-fees-charges` paths; both returned 200 with real HTML. These verified exact URLs were added.
- **Passport evidence blocker:** the live ApplyPassport, ListDocuments and FeeCalculator pages returned a small JavaScript-only shell. The inert public observer correctly obtained zero readable text. Scripts were not enabled and no checklist was fabricated to conceal that limitation.
- **Generic answers:** the previous Gemini contract allowed only excerpt indices, and the loop stopped after reaching a catalog page. It could not synthesize or translate an answer. Phase 7 replaces that limitation with structured explanations, source quotations, uncertainty and support review, and adds post-navigation answers.
- **Shutdown issue:** unguarded context/browser close calls could throw after driver disconnection and prevent subsequent cleanup. Resources now detach before disposal, expected disconnected errors are recovered without logging exception bodies, repeated closes serialize, and session shutdown rejects new work. Tests exercise both mocked errors and an actually stopped Playwright driver followed by fresh startup. The exact historical traceback was not available.

## Implemented architecture

`reasoning.py` retains environment-based model/key configuration and defaults to `gemini-3.5-flash`. The provider call has a configurable total deadline (default 30 seconds, maximum 60) and at most three transient attempts with bounded backoff. Authentication/model/configuration errors are not retried. Long Retry-After hints stop retries while preserving quota/overload classification. Errors distinguish keyless, configuration, authentication, quota, unavailable model, overload, timeout, network, malformed output and grounding/action rejection. Logging contains only category, HTTP status, validated model alias, attempt count and elapsed time. No key, raw provider body, user transcript or HTML is logged. Compose defaults were aligned as configuration only; Compose was not executed.

Structured intent now retains a specific service, jurisdiction, requested information and service variant. Learner's licence, passport, Aadhaar update and Tamil Nadu certificates are recognized alongside legacy topics. Public Aadhaar update questions are distinguished from identifiers/authentication information. Raw utterances are still discarded after controlled extraction rather than forwarded to a model.

The exact catalog adds learner-licence information/fees, three Passport Seva public pages, UIDAI update/service information and two eSevai service lists. A closed relation graph permits related service exploration. No host-wide permission, invented URL or authentication route was added.

`grounding.py` constructs stable evidence IDs from approved URL plus observed sanitized text. Its structured answer contains up to five claims with exact quote citations, preferred language, uncertainty and a restricted next action. Server checks enforce actual reference membership, literal quotes, numeric support, language constraints and service scope. A separate model request reviews semantic support/translation. A review verdict alone is not evidence: source/quote/hard checks must also pass. Malformed or unsupported results become explicit deterministic fallback. Published fee answers remain qualified rather than asserting a complete/current total.

The existing observe-plan-act-verify loop now answers after public navigation. Missing evidence permits at most two additional approved navigations per question within the existing action budget and answer/task deadlines. Three public evidence pages are cached per service, deduplicated and cleared during private takeover. Cross-service evidence is pruned. Empty service-specific evidence leaves the task waiting with `insufficient_evidence`, not an information-success claim. Existing cancellation, private isolation, exact redirect validation and action restrictions remain authoritative.

The Phase 6 layout is unchanged. Small additions label Gemini versus guided responses and disclose official quotes. Key configuration is described as configured, not proof of provider availability. `backend/scripts/verify_phase7_live.py` supplies an explicit local integration check, reports bounded public evidence/results and exercises repeated cleanup. It attempts the configured provider only if an environment key exists; otherwise it reports `not_run_no_credentials`.

## Automated verification

Environment: local Windows, Python 3.12.16 in ignored `.venv312`, pinned development requirements, Playwright 1.55 Chromium and the existing npm lockfile. Mocked tests never make paid model requests.

| Check | Executed result |
| --- | --- |
| `cd frontend; npm.cmd ci` | Passed: 89 packages; existing one high severity advisory reported |
| `cd frontend; npm.cmd run build` | Passed TypeScript and Vite; 1,631 modules, **10.82 seconds** |
| Development full suites | **146 passed**, then **154 passed** as coverage was extended |
| Final complete backend suite | **156 passed**, **164.94 seconds**, no skips; original 105-test baseline retained |
| `git diff --check` | Passed |

Backend command: `cd backend; ../.venv312/Scripts/python.exe -m pytest -q -o cache_dir=../.phase7-pytest-cache`. The cache override avoids the pre-existing cache permissions issue. The original 105-test baseline remains in the suite. The observer test now expects deduplicated repeated text while retaining size/privacy checks.

Added regressions cover provider success, retry budgets, auth/quota/model/overload/network/timeout/malformed failures, safe diagnostics and cancellation; service-specific intent; main-content/list/table extraction; fabricated quote/reference/amount/action rejection; failed semantic support review; English/Tamil/Tanglish generation; generated multi-turn translation without restarting navigation; bounded empty-evidence exploration; cross-service and private isolation; actual disconnected-driver recovery; idempotent concurrent shutdown; and exact URL restrictions. A final review also added a closed-world guard and regression for a current page that differs from the remembered service, preventing its fees/documents from being used as evidence for the wrong goal.

The existing production UI tests still exercise 360, 390, 768, 1024, 1440 and 1920px layouts, overflow/touch targets, native dialog/focus behavior, errors, mocked speech and the actual offline demo. These are local Chromium checks, not physical-device or real streaming verification.

## Genuine live local public journeys

Executed with `python scripts/verify_phase7_live.py` using the actual session/controller, anonymous HTTPS fetcher and Playwright renderer. These are **live government HTTP/browser observations with deterministic responses**, not mocked government content and **not live Gemini generations**. No authenticated key was available. Published text shows what the sites exposed during these checks, not a complete/current requirement or payable total.

### Learner's licence in Tamil Nadu

- Request: “I want to apply for a learner's licence in Tamil Nadu.” Follow-up: “How much does it cost?”
- Navigation: [learner's licence information](https://parivahan.gov.in/en/content/learners-license) → [licensing fees](https://parivahan.gov.in/en/content/licensing-related-fees-charges).
- Retrieved 22 text snippets across two pages. The selected fee rows separately exposed licence issue in Form 3 per vehicle class at Rs.150.00 and the learner test/repeat-test row at Rs.50.00.
- Actual deterministic response quoted those rows with their purpose/amount headers and linked the fee page. It did not combine them into an asserted complete total.
- Limitation: the full application procedure remained unverified; the task stayed waiting even though the fee follow-up had useful evidence. National rows do not establish every Tamil Nadu condition/charge. No form, authentication or payment was automated.

### Passport

- Request: “Enakku passport apply pannanum.” Follow-up: “What documents do I need?”
- Navigation: [ApplyPassport](https://www.passportindia.gov.in/psp/ApplyPassport) → [ListDocuments](https://www.passportindia.gov.in/psp/ListDocuments) → [FeeCalculator](https://www.passportindia.gov.in/psp/FeeCalculator).
- Retrieved zero readable text snippets from the JavaScript shells.
- Actual response stated that the information could not be verified because no readable public content was exposed, and suggested official links/private control. Diagnostic: `empty_evidence`; mode: deterministic.
- Bounded exploration stopped after two further pages and the task remained waiting. No passport checklist or price was invented. Document follow-ups prioritize the observed document page in their source links. This is an unresolved live evidence blocker, not a successful passport explanation claim.

### Aadhaar update

- Request: “I want Aadhaar update services.” Follow-up: “What documents do I need?”
- Navigation: [UIDAI Aadhaar Online Services](https://uidai.gov.in/en/aadhaar-online-services).
- Retrieved 20 bounded snippets. Selected evidence discussed supporting update requests with valid proof-of-address documentation and referred to UIDAI supporting-document rules.
- Actual deterministic answer quoted that public guidance, linked UIDAI and explicitly said a complete document checklist could not be verified here.
- Limitation: update-specific conditions and hidden/interactive FAQ content can require further official consultation. No identifier, OTP or authentication detail was requested or collected; no live translation was claimed.

### Tamil Nadu income certificate

- Request: “I need an income certificate in Tamil Nadu.” Follow-up: “How much does it cost?”
- Navigation: [eSevai service/charge list](https://www.tnesevai.tn.gov.in/EsevaiServiceList.html).
- Retrieved 20 bounded snippets, prioritizing REV-103 Income Certificate instead of the agricultural-income row. The observed headers distinguish department charges from service charge; that row listed 0 and 60, respectively.
- Actual deterministic answer quoted that specific row and its headers, with the official source link.
- Limitation: this is the published list observed, not independently confirmed current pricing or a complete application checklist. No certificate application/payment occurred.

The current Parivahan paths, UIDAI FAQ, Passport public pages and both eSevai list URLs returned HTTP 200. Old Parivahan paths returned 404. Alternate MEA/legacy passport URLs redirected to errors or failed to connect and were not treated as working service evidence. The Sarathi public entry was reachable but was not introduced as an automated form workflow.

## Remaining blockers and security considerations

- **Authenticated live Gemini verification is blocked by missing credentials.** No claim is made that `gemini-3.5-flash`, its schema support, latency or multilingual quality was live-validated here. Success and failure paths were mocked. Supply an environment key and rerun the verifier for provider acceptance.
- **Passport evidence remains blocked by its JavaScript shell.** Scripts, unofficial reader proxies, unrestricted API discovery and authenticated continuation were not enabled to make the journey appear successful.
- Literal citations plus a separate model review reduce unsupported output; they are not a formal entailment proof or government endorsement. Reviews may be wrong. Original quotes, official links, uncertainty and fallback remain visible. Conservative numeric/translation checks may reject otherwise valid paraphrases.
- Public pages may be stale, partial or contradictory. Fees are not guaranteed current/complete totals. Bounded snippets can truncate conditions, and hidden content remains excluded. Sensitive-text filtering is heuristic, not a general PII detector.
- Intent routing recognizes a controlled set of specific services/questions, not unrestricted semantic requests. Ambiguous services still need clarification; raw user text is not forwarded to improve apparent intelligence.
- No Docker integration, real noVNC streaming, physical microphone/device, language-pack installation or acoustic/assistive-technology test was performed. No Phase 8 work was started.
- The existing npm advisory and Starlette/AnyIO deprecation remain outside this change.
