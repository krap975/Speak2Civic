import json
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from playwright.async_api import Error

from app import agent, conversation, grounding
from app.browser import BrowserController
from app.observer import PageContext, sanitize
from app.policy import DESTINATIONS, PolicyViolation, approved_url
from app.session import AgentSession, PrivateMode
from test_agent import snapshot, wait_for_job


def context(destination='learner-licence', texts=None):
    data = snapshot(destination)['context']
    data['text'] = texts or ["The learner's licence fee is Rs.150 for each class of vehicle."]
    return PageContext.model_validate(data)


def response(value):
    return {'candidates': [{'content': {'parts': [{'text': json.dumps(value, ensure_ascii=False)}]}}]}


def answer_for(page, language='en-IN', text='The published fee is Rs.150 per class.'):
    evidence = grounding.evidence_for([page], 'fees')[0]
    return {'answer': [{'text': text, 'citations': [{'evidence_id': evidence.id, 'quote': evidence.quote}]}],
            'language': language, 'uncertainty': 'none', 'next_action': None}


@pytest.mark.asyncio
@pytest.mark.parametrize(('language', 'text'), [('en-IN', 'The published fee is Rs.150 per class.'), ('ta-IN', 'ஒவ்வொரு வகைக்கும் வெளியிடப்பட்ட கட்டணம் ரூ.150.'), ('tanglish', 'Ovvoru class-kum published fee Rs.150.')])
async def test_grounded_explanation_translation_and_sources(monkeypatch, language, text):
    page = context()
    model = AsyncMock(side_effect=[response(answer_for(page, language, text)), response({'supported': [True], 'language_matches': True})])
    monkeypatch.setattr(conversation, 'generate', model)
    result = await conversation.guidance('fees', page, language, 'learner-licence', True)
    assert result['response_mode'] == 'gemini' and result['diagnostic'] == 'success'
    assert text in result['text'] and '[1]' in result['text']
    assert result['uncertainty'] == 'partial'  # A published fee is not a verified complete total.
    assert result['sources'][0]['url'] == page.url
    assert result['evidence'][0]['quote'] in page.text
    assert model.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize('mutation', ['unknown_id', 'invented_quote', 'invented_amount', 'unsafe_action', 'wrong_language'])
async def test_unsupported_output_never_becomes_verified_guidance(monkeypatch, mutation):
    page = context()
    answer = answer_for(page)
    if mutation == 'unknown_id': answer['answer'][0]['citations'][0]['evidence_id'] = 'e-fake'
    if mutation == 'invented_quote': answer['answer'][0]['citations'][0]['quote'] = 'An invented official quote'
    if mutation == 'invented_amount': answer['answer'][0]['text'] = 'The fee is Rs.999.'
    if mutation == 'unsafe_action': answer['next_action'] = {'operation': 'navigate', 'destination': 'https://evil.test'}
    if mutation == 'wrong_language': answer['language'] = 'ta-IN'
    model = AsyncMock(return_value=response(answer))
    monkeypatch.setattr(conversation, 'generate', model)
    result = await conversation.guidance('fees', page, 'en-IN', 'learner-licence', True)
    assert result['response_mode'] == 'deterministic'
    assert result['diagnostic'] in ('grounding_rejected', 'unsafe_action')
    assert '999' not in result['text']
    assert model.await_count == 1


@pytest.mark.asyncio
async def test_semantically_unsupported_claim_rejected_by_support_review(monkeypatch):
    page = context()
    model = AsyncMock(side_effect=[response(answer_for(page, text='Every applicant is automatically eligible.')),
                                  response({'supported': [False], 'language_matches': True})])
    monkeypatch.setattr(conversation, 'generate', model)
    result = await conversation.guidance('fees', page, 'en-IN', 'learner-licence', True)
    assert 'automatically eligible' not in result['text']
    assert result['diagnostic'] == 'grounding_rejected'


@pytest.mark.parametrize(('utterance', 'service', 'question'), [
    ("I want to apply for a learner's licence in Tamil Nadu.", 'learner-licence', 'procedure'),
    ('Enakku passport apply pannanum.', 'passport', 'procedure'),
    ('Aadhaar update services', 'aadhaar-update', 'overview'),
    ('Income certificate in Tamil Nadu', 'tn-certificates', 'overview'),
    ('How to update my Aadhaar?', 'aadhaar-update', 'procedure'),
    ('Tamil Nadu government certificates', 'tn-certificates', 'overview'),
    ('How much does it cost?', None, 'fees'),
])
def test_service_specific_structured_intent(utterance, service, question):
    intent = agent.interpret(utterance)
    assert not intent.blocked and intent.requested_information == question
    if service: assert intent.topics[0] == service
    if 'Tamil Nadu' in utterance: assert intent.jurisdiction == 'Tamil Nadu'


