import asyncio
import os
import re

import httpx

DEFAULT_MODEL = "gemini-flash-latest"


async def generate(payload: dict) -> dict:
    key = os.environ.get("GEMINI_API_KEY")
    model = os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL
    if not key or not re.fullmatch(r"gemini-[a-z0-9.-]{1,63}", model):
        raise ValueError("Gemini configuration is unavailable.")
    async with asyncio.timeout(8), httpx.AsyncClient(timeout=6, follow_redirects=False) as client:
        response = await client.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": key},
            json=payload,
        )
        response.raise_for_status()
        return response.json()


async def recommend(links: list[str]) -> str | None:
    if not os.environ.get("GEMINI_API_KEY") or not links:
        return None

    try:
        result = await generate({
            "contents": [{"parts": [{"text": (
                "Select one useful public-service navigation category from these catalog IDs: "
                + ", ".join(links)
            )}]}],
            "generationConfig": {
                "responseMimeType": "text/x.enum",
                "responseSchema": {"type": "STRING", "enum": links},
            },
        })
        choice = result["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (httpx.HTTPError, TimeoutError, IndexError, KeyError, TypeError, ValueError, AttributeError):
        return None
    return choice if choice in links else None
