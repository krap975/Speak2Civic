# Phase 6 verification

Implemented November 27, 2026, extending Phase 5 commit `dde505c`. Phase 7 has not been started.

## Design and implementation

The existing React/Vite application, conversational handlers and browser streams were retained. The interface now uses #080808 for the background, #141414 for secondary surfaces, #333333 borders, white primary buttons with black text, accessible neutral text, system sans-serif typography and local line icons. No gradients, illustrations, glass effects, external font requests or new dependencies were introduced.

Desktop has conversation on the left and a larger browser workspace on the right. The header contains branding, language selection, assistant status and a compact settings disclosure. The initial screen says “How can I help you today?” and “Access government services using your voice.” Examples are limited to supported transport, scholarship and healthcare topics; Aadhaar is intentionally absent because it is not in the catalog. The simulated demo is labeled as keyless and remains available after conversation starts.

The voice composer has a prominent white microphone button, text input, send, speech toggle and interruption controls. It announces ready, listening, processing, navigating, speaking, clarification, private and error conditions with text. The listening/speaking waveform is monochromatic and disabled under reduced motion. Existing explicit-only microphone activation, speech cancellation, local recognition requirement, multilingual conversation and text fallback remain. Permission, language-pack and missing-device errors provide specific, safe text instructions.

`BrowserViewer.tsx` wraps the existing noVNC URLs. It displays sanitized public title/URL, viewer-document loading/timeout hints and a reconnect button. A native dialog expands the same mounted iframe without restarting the stream; Escape closes it and restores focus. Government pages retain their original appearance. Private viewer metadata explicitly hides the address, and the shell never reads iframe DOM or pixels. A viewer document loading successfully is not presented as proof that its WebSocket is connected; noVNC shows its own connection status inside the viewer.

Manual public-page controls and the activity timeline are secondary native disclosures. Conversation sources and contextual follow-ups remain visible. Fixed client error messages replace arbitrary server/proxy response bodies. Backend-unavailable and navigation-timeout states have plain explanations; missing Gemini configuration remains a usable guided mode, with fallback information available in settings/activity.

Private mode immediately removes the public viewer, disables assistant/voice/language actions and displays “Private mode — the assistant cannot see or listen to your activity.” Resume opens a native confirmation explaining that the private browser session will close and its state will be discarded before sending the existing authorized resume request. No production backend files, action restrictions, redirect validation, private isolation or authenticated-session behavior changed.

## Desktop and mobile layout

- Above 900px: split-screen workspace with independently scrollable chat/browser content and a persistent bottom composer.
- At 900px and below: single-column Conversation/Browser switching. Entering private mode selects Browser once; later polls respect the user's chosen view. Both panes remain mounted across ordinary tab switches, preserving stream continuity.
- Touch targets are at least 44px. The mobile mic is near the bottom, with accessible text input and no page-level horizontal scrolling. Safe-area insets and viewport-fit metadata are present.
- The shell uses dynamic viewport height plus visualViewport resize updates. A reduced-height viewport test checks that the text input remains visible; this is a keyboard-space proxy, not physical-device IME validation.
- Skip navigation, visible focus rings, native settings/activity disclosures, labelled statuses, native modal focus containment and focus restoration support keyboard/screen-reader use. State is conveyed with text and icons, not color alone.

## Actual verification

Local Windows with Python 3.12.16 in ignored `.venv312`, pinned backend development dependencies, Playwright 1.55 Chromium and the existing npm lockfile.

| Check | Executed result |
| --- | --- |
| `cd frontend; npm.cmd ci` | Passed: 89 packages installed; existing one high severity advisory reported |
| `cd frontend; npm.cmd run build` | Passed TypeScript and Vite; 1,631 modules, **14.76 seconds** |
| `cd backend; ../.venv312/Scripts/python.exe -m pytest -q -o cache_dir=../.phase6-pytest-cache` | **105 passed**, **126.97 seconds**, no skips |
| `git diff --check` | Passed |

