"""Bounded provider transport. Diagnostics contain categories, never request bodies or keys."""
import asyncio
import logging
import os
import re
import time

import httpx

DEFAULT_MODEL = 'gemini-3.5-flash'
LOGGER = logging.getLogger(__name__)


class ProviderError(ValueError):
    def __init__(self, kind: str, status: int | None = None, attempts: int = 0):
        self.kind, self.status, self.attempts = kind, status, attempts
        super().__init__(f'Gemini request failed: {kind}.')


def failure_kind(error: Exception) -> str:
    return error.kind if isinstance(error, ProviderError) else 'malformed_response'


def http_failure(status: int) -> str:
    return {400: 'invalid_request', 401: 'authentication', 403: 'authentication',
            404: 'model_unavailable', 429: 'quota', 503: 'overload',
            408: 'timeout', 504: 'timeout'}.get(status, 'provider_unavailable')


async def generate(payload: dict) -> dict:
    key = os.environ.get('GEMINI_API_KEY')
    model = os.environ.get('GEMINI_MODEL') or DEFAULT_MODEL
    if not key:
        raise ProviderError('keyless')
    if not re.fullmatch(r'gemini-[a-z0-9.-]{1,63}', model):
        raise ProviderError('configuration')
    try:
        timeout = float(os.environ.get('GEMINI_TIMEOUT_SECONDS', '30'))
        if not 0 < timeout <= 60:
            raise ValueError()
    except ValueError:
        raise ProviderError('configuration') from None
    started = time.monotonic()
    attempts = 0
    error = ProviderError('provider_unavailable')
    try:
        async with asyncio.timeout(timeout), httpx.AsyncClient(timeout=min(timeout, 12), follow_redirects=False) as client:
            for attempt in range(3):
                attempts = attempt + 1
                retry_after = None
                try:
                    response = await client.post(
                        f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',
                        headers={'x-goog-api-key': key}, json=payload)
                    if response.status_code != 200:
                        error = ProviderError(http_failure(response.status_code), response.status_code, attempts)
                        if response.status_code == 400:
                            try:
                                details = response.json().get('error', {})
                                if any(item.get('reason') == 'API_KEY_INVALID' for item in details.get('details', []) if isinstance(item, dict)):
                                    error = ProviderError('authentication', 400, attempts)
                            except (ValueError, AttributeError, TypeError):
                                pass  # Classification only; the body is never retained or logged.
                        retry_after = response.headers.get('retry-after', '')
                        retryable = response.status_code in (500, 502, 503, 504) or (
                            response.status_code == 429 and retry_after.isdigit() and int(retry_after) <= 2)
                        if retry_after.isdigit() and int(retry_after) > 2:
                            retryable = False
                    else:
                        try:
                            data = response.json()
                            if not isinstance(data, dict) or not isinstance(data.get('candidates'), list) or not data['candidates']:
                                raise ValueError()
                        except (ValueError, TypeError):
                            raise ProviderError('malformed_response', 200, attempts) from None
                        LOGGER.info('gemini outcome=success model=%s attempts=%d elapsed_ms=%d', model, attempts, int((time.monotonic()-started)*1000))
                        return data
                except httpx.TimeoutException:
                    error, retryable = ProviderError('timeout', attempts=attempts), True
                except httpx.HTTPError:
                    error, retryable = ProviderError('network', attempts=attempts), True
                if not retryable or attempt == 2:
                    break
                await asyncio.sleep(float(retry_after) if retry_after and retry_after.isdigit() else .25 * 2**attempt)
    except ProviderError as error:
        LOGGER.warning('gemini outcome=%s status=%s model=%s attempts=%d', error.kind, error.status, model, attempts)
        raise error from None
    except TimeoutError:
        error = ProviderError('timeout', attempts=attempts)
    LOGGER.warning('gemini outcome=%s status=%s model=%s attempts=%d elapsed_ms=%d',
                   error.kind, error.status, model, error.attempts, int((time.monotonic()-started)*1000))
    raise error from None


async def recommend(links: list[str]) -> str | None:
    if not os.environ.get('GEMINI_API_KEY') or not links:
        return None
    try:
        result = await generate({
            'contents': [{'parts': [{'text': 'Select a useful public-service catalog ID: ' + ', '.join(links)}]}],
            'generationConfig': {'responseMimeType': 'text/x.enum', 'responseSchema': {'type': 'STRING', 'enum': links}},
        })
        choice = result['candidates'][0]['content']['parts'][0]['text'].strip()
        return choice if choice in links else None
    except (httpx.HTTPError, TimeoutError, IndexError, KeyError, TypeError, ValueError, AttributeError) as error:
        LOGGER.warning('gemini recommendation fallback=%s', failure_kind(error))
        return None