@pytest.mark.asyncio
async def test_main_content_lists_tables_and_sensitive_exclusion(monkeypatch):
    monkeypatch.delenv('DISPLAY', raising=False)
    document = '''<title>Licence guidance</title><nav><p>Search</p><p>November</p></nav>
    <main><h1>Learner licence</h1><p>Applicants aged <strong>18 years</strong> can apply.</p>
    <ol><li>Visit the <span>official office</span> with original documents.</li></ol>
    <table><tr><th>Purpose</th><th>Fee</th></tr><tr><td>Learner licence</td><td>Rs.150</td></tr></table>
    <div hidden><p>private-hidden-secret</p></div><form><p>private-form-value</p><input value="secret-form-data"></form>
    <p>Name: Test Person</p><p>Aadhaar number 1234 5678 9012</p></main><footer><p>Footer noise</p></footer>'''
    browser = BrowserController(httpx.MockTransport(lambda request: httpx.Response(200, text=document, headers={'content-type': 'text/html'})))
    try:
        await browser.navigate(DESTINATIONS['learner-licence'].url)
        data = (await browser.inspect())['context']
        combined = ' '.join(data['text'])
        assert '18 years' in combined and 'official office' in combined and 'Rs.150' in combined
        assert 'Purpose | Fee' in combined
        for excluded in ('Search', 'November', 'private-', 'Test Person', '1234', 'Footer noise'):
            assert excluded not in combined
        assert sanitize('Fee Rs.150; minimum age 18 years.')
    finally:
        await browser.close()


@pytest.mark.asyncio
async def test_bounded_exploration_finds_fee_evidence(monkeypatch):
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    browser = AsyncMock(spec=BrowserController)
    initial = snapshot('learner-licence')
    initial['context']['text'] = ['Read the learner licence information.']
    fees = snapshot('licence-fees')
    fees['context']['text'] = ["Learner licence test fee is Rs.50."]
    browser.inspect.side_effect = [initial, fees]
    session = AgentSession(browser, False)
    session.snapshot = initial
    session.memory.current_goal = session.memory.selected_service = 'learner-licence'
    result = await session.converse('How much does it cost?')
    browser.navigate.assert_awaited_once_with(DESTINATIONS['licence-fees'].url)
    assert 'Rs.50' in result['conversation'][-1]['text']
    assert result['conversation'][-1]['sources'][0]['url'] == DESTINATIONS['licence-fees'].url
    assert result['conversation'][-1]['response_mode'] == 'deterministic'


@pytest.mark.asyncio
async def test_private_mode_blocks_grounding_and_clears_evidence(monkeypatch):
    model = AsyncMock()
    monkeypatch.setattr(conversation, 'generate', model)
    session = AgentSession(AsyncMock(spec=BrowserController), False)
    session.memory.evidence_pages = [context()]
    await session.take_control()
    assert session.status()['memory']['evidence_pages'] == []
    with pytest.raises(PrivateMode): await session.converse('How much does it cost?')
    model.assert_not_awaited()


@pytest.mark.asyncio
async def test_disconnected_cleanup_is_idempotent_and_never_logs_exception_details(caplog):
    browser = BrowserController()
    browser.context = AsyncMock()
    browser.context.close.side_effect = Error('private-sensitive-exception-details')
    browser.private_browser = AsyncMock()
    browser.private_browser.close.side_effect = ConnectionError('private-sensitive-exception-details')
    browser.browser = Mock()
    browser.browser.is_connected.return_value = True
    browser.browser.close = AsyncMock(side_effect=Error('private-sensitive-exception-details'))
    browser.playwright = AsyncMock()
    browser.playwright.stop.side_effect = Error('private-sensitive-exception-details')
    resources = [browser.context.close, browser.private_browser.close, browser.browser.close, browser.playwright.stop]
    await browser.close()
    await browser.close()
    assert browser.context is browser.browser is browser.private_browser is browser.playwright is None
    for method in resources: method.assert_awaited_once()
    assert 'private-sensitive-exception-details' not in caplog.text


@pytest.mark.asyncio
async def test_actual_disconnected_driver_cleanup_and_fresh_start(monkeypatch):
    from app.demo import DEMO_HOME
    monkeypatch.delenv('DISPLAY', raising=False)
    browser = BrowserController()
    await browser.navigate(DEMO_HOME)
    await browser.playwright.stop()
    await browser.close()
    await browser.close()
    await browser.navigate(DEMO_HOME)
    assert (await browser.inspect())['destination'] == 'demo-home'
    await browser.close()