All original 96 tests remain in the suite. Nine new responsive/browser cases were added. Existing UI selectors and the deployment smoke script were updated for renamed controls and the resume confirmation; the deployment smoke script itself was not run. The only backend warning is the existing Starlette/AnyIO `BlockingPortal` deprecation. The cache override avoids the pre-existing local cache permissions issue.

### Responsive verification

| Viewport | Layout | Verified states and results |
| --- | --- | --- |
| 360 × 844 | Mobile tabs | Initial, conversation, public viewer, private viewer; no horizontal overflow; targets ≥44px |
| 390 × 844 | Mobile tabs | Same checks, plus real offline demo through the production UI |
| 768 × 844 | Tablet tabs | Same layout, conversation, viewer and privacy checks |
| 1024 × 900 | Desktop split | Conversation-left/browser-right; same overflow, targets, viewer and privacy checks |
| 1440 × 900 | Desktop split | Same checks; additional viewer loading/timeout, navigation progress and agent timeout checks |
| 1920 × 900 | Desktop split | Same checks with wide-screen spacing |

Each width exercises source links/follow-ups, unchanged white iframe content, expansion without stream remount, reconnect, removal of the public iframe on private takeover, the resume/discard confirmation and return to public mode. Mobile cases also switch back to Conversation while private and confirm that text/microphone controls remain disabled.

Additional checks cover keyboard skip navigation, settings Escape/focus behavior, expansion Escape/focus restoration, reduced-motion waveform behavior, microphone permission denial, text input at 390 × 460, sanitized 500 errors, backend disconnection/reconnect, waiting-for-clarification state, keyless settings and Gemini fallback messaging. Existing voice tests still exercise spoken follow-ups, interruption, text fallback and prevention of simultaneous synthesis/recording.

The real keyless demo test uses the built UI against FastAPI `TestClient` and the actual `BrowserController`, with no Gemini key and a transport that fails if any portal fetch occurs. It reaches private mode and resumes successfully. It does not require a VNC deployment.

### Screenshot inspection

Twenty-five rendered PNGs were produced in ignored `.phase6-artifacts/`: initial, conversation, public and private states at all six widths, plus a timeout state. Screenshots contain only controlled public/private viewer fixtures, never real private browsing data. Representative rendered images were visually inspected across all six widths. The review caught and fixed a clipped mobile language selector and viewer-footer clipping. Browser tests also caught and fixed private-mode polling overriding mobile tab selection.

Examples of local artifacts:

- `.phase6-artifacts/360-initial.png`
- `.phase6-artifacts/390-private.png`
- `.phase6-artifacts/768-conversation.png`
- `.phase6-artifacts/1024-initial.png`
- `.phase6-artifacts/1440-public.png`
- `.phase6-artifacts/1920-initial.png`

Build the frontend before running production UI tests. They skip when no build exists; no tests were skipped in this verification. The viewport tests regenerate the screenshot artifacts.

## Known limitations and remaining manual verification

- Docker, real noVNC/VNC WebSocket delivery, deployment reconnect timing, physical-device touch input and the deployment-only smoke script were not exercised. These remain Phase 7 integration checks. Local setups without desktop services explicitly show that live view is unavailable while chat/navigation/demo remain usable.
- Browser expansion uses an accessible native dialog, not the browser's Fullscreen API. Real noVNC canvas scaling, nested-frame keyboard navigation and private interactions on small phones need deployment/device testing.
- Real iOS/Android virtual keyboards, safe-area hardware, rotation, zoom and assistive technologies need manual checks. Automated viewport reduction is not a real keyboard or device test. Automated accessibility checks here cover semantics, focus, targets, overflow and reduced motion; they are not a complete WCAG audit.
- Speech APIs were mocked in Chromium. Actual microphones, permissions, language-pack downloads, Tamil voices, acoustic echo and cross-tab audio behavior require real browser/device testing. Unsupported speech remains a text-capable experience.
- Guidance, topic/catalog scope, original-language quotations and heuristic public-text filtering retain their Phase 5 limitations. No live Gemini or external government-site test was performed.
- The existing npm high severity advisory was reported rather than addressed through an unrelated dependency upgrade.
