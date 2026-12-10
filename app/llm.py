"""Pluggable LLM providers. Default is Groq's free tier; Anthropic is optional.

Each provider does two things the pipeline needs:
- `plan(system, user, model_cls)`: return a validated Pydantic object (structured output)
- `stream(system, user)`: yield answer text chunks

Pick one with LLM_PROVIDER=groq|anthropic and set that provider's API key.
"""

import json
import os
from collections.abc import AsyncIterator
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

PROVIDER = os.getenv("LLM_PROVIDER", "groq").lower()
KEY_ENV = {"groq": "GROQ_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}


class RateLimited(Exception):
    pass


class BadKey(Exception):
    pass


class LLM(Protocol):
    async def plan(self, system: str, user: str, model_cls: type[T]) -> T | None: ...

    def stream(self, system: str, user: str) -> AsyncIterator[str]: ...


def _strict_schema(model_cls: type[BaseModel]) -> dict:
    schema = model_cls.model_json_schema()
    schema["additionalProperties"] = False
    schema["required"] = list(schema["properties"])
    return schema


class GroqLLM:
    """Groq free tier (OpenAI-compatible). gpt-oss models support strict JSON schema output."""

    plan_model = os.getenv("GROQ_PLAN_MODEL", "openai/gpt-oss-120b")
    answer_model = os.getenv("GROQ_ANSWER_MODEL", "openai/gpt-oss-20b")

    def __init__(self) -> None:
        import groq

        self._groq = groq
        self.client = groq.AsyncGroq()

    def _wrap(self, e: Exception) -> Exception:
        if isinstance(e, self._groq.RateLimitError):
            return RateLimited(str(e))
        if isinstance(e, self._groq.AuthenticationError):
            return BadKey(str(e))
        return e

    async def plan(self, system: str, user: str, model_cls: type[T]) -> T | None:
        try:
            response = await self.client.chat.completions.create(
                model=self.plan_model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": model_cls.__name__, "strict": True, "schema": _strict_schema(model_cls)},
                },
                reasoning_effort="low",
                include_reasoning=False,
                max_completion_tokens=2048,
            )
        except Exception as e:
            raise self._wrap(e) from e
        content = response.choices[0].message.content or ""
        try:
            return model_cls.model_validate(json.loads(content))
        except ValueError:
            return None

    async def stream(self, system: str, user: str) -> AsyncIterator[str]:
        try:
            stream = await self.client.chat.completions.create(
                model=self.answer_model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                reasoning_effort="low",
                include_reasoning=False,
                max_completion_tokens=1024,
                stream=True,
            )
            async for chunk in stream:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    yield delta
        except Exception as e:
            raise self._wrap(e) from e


class AnthropicLLM:
    """Optional paid provider: Claude with structured outputs and refusal fallbacks."""

    model = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
    betas = ("server-side-fallback-2026-07-01",)

    def __init__(self) -> None:
        import anthropic

        self._anthropic = anthropic
        self.client = anthropic.AsyncAnthropic()

    def _wrap(self, e: Exception) -> Exception:
        if isinstance(e, self._anthropic.RateLimitError):
            return RateLimited(str(e))
        if isinstance(e, self._anthropic.AuthenticationError):
            return BadKey(str(e))
        return e

    async def plan(self, system: str, user: str, model_cls: type[T]) -> T | None:
        try:
            response = await self.client.beta.messages.parse(
                model=self.model,
                max_tokens=4096,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_format=model_cls,
                output_config={"effort": "low"},
                betas=list(self.betas),
                fallbacks="default",
            )
        except Exception as e:
            raise self._wrap(e) from e
        if response.stop_reason == "refusal":
            return None
        return response.parsed_output

    async def stream(self, system: str, user: str) -> AsyncIterator[str]:
        try:
            async with self.client.beta.messages.stream(
                model=self.model,
                max_tokens=1024,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"effort": "low"},
                betas=list(self.betas),
                fallbacks="default",
            ) as s:
                async for text in s.text_stream:
                    yield text
        except Exception as e:
            raise self._wrap(e) from e


_llm: LLM | None = None


def has_key() -> bool:
    return bool(os.getenv(KEY_ENV.get(PROVIDER, "")))


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        _llm = AnthropicLLM() if PROVIDER == "anthropic" else GroqLLM()
    return _llm
