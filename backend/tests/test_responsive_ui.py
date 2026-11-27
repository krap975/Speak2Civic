"""Phase 6 production UI fixtures. No live portal or private content is captured."""
import asyncio
import json
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from playwright.async_api import async_playwright, expect

from app.browser import BrowserController
from app.main import create_app
from test_conversation_ui import BASE, DIST, STUBS

ARTIFACTS = DIST.parents[1] / '.phase6-artifacts'
WIDTHS = [360, 390, 768, 1024, 1440, 1920]
pytestmark = pytest.mark.skipif(not (DIST / 'index.html').is_file(), reason='Build frontend before production UI verification')


class Fixture:
    def __init__(self):
        self.state = {
            'state': 'IDLE', 'page': None, 'recommendation': None, 'activity': [],
            'desktopAvailable': True, 'desktopReady': False, 'watchAvailable': False,
            'agentActive': False, 'geminiConfigured': False, 'conversation': [],
            'task': None, 'memory': {'language': 'en-IN', 'pending_question': None},
        }
        self.posts = []
        self.frames = 0
        self.offline = False
        self.fail_action = False
        self.frame_gate = None

    def public_page(self):
        self.state.update(state='COMPLETED', watchAvailable=True, page={
            'destination': 'education', 'links': ['health'], 'headings': 2,
            'scrollPercent': 0, 'canGoBack': True,
            'context': {'title': 'Education and learning', 'url': BASE + '/category/education-learning'},
        })

    async def mount(self, page, api=None):
        assert (DIST / 'index.html').is_file(), 'Build frontend before running UI tests'
        async def route(request_route):
            request = request_route.request
            path = urlsplit(request.url).path
            if path.startswith('/api/'):
                if self.offline:
                    return await request_route.abort()
                if api:
                    response = api.request(request.method, path, json=json.loads(request.post_data) if request.post_data else None)
                    return await request_route.fulfill(status=response.status_code, json=response.json())
                if path == '/api/destinations':
                    return await request_route.fulfill(json={'india': 'National Portal of India', 'education': 'Education and learning', 'health': 'Health and wellness', 'transport': 'Driving and transport'})
                if request.method == 'POST':
                    body = json.loads(request.post_data)
                    self.posts.append((path, body))
                    if self.fail_action:
                        return await request_route.fulfill(status=500, json={'detail': 'Traceback fake-sensitive-test-token'})
                    if path == '/api/privacy/take-control':
                        self.state.update(state='PRIVATE', page=None, watchAvailable=False, desktopReady=True)
                    elif path == '/api/privacy/resume':
                        self.state.update(state='IDLE', page=None, watchAvailable=False, desktopReady=False)
                    elif path == '/api/agent/stop':
                        self.state.update(state='COMPLETED', agentActive=False)
                    elif path in ('/api/agent/run', '/api/action'):
                        await asyncio.sleep(.2)
                        self.public_page()
                        if 'language' in body:
                            self.state['memory']['language'] = body['language']
                        self.state['conversation'].append({'id': len(self.posts), 'role': 'assistant', 'message': 'guidance', 'topic': None,
                            'text': 'This official page has public information. Confirm requirements on the official service page.',
                            'sources': [{'url': BASE + '/category/education-learning', 'label': 'Education official source'}]})
                return await request_route.fulfill(json=self.state)
            if path.startswith('/novnc/'):
                self.frames += 1
                if self.frame_gate:
                    await self.frame_gate.wait()
                # Synthetic white page demonstrates that the shell never themes iframe content.
                return await request_route.fulfill(content_type='text/html', body='<html><body style="background:#fff;color:#111;font-family:serif;padding:20px"><h1>Public service information</h1><p>Controlled viewer fixture. No real private data.</p><a href="#section">Service information</a></body></html>')
            target = DIST / path.lstrip('/') if path != '/' else DIST / 'index.html'
            if not target.resolve().is_relative_to(DIST.resolve()) or not target.is_file():
                return await request_route.abort()
            mime = 'application/javascript' if target.suffix == '.js' else 'text/css' if target.suffix == '.css' else 'text/html'
            await request_route.fulfill(body=target.read_bytes(), content_type=mime)
        await page.route('**/*', route)
        await page.add_init_script(f'({STUBS})()')
        await page.goto(BASE + '/', wait_until='domcontentloaded')
        await expect(page.get_by_label('Assistant status')).not_to_have_text('Connecting')


async def assert_layout(page):
    assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Horizontal page overflow'
    assert await page.evaluate('''() => [...document.querySelectorAll('button,select,summary,a')].filter(el => {
        const box = el.getBoundingClientRect(); return box.width && box.height && box.top >= 0 && box.bottom <= innerHeight;
    }).every(el => { const r = el.getBoundingClientRect(); return r.height >= 44 && r.width >= 44; })'''), 'Touch target below 44px'


