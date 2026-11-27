import asyncio
import json
import logging
from unittest.mock import AsyncMock

import httpx
import pytest

from app import reasoning


def transport(monkeypatch, handler):
    client = httpx.AsyncClient
    monkeypatch.setattr(reasoning.httpx, 'AsyncClient', lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setenv('GEMINI_API_KEY', 'test-only-secret-key')


@pytest.mark.asyncio
@pytest.mark.parametrize(('status', 'kind'), [(401, 'authentication'), (403, 'authentication'), (404, 'model_unavailable'), (429, 'quota'), (400, 'invalid_request')])
async def test_nontransient_provider_failures_are_classified_and_redacted(monkeypatch, caplog, status, kind):
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(status, json={'error': {'message': 'sensitive-auth-body'}})
    transport(monkeypatch, handler)
    caplog.set_level(logging.INFO)
    with pytest.raises(reasoning.ProviderError) as result:
        await reasoning.generate({'contents': ['private-test-request-never-log']})
    assert result.value.kind == kind and len(calls) == 1
    assert result.value.status == status
    for private in ('test-only-secret-key', 'sensitive-auth-body', 'private-test-request-never-log'):
        assert private not in caplog.text + str(result.value)


@pytest.mark.asyncio
async def test_authentication_reason_on_http400(monkeypatch):
    transport(monkeypatch, lambda request: httpx.Response(400, json={'error': {'details': [{'reason': 'API_KEY_INVALID'}]}}))
    with pytest.raises(reasoning.ProviderError, match='authentication'):
        await reasoning.generate({})


@pytest.mark.asyncio
@pytest.mark.parametrize('status', [500, 502, 503, 504, 429])
async def test_bounded_transient_retries_then_success(monkeypatch, status):
    calls = []
    def handler(request):
        calls.append(request)
        if len(calls) < 3:
            return httpx.Response(status, headers={'retry-after': '0'}, json={'error': {}})
        return httpx.Response(200, json={'candidates': [{'content': {'parts': [{'text': 'ok'}]}}]})
    transport(monkeypatch, handler)
    monkeypatch.setenv('GEMINI_MODEL', 'gemini-3.5-flash')
    result = await reasoning.generate({})
    assert len(calls) == 3 and result['candidates']
    assert all('/models/gemini-3.5-flash:' in str(call.url) for call in calls)
    assert all(call.headers['x-goog-api-key'] == 'test-only-secret-key' for call in calls)


@pytest.mark.asyncio
async def test_overload_retry_budget_exhaustion(monkeypatch):
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(503)
    transport(monkeypatch, handler)
    with pytest.raises(reasoning.ProviderError) as error:
        await reasoning.generate({})
    assert error.value.kind == 'overload' and error.value.attempts == 3 and len(calls) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize('body', [None, {}, {'candidates': []}, ['invalid']])
async def test_malformed_provider_response(monkeypatch, caplog, body):
    transport(monkeypatch, lambda request: httpx.Response(200, json=body))
    with pytest.raises(reasoning.ProviderError, match='malformed_response'):
        await reasoning.generate({})
    assert 'malformed_response' in caplog.text


@pytest.mark.asyncio
async def test_overall_timeout_and_cancellation(monkeypatch):
    entered = asyncio.Event()
    async def stalled(request):
        entered.set()
        await asyncio.Future()
    transport(monkeypatch, stalled)
    monkeypatch.setenv('GEMINI_TIMEOUT_SECONDS', '.03')
    with pytest.raises(reasoning.ProviderError, match='timeout'):
        await reasoning.generate({})
    monkeypatch.setenv('GEMINI_TIMEOUT_SECONDS', '30')
    task = asyncio.create_task(reasoning.generate({}))
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.asyncio
async def test_keyless_and_invalid_configuration(monkeypatch):
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    with pytest.raises(reasoning.ProviderError, match='keyless'):
        await reasoning.generate({})
    monkeypatch.setenv('GEMINI_API_KEY', 'test-placeholder')
    monkeypatch.setenv('GEMINI_MODEL', '../../invalid')
    with pytest.raises(reasoning.ProviderError, match='configuration'):
        await reasoning.generate({})


@pytest.mark.asyncio
async def test_network_failure_is_safe_and_bounded(monkeypatch, caplog):
    calls = []
    def handler(request):
        calls.append(request)
        raise httpx.ConnectError('sensitive-network-exception', request=request)
    transport(monkeypatch, handler)
    with pytest.raises(reasoning.ProviderError, match='network'):
        await reasoning.generate({})
    assert len(calls) == 3 and 'sensitive-network-exception' not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(('status', 'kind'), [(429, 'quota'), (503, 'overload')])
async def test_long_retry_hint_does_not_stall_interactive_task(monkeypatch, status, kind):
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(status, headers={'retry-after': '600'})
    transport(monkeypatch, handler)
    with pytest.raises(reasoning.ProviderError, match=kind):
        await reasoning.generate({})
    assert len(calls) == 1
