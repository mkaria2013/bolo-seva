"""Base class and shared chat call for LLM providers (OpenAI-style chat completions)."""

from __future__ import annotations

import json
from abc import abstractmethod

from app.providers.router import ProviderBase, ProviderError, env_float, http_post


class LlmProvider(ProviderBase):
    """A chat model. It only rewrites one answer; it never drives the conversation."""

    capability = "llm"

    @abstractmethod
    def complete(self, system: str, user: str) -> str:
        """Return the model's text reply. Never logs the prompt or the reply."""


def chat_completion(url: str, headers: dict[str, str], model: str, system: str, user: str, env) -> str:
    payload = {
        "model": model,
        "temperature": 0,
        "max_tokens": 200,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    raw, _ = http_post(
        url,
        json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        {**headers, "Content-Type": "application/json"},
        # Never wait longer over HTTP than the router waits for the answer.
        min(env_float(env, "PROVIDER_HTTP_TIMEOUT_S", 30.0), env_float(env, "LLM_TIMEOUT_S", 4.0)),
    )
    try:
        content = json.loads(raw)["choices"][0]["message"].get("content") or ""
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ProviderError("llm: no reply in the response") from exc
    return content.strip()