@pytest.mark.asyncio
@pytest.mark.parametrize('width', WIDTHS)
async def test_responsive_workspaces_screenshots_and_privacy(width):
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        try:
            page = await browser.new_page(viewport={'width': width, 'height': 900 if width >= 1024 else 844})
            fixture = Fixture()
            await fixture.mount(page)
            await expect(page.get_by_role('heading', name='How can I help you today?')).to_be_visible()
            assert await page.get_by_role('button', name='Find driving licence information.').count() == 1
            assert await page.get_by_role('button', name='Find Aadhaar update services.').count() == 0
            await assert_layout(page)
            ARTIFACTS.mkdir(exist_ok=True)
            await page.screenshot(path=str(ARTIFACTS / f'{width}-initial.png'))
            await page.get_by_role('button', name='Find scholarship information.').click()
            await expect(page.get_by_role('link', name='Education official source')).to_be_visible()
            await expect(page.get_by_role('button', name='What should I do next?', exact=True)).to_be_visible()
            await page.screenshot(path=str(ARTIFACTS / f'{width}-conversation.png'))
            if width <= 900:
                mic = await page.get_by_role('button', name='Speak', exact=True).bounding_box()
                assert mic['y'] > 844 / 2, 'Mic should be reachable near the bottom'
                await page.get_by_role('navigation', name='Workspace views').get_by_role('button', name='Browser', exact=True).click()
            await expect(page.get_by_title('Read-only browser', exact=True)).to_be_visible()
            await expect(page.locator('.site-meta')).to_contain_text(BASE + '/category/education-learning')
            await assert_layout(page)
            await page.screenshot(path=str(ARTIFACTS / f'{width}-public.png'))
            frame = page.frame_locator('iframe[title="Read-only browser"]')
            assert await frame.locator('body').evaluate('el => getComputedStyle(el).backgroundColor') == 'rgb(255, 255, 255)'
            frames = fixture.frames
            await page.get_by_role('button', name='Expand browser', exact=True).click()
            expanded = page.get_by_role('dialog', name='Expanded browser viewer')
            await expect(expanded).to_be_visible()
            await page.keyboard.press('Escape')
            await expect(page.get_by_role('button', name='Expand browser', exact=True)).to_be_focused()
            assert fixture.frames == frames, 'Expansion must not remount the live stream'
            await page.get_by_role('button', name='Reconnect browser viewer').click()
            await page.wait_for_function('document.querySelector("iframe") !== null')
            await page.get_by_role('button', name='Take Private Control', exact=True).click()
            await expect(page.get_by_text('Private mode — the assistant cannot see or listen to your activity.', exact=True).last).to_be_visible()
            await expect(page.get_by_title('Read-only browser', exact=True)).to_have_count(0)
            await expect(page.locator('iframe[title="Private browser"]')).to_be_visible()
            private_viewer = page.get_by_role('dialog', name='Browser viewer', exact=True)
            frame_box = await page.locator('iframe[title="Private browser"]').bounding_box()
            footer_box = await private_viewer.locator('.viewer-footnote').bounding_box()
            assert frame_box['y'] + frame_box['height'] <= footer_box['y'] + 1
            await assert_layout(page)
            await page.screenshot(path=str(ARTIFACTS / f'{width}-private.png'))
            if width <= 900:
                await page.get_by_role('navigation', name='Workspace views').get_by_role('button', name='Conversation', exact=True).click()
                await expect(page.get_by_role('button', name='Speak', exact=True)).to_be_disabled()
                await expect(page.get_by_role('textbox', name='Ask about a public service')).to_be_disabled()
                await page.get_by_role('button', name='View private browser').click()
            await page.get_by_role('button', name='Resume Assistant', exact=True).click()
            confirmation = page.get_by_role('dialog', name='Resume the assistant?')
            await expect(confirmation).to_contain_text('state will be discarded')
            assert not any(path.endswith('/resume') for path, body in fixture.posts)
            await confirmation.get_by_role('button', name='Stay private').click()
            await expect(page.get_by_role('button', name='Resume Assistant', exact=True)).to_be_focused()
            await page.get_by_role('button', name='Resume Assistant', exact=True).click()
            await confirmation.get_by_role('button', name='Resume Assistant', exact=True).click()
            await expect(page.get_by_label('Assistant status')).to_have_text('Ready')
            assert fixture.posts[-1] == ('/api/privacy/resume', {'authorized': True})
            await expect(page.locator('iframe[title="Private browser"]')).to_have_count(0)
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_keyboard_motion_keyboard_resize_and_error_states():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        try:
            page = await browser.new_page(viewport={'width': 390, 'height': 844}, reduced_motion='reduce')
            fixture = Fixture()
            await fixture.mount(page)
            await page.keyboard.press('Tab')
            await expect(page.get_by_role('link', name='Skip to assistant')).to_be_focused()
            await page.keyboard.press('Enter')
            await expect(page.get_by_role('heading', name='Assistant', exact=True)).to_be_focused()
            await page.get_by_label('Settings', exact=True).click()
            await expect(page.get_by_text('Guided mode is active.', exact=False)).to_be_visible()
            await page.keyboard.press('Escape')
            await expect(page.get_by_label('Settings', exact=True)).to_be_focused()
            await page.get_by_role('button', name='Speak', exact=True).click()
            await expect(page.get_by_label('Voice interaction state')).to_have_text('Listening')
            assert await page.locator('.wave i').first.evaluate('el => getComputedStyle(el).animationName') == 'none'
            await page.evaluate("window.recognitionInstance.onerror({error: 'not-allowed'})")
            await expect(page.get_by_role('alert')).to_contain_text('Microphone permission denied')
            await page.get_by_role('button', name='Dismiss message').click()
            await page.set_viewport_size({'width': 390, 'height': 460})
            textbox = page.get_by_label('Ask about a public service', exact=True)
            await textbox.fill('Explain this page')
            await expect(textbox).to_be_visible()
            box = await textbox.bounding_box()
            assert box['y'] + box['height'] <= 460
            await assert_layout(page)
            fixture.fail_action = True
            await page.get_by_role('button', name='Send', exact=True).click()
            await expect(page.get_by_role('alert')).to_contain_text('temporarily unavailable')
            assert 'fake-sensitive-test-token' not in await page.locator('body').inner_text()
            fixture.fail_action = False
            fixture.offline = True
            await expect(page.get_by_label('Connection status')).to_be_visible()
            fixture.offline = False
            await page.get_by_role('button', name='Reconnect', exact=True).click()
            await expect(page.get_by_label('Assistant status')).to_have_text('Ready')
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_real_keyless_demo_from_production_ui(monkeypatch):
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    monkeypatch.delenv('DISPLAY', raising=False)
    monkeypatch.delenv('PRIVATE_DISPLAY', raising=False)
    def forbidden(request):
        pytest.fail('Offline demo must not fetch a government portal')
    controlled_browser = BrowserController(httpx.MockTransport(forbidden))
    with TestClient(create_app(controlled_browser)) as api:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch()
            try:
                page = await browser.new_page(viewport={'width': 390, 'height': 844})
                await Fixture().mount(page, api=api)
                await page.get_by_role('button', name='Try the simulated portal', exact=False).click()
                await expect(page.get_by_label('Assistant status')).to_have_text('Private control', timeout=60000)
                await expect(page.get_by_role('button', name='Resume Assistant', exact=True)).to_be_enabled(timeout=60000)
                await expect(page.locator('#request')).to_be_disabled()
                await page.get_by_role('button', name='Resume Assistant', exact=True).click()
                modal = page.get_by_role('dialog', name='Resume the assistant?')
                await modal.get_by_role('button', name='Resume Assistant', exact=True).click()
                await expect(page.get_by_label('Assistant status')).to_have_text('Ready')
                assert api.get('/api/session').json()['state'] == 'IDLE'
            finally:
                await browser.close()


