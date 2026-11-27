"""Browser tests for the built chat UI; all HTTPS requests are intercepted locally."""
import asyncio
import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.async_api import async_playwright, expect

DIST = Path(__file__).resolve().parents[2] / 'frontend' / 'dist'
BASE = 'https://www.india.gov.in'

STUBS = '''() => {
    window.voiceStarts = 0;
    window.feedback = false;
    window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
    const synth = {
        speaking: false, getVoices: () => [],
        cancel() { this.speaking = false; },
        speak(utterance) { this.speaking = true; window.utterance = utterance; }
    };
    Object.defineProperty(window, 'speechSynthesis', {value: synth});
    window.finishSpeech = () => { synth.speaking = false; window.utterance?.onend?.(); };
    window.SpeechRecognition = class {
        processLocally = false;
        static async available() { return 'available'; }
        start() {
            window.feedback ||= synth.speaking;
            window.voiceStarts++;
            window.recognitionInstance = this;
            window.recording = true;
        }
        abort() { window.recording = false; this.onend?.(); }
    };
}'''


async def mount(page):
    if not (DIST / 'index.html').exists():
        pytest.skip('Run npm run build in frontend before browser UI tests')
    state = {
        'state': 'COMPLETED', 'page': None, 'recommendation': None, 'activity': [],
        'desktopAvailable': False, 'desktopReady': False, 'watchAvailable': False,
        'agentActive': False, 'geminiConfigured': False, 'conversation': [],
        'memory': {'language': 'en-IN', 'pending_question': None},
    }
    messages = []
    async def route(request_route):
        request = request_route.request
        path = urlsplit(request.url).path
        if path == '/api/destinations':
            return await request_route.fulfill(json={'education': 'Education and learning'})
        if path == '/api/agent/run':
            body = json.loads(request.post_data)
            messages.append(body['text'])
            await asyncio.sleep(0.3)
            language = body.get('language', 'en-IN')
            state['memory']['language'] = language
            state['conversation'].append({'id': len(messages), 'role': 'assistant', 'message': 'guidance', 'topic': None,
                'text': 'Check the official page before proceeding.', 'language': language,
                'sources': [{'url': BASE + '/category/education-learning', 'label': 'Official source'}]})
            return await request_route.fulfill(json=state)
        if path == '/api/privacy/take-control':
            state['state'] = 'PRIVATE'
            return await request_route.fulfill(json=state)
        if path.startswith('/api/'):
            return await request_route.fulfill(json=state)
        target = DIST / path.lstrip('/') if path != '/' else DIST / 'index.html'
        if not target.resolve().is_relative_to(DIST.resolve()) or not target.is_file():
            return await request_route.abort()
        content_type = 'application/javascript' if target.suffix == '.js' else 'text/css' if target.suffix == '.css' else 'text/html'
        await request_route.fulfill(body=target.read_bytes(), content_type=content_type)
    await page.route('**/*', route)
    await page.add_init_script(f'({STUBS})()')
    await page.goto(BASE + '/')
    await expect(page.get_by_role('button', name='Speak', exact=True)).to_be_enabled()
    return messages


@pytest.mark.asyncio
async def test_voice_followup_interruption_sources_and_private_pause(monkeypatch):
    monkeypatch.delenv('DISPLAY', raising=False)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        try:
            page = await browser.new_page()
            messages = await mount(page)
            await page.get_by_label('Ask about a public service', exact=True).fill('Explain this page')
            await page.get_by_role('button', name='Send', exact=True).click()
            await expect(page.get_by_label('Voice interaction state')).to_have_text('Processing')
            await expect(page.get_by_role('link', name='Official source')).to_be_visible()
            await page.get_by_role('button', name='Voice off', exact=True).click()
            await expect(page.get_by_label('Voice interaction state')).to_have_text('Speaking')
            assert await page.evaluate('window.voiceStarts') == 0
            await page.get_by_role('button', name='Speak', exact=True).click()
            await expect(page.get_by_label('Voice interaction state')).to_have_text('Listening')
            assert not await page.evaluate('window.feedback')
            assert await page.evaluate('window.recognitionInstance.processLocally')
            await page.evaluate("window.recognitionInstance.onresult({results: [[{transcript: 'What documents do I need?'}]]})")
            await expect(page.get_by_label('Voice interaction state')).to_have_text('Speaking')
            assert messages[-1] == 'What documents do I need?'
            assert not await page.evaluate('window.recording')
            await page.evaluate('window.finishSpeech()')
            await expect(page.get_by_label('Voice interaction state')).to_have_text('Ready for a follow-up')
            assert await page.evaluate('window.voiceStarts') == 1  # No automatic mic activation.
            await page.get_by_role('button', name='Speak', exact=True).click()
            await expect(page.get_by_label('Voice interaction state')).to_have_text('Listening')
            await page.get_by_role('button', name='Interrupt', exact=True).click()
            await expect(page.get_by_label('Voice interaction state')).to_have_text('Ready for a follow-up')
            await page.get_by_role('button', name='Take Private Control', exact=True).click()
            await expect(page.get_by_label('Voice interaction state')).to_have_text('Paused')
            await expect(page.get_by_role('button', name='Speak', exact=True)).to_be_disabled()
            assert not await page.evaluate('window.recording || window.speechSynthesis.speaking')
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_unavailable_microphone_text_fallback():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        try:
            page = await browser.new_page()
            messages = await mount(page)
            await page.evaluate('window.SpeechRecognition = undefined; window.webkitSpeechRecognition = undefined')
            await page.get_by_role('button', name='Speak', exact=True).click()
            await expect(page.get_by_role('alert')).to_contain_text('Type your request')
            await page.get_by_label('Ask about a public service', exact=True).fill('What should I do next?')
            await page.get_by_role('button', name='Send', exact=True).click()
            await expect(page.get_by_role('link', name='Official source')).to_be_visible()
            assert messages == ['What should I do next?']
        finally:
            await browser.close()
