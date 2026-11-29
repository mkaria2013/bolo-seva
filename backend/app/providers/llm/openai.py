"""OpenAI chat model. Same request shape as Sarvam. Not checked live: the team has no OpenAI key."""

from __future__ import annotations

from app.providers.llm.base import LlmProvider, chat_completion
from app.providers.router import env_text

DEFAULT_URL = "https://api.openai.com/v1/chat/completions"
DEFAULT_MODEL = "gpt-4.1-mini"


class OpenAiLlm(LlmProvider):
    name = "openai"
    key_env = "OPENAI_API_KEY"

    def complete(self, system: str, user: str) -> str:
        url = env_text(self.env, "OPENAI_LLM_URL", DEFAULT_URL)
        model = env_text(self.env, "OPENAI_LLM_MODEL", DEFAULT_MODEL)
        return chat_completion(url, {"Authorization": f"Bearer {self.api_key()}"}, model, system, user, self.env)
