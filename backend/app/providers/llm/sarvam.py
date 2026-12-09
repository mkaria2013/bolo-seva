"""Sarvam chat model. Standard library only.

Checked with live calls on 30 Nov 2026: sarvam-m and sarvam-30b are deprecated
(HTTP 400). sarvam-105b reasons first and can use the whole budget before it
answers; sarvam-105b-conversations answers directly, in about 0.3 s.
"""

from __future__ import annotations

from app.providers.llm.base import LlmProvider, chat_completion
from app.providers.router import env_text

DEFAULT_BASE_URL = "https://api.sarvam.ai"
DEFAULT_MODEL = "sarvam-105b-conversations"


class SarvamLlm(LlmProvider):
    name = "sarvam"
    key_env = "SARVAM_API_KEY"

    def complete(self, system: str, user: str) -> str:
        base = env_text(self.env, "SARVAM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
        url = env_text(self.env, "SARVAM_LLM_URL", base + "/v1/chat/completions")
        model = env_text(self.env, "SARVAM_LLM_MODEL", DEFAULT_MODEL)
        return self.with_key(
            lambda key: chat_completion(url, {"api-subscription-key": key}, model, system, user, self.env)
        )
