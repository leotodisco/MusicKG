import json
import logging
import re
from functools import lru_cache
from typing import AsyncIterator, Type, TypeVar

from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from app.core.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


@lru_cache
def get_llm_client() -> AsyncOpenAI:
    """Return a shared AsyncOpenAI client configured for DeepSeek."""
    return AsyncOpenAI(
        api_key=settings.llm_api_key,
        base_url=settings.DEEPSEEK_BASE_URL,
    )


def _strip_code_fences(raw: str) -> str:
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _parse_schema(raw_text: str, schema: Type[T]) -> T:
    cleaned = _strip_code_fences(raw_text)
    try:
        return schema.model_validate_json(cleaned)
    except ValidationError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise
        data = json.loads(match.group(0))
        return schema.model_validate(data)


async def generate_structured(
    system_prompt: str,
    user_prompt: str,
    schema: Type[T],
    temperature: float = 0.0,
    max_tokens: int = 3200,
) -> T:
    """Call the LLM and validate JSON against a Pydantic schema, retrying once on malformed JSON."""
    client = get_llm_client()
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    last_error: Exception | None = None
    last_raw = ""

    for attempt in range(2):
        call_messages = list(messages)
        if attempt == 1:
            call_messages.append({"role": "assistant", "content": last_raw})
            call_messages.append(
                {
                    "role": "user",
                    "content": (
                        f"Your previous JSON was invalid ({last_error}). "
                        "Return ONLY valid RFC-8259 JSON. Replace any inner double quotes inside strings with single quotes."
                    ),
                }
            )

        kwargs: dict = {
            "model": settings.DEEPSEEK_MODEL,
            "messages": call_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }

        try:
            response = await client.chat.completions.create(**kwargs)
        except Exception as exc:
            logger.warning("Structured json_object failed (%s); retrying plain JSON prompt.", exc)
            kwargs.pop("response_format", None)
            response = await client.chat.completions.create(**kwargs)

        last_raw = response.choices[0].message.content or "{}"
        try:
            return _parse_schema(last_raw, schema)
        except (ValidationError, json.JSONDecodeError) as exc:
            last_error = exc
            logger.warning("Malformed JSON on attempt %d (%s); retrying...", attempt + 1, exc)

    assert last_error is not None
    raise last_error


async def stream_chat_completion(
    system_prompt: str,
    messages: list[dict[str, str]],
    temperature: float = 0.3,
    max_tokens: int = 1200,
) -> AsyncIterator[str]:
    """Stream text chunks from DeepSeek chat completions."""
    client = get_llm_client()
    full_messages = [{"role": "system", "content": system_prompt}, *messages]

    stream = await client.chat.completions.create(
        model=settings.DEEPSEEK_MODEL,
        messages=full_messages,
        temperature=temperature,
        max_tokens=max_tokens,
        stream=True,
    )

    async for chunk in stream:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta.content
        if delta:
            yield delta
