"""Explicit opt-in local public integration check; never logs credentials or raw HTML.

Run from backend: python scripts/verify_phase7_live.py
Set GEMINI_API_KEY / GEMINI_MODEL in the process environment for actual model checks.
Without a key, the same journeys exercise live government HTTP + Playwright + fallback.
"""
import asyncio
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.browser import BrowserController
from app.session import AgentSession
from app.policy import CATALOG
from app.reasoning import generate, ProviderError, DEFAULT_MODEL

REQUESTS = (
    "I want to apply for a learner's licence in Tamil Nadu.",
    'Enakku passport apply pannanum.',
    'I want Aadhaar update services.',
    'I need an income certificate in Tamil Nadu.',
)


async def main():
    if os.environ.get('GEMINI_API_KEY'):
        try:
            result = await generate({'contents': [{'parts': [{'text': 'Reply with OK.'}]}],
                                     'generationConfig': {'maxOutputTokens': 30}})
            print(json.dumps({'live_model': os.environ.get('GEMINI_MODEL') or DEFAULT_MODEL, 'status': 'success'}), flush=True)
        except ProviderError as error:
            print(json.dumps({'live_model_status': error.kind, 'http_status': error.status}), flush=True)
    else:
        print(json.dumps({'live_model_status': 'not_run_no_credentials'}), flush=True)
    for request in REQUESTS:
        browser = BrowserController()
        session = AgentSession(browser, False)
        try:
            await session.converse(request)
            if session.job:
                await asyncio.wait_for(asyncio.shield(session.job), timeout=125)
            followup = 'How much does it cost?' if session.memory.current_goal in ('learner-licence', 'tn-certificates') else 'What documents do I need?'
            if session.state != 'PRIVATE' and session.snapshot:
                await session.converse(followup)
            pages = session.memory.evidence_pages
            reply = session.conversation[-1] if session.conversation else {}
            print(json.dumps({
                'request': request, 'followup': followup, 'service': session.memory.selected_service,
                'jurisdiction': session.memory.state, 'state': session.state,
                'navigation': [CATALOG[action.after].url for action in session.memory.completed_steps if action.after in CATALOG],
                'evidence_count': sum(len(page.text) for page in pages),
                'evidence_sample': [text[:120] for page in pages for text in page.text][:2],
                'answer': reply.get('text', reply.get('message', ''))[:800],
                'response_mode': reply.get('response_mode', 'no_grounded_answer'),
                'diagnostic': reply.get('diagnostic', session.task.termination_reason if session.task else 'no_task'),
                'sources': reply.get('sources', []),
            }, ensure_ascii=False), flush=True)
        finally:
            await session.shutdown()
            await browser.close()  # Exercise idempotent shutdown too.


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    asyncio.run(main())