@pytest.mark.parametrize('url', ['https://parivahan.gov.in/en/content/learners-license?token=abc', 'https://parivahan.gov.in/login', 'https://uidai.gov.in/evil', 'https://www.passportindia.gov.in/psp/Login'])
def test_expanded_catalog_never_grants_host_wide_permission(url):
    with pytest.raises(PolicyViolation): approved_url(url)

@pytest.mark.asyncio
async def test_generated_multiturn_guidance_retains_service_and_translates(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'test-placeholder')
    browser = AsyncMock(spec=BrowserController)
    page = context()
    observed = snapshot('learner-licence')
    observed['context'] = page.model_dump()
    browser.inspect.return_value = observed
    monkeypatch.setattr(agent, 'propose', AsyncMock(return_value=agent.ToolCall(operation='navigate', destination='learner-licence')))
    english = answer_for(page)
    tamil = answer_for(page, 'ta-IN', 'ஒவ்வொரு வகைக்கும் வெளியிடப்பட்ட கட்டணம் ரூ.150.')
    review = response({'supported': [True], 'language_matches': True})
    model = AsyncMock(side_effect=[response(english), review, response(english), review, response(tamil), review])
    monkeypatch.setattr(conversation, 'generate', model)
    session = AgentSession(browser, False)
    await session.converse('Learner licence')
    await wait_for_job(session)
    assert session.conversation[-1]['response_mode'] == 'gemini'
    await session.converse('How much does it cost?')
    result = await session.converse('Explain this in Tamil')
    assert result['memory']['selected_service'] == 'learner-licence'
    assert result['memory']['language'] == 'ta-IN'
    assert result['conversation'][-1]['response_mode'] == 'gemini'
    assert 'கட்டணம்' in result['conversation'][-1]['text']
    assert model.await_count == 6
    browser.navigate.assert_awaited_once()


@pytest.mark.asyncio
async def test_empty_evidence_explores_only_two_more_pages_and_never_claims_task_success(monkeypatch):
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    browser = AsyncMock(spec=BrowserController)
    browser.inspect.side_effect = [snapshot('passport'), snapshot('passport-documents'), snapshot('passport-fees')]
    session = AgentSession(browser, False)
    await session.converse('Passport apply pannanum')
    await wait_for_job(session)
    assert browser.navigate.await_count == 3
    assert session.task.remaining_budget == 5
    assert session.task.progress == 'waiting'
    assert session.task.termination_reason == 'insufficient_evidence'
    assert session.conversation[-1]['diagnostic'] == 'empty_evidence'
    assert 'no readable public information' in session.conversation[-1]['text']
    # Repeating a question does not repeat the same navigation within the evidence cache.
    browser.inspect.side_effect = None
    browser.inspect.return_value = snapshot('passport-fees')
    await session.converse('What documents do I need?')
    assert browser.navigate.await_count == 3
    assert session.conversation[-1]['sources'][0]['url'] == DESTINATIONS['passport-documents'].url


@pytest.mark.asyncio
async def test_switching_service_cannot_reuse_unrelated_evidence():
    session = AgentSession(AsyncMock(spec=BrowserController), False)
    session.memory.current_goal = 'learner-licence'
    session.memory.evidence_pages = [context('passport-documents', ['Passport cost is Rs.999.'])]
    session.snapshot = snapshot('learner-licence')
    session.snapshot['context'] = context().model_dump()
    memory = session.status()['memory']
    assert len(memory['evidence_pages']) == 1
    assert memory['evidence_pages'][0]['destination'] == 'learner-licence'
    assert '999' not in str(memory)


@pytest.mark.asyncio
async def test_wrong_current_service_cannot_supply_goal_fee_answer(monkeypatch):
    model = AsyncMock()
    monkeypatch.setattr(conversation, 'generate', model)
    unrelated = context('passport-documents', ['Passport fee is Rs.999.'])
    reply = await conversation.guidance('fees', unrelated, 'en-IN', 'learner-licence', True)
    assert '999' not in reply['text']
    assert not reply.get('evidence')
    assert reply['diagnostic'] == 'service_context_mismatch'
    assert reply['sources'] == []
    model.assert_not_awaited()


@pytest.mark.asyncio
async def test_session_shutdown_is_idempotent_and_rejects_new_work():
    import asyncio
    browser = AsyncMock(spec=BrowserController)
    session = AgentSession(browser, False)
    await asyncio.gather(session.shutdown(), session.shutdown())
    browser.close.assert_awaited_once()
    with pytest.raises(PolicyViolation, match='shutting down'):
        await session.converse('Passport')
