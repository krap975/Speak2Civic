import os

import httpx


async def recommend(links: list[str]) -> str | None:
    key = os.environ.get("GEMINI_API_KEY")
    if not key or not links:
        return None

    async with httpx.AsyncClient(timeout=8, follow_redirects=False) as client:
        response = await client.post(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
            headers={"x-goog-api-key": key},
            json={
                "contents": [{"parts": [{"text": (
                    "Select one useful public-service navigation category from these catalog IDs: "
                    + ", ".join(links)
                )}]}],
                "generationConfig": {
                    "responseMimeType": "text/x.enum",
                    "responseSchema": {"type": "STRING", "enum": links},
                },
            },
        )
        response.raise_for_status()
        try:
            choice = response.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        except (IndexError, KeyError, TypeError, ValueError, AttributeError):
            return None
        return choice if choice in links else None
