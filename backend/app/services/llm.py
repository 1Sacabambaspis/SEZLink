"""LLM provider abstraction (any OpenAI-compatible chat completions API). The model extracts and explains only;
scores, matching and feasibility never come from here."""
from __future__ import annotations

import json
import re
from typing import Any

import httpx

from ..config import Settings, llm_configured


class LLMError(RuntimeError):
    """The provider failed or returned something that could not be used. Message is safe to show."""


class LLMNotConfigured(LLMError):
    pass


class HttpLLM:
    def __init__(self, base_url: str, api_key: str, model: str, timeout: int = 40):
        self.base_url, self.api_key, self.model = base_url.rstrip("/"), api_key, model
        self.timeout = timeout

    def complete_json(self, system: str, user: str) -> Any:
        try:
            r = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                },
                timeout=self.timeout,
            )
        except httpx.HTTPError as e:
            raise LLMError(f"The model provider could not be reached ({type(e).__name__}).") from e
        if r.status_code >= 400:
            raise LLMError(f"The model provider answered with status {r.status_code}.")
        try:
            content = r.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as e:
            raise LLMError("The model provider returned an unexpected response.") from e
        return _parse_json(content)

    def complete_text(self, system: str, user: str) -> str:
        try:
            r = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "temperature": 0.2, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
                timeout=self.timeout,
            )
        except httpx.HTTPError as e:
            raise LLMError(f"The model provider could not be reached ({type(e).__name__}).") from e
        if r.status_code >= 400:
            raise LLMError(f"The model provider answered with status {r.status_code}.")
        try:
            return str(r.json()["choices"][0]["message"]["content"])
        except (KeyError, IndexError, ValueError) as e:
            raise LLMError("The model provider returned an unexpected response.") from e


def _parse_json(content: str) -> Any:
    fenced = re.search(r"```(?:json)?\s*(.*?)```", content, re.S)
    raw = fenced.group(1) if fenced else content
    start, end = raw.find("{"), raw.rfind("}")
    try:
        return json.loads(raw[start : end + 1] if start >= 0 else raw)
    except ValueError as e:
        raise LLMError("The model returned text that is not valid JSON.") from e


def get_llm(settings: Settings | None = None) -> HttpLLM | None:
    s = settings or Settings()
    if llm_configured(s):
        return HttpLLM(s.llm_base_url, s.llm_api_key, s.llm_model, s.provider_timeout_seconds)  # type: ignore[arg-type]
    return None
