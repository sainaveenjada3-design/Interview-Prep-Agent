import json
import os
from typing import Any

import httpx
from fastapi import HTTPException

PLACEHOLDER_API_KEYS = (
    "",
    "your-openrouter-api-key",
    "replace-with-your-key",
    "replace-with-your-openrouter-api-key",
)


def openai_configuration(key_error_detail: str) -> tuple[str, str, str]:
    api_base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
    if not api_base or not model:
        raise HTTPException(status_code=500, detail="Configure OPENAI_BASE_URL and OPENAI_MODEL")
    if api_key.lower() in PLACEHOLDER_API_KEYS:
        raise HTTPException(status_code=500, detail=key_error_detail)
    return api_base, api_key, model


def strip_json_fence(text: str) -> str:
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = (
            candidate.removeprefix("```json")
            .removeprefix("```")
            .removesuffix("```")
            .strip()
        )
    return candidate


async def request_llm_json(system_prompt: str, user_prompt: str) -> dict[str, Any]:
    api_base, api_key, model = openai_configuration(
        "Configure OPENAI_API_KEY in backend/.env before generating a career plan."
    )
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(
                f"{api_base}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.3,
                    "response_format": {"type": "json_object"},
                },
            )
            response.raise_for_status()
            payload = response.json()
        content = payload["choices"][0]["message"]["content"]
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        if not isinstance(content, str):
            raise ValueError("The model response did not contain JSON text.")
        decoded = json.loads(strip_json_fence(content))
        if not isinstance(decoded, dict):
            raise ValueError("The model response must be a JSON object.")
        return decoded
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502, detail="The configured AI provider rejected the request."
        ) from exc
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=502, detail="Could not get a valid structured response from the AI provider."
        ) from exc