@pytest.mark.asyncio
async def test_viewer_loading_and_assistant_feedback():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        try:
            page = await browser.new_page(viewport={'width': 1440, 'height': 900})
            fixture = Fixture()
            fixture.public_page()
            fixture.frame_gate = asyncio.Event()
            await page.clock.install()
            await fixture.mount(page)
            await expect(page.get_by_text('Loading browser viewer…', exact=True)).to_be_visible()
            await page.clock.fast_forward(13000)
            await expect(page.get_by_text('The viewer is taking longer to load. Try reconnecting.', exact=True)).to_be_visible()
            fixture.frame_gate.set()
            await expect(page.get_by_text('The viewer is taking longer to load. Try reconnecting.', exact=True)).to_have_count(0)
            fixture.state.update(state='RUNNING', agentActive=True, task={'progress': 'running', 'remaining_budget': 7, 'termination_reason': None})
            await page.clock.fast_forward(500)
            await expect(page.get_by_label('Voice interaction state')).to_have_text('Navigating')
            await expect(page.get_by_role('button', name='Stop', exact=True)).to_be_enabled()
            fixture.state.update(state='ERROR', agentActive=False, task={'progress': 'failed', 'remaining_budget': 6, 'termination_reason': 'timeout'})
            fixture.state['activity'] = ['Gemini unavailable. Continuing with the public catalog.']
            await page.clock.fast_forward(500)
            await expect(page.get_by_role('alert')).to_contain_text('took too long')
            await page.get_by_text('Activity timeline', exact=True).click()
            await expect(page.get_by_text('AI assistance is unavailable. Guided navigation is continuing.', exact=True)).to_be_visible()
            await page.screenshot(path=str(ARTIFACTS / '1440-timeout.png'))
            fixture.state.update(state='COMPLETED', task=None)
            fixture.state['memory']['pending_question'] = 'service'
            await page.clock.fast_forward(500)
            await expect(page.get_by_label('Voice interaction state')).to_have_text('Waiting for clarification')
        finally:
            await browser.close()
