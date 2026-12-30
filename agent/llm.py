"""LLM client for OpenAI-compatible chat endpoints."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, model=None, api_key=None, base_url=None, timeout=90):
        self.model = model or os.environ.get("LLM_MODEL", "gpt-4.1-mini")
        self.api_key = api_key or os.environ.get("LLM_API_KEY", "")
        self.base_url = (base_url or os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        self.timeout = timeout

    @property
    def online(self) -> bool:
        return bool(self.api_key)

    def chat(self, system: str, messages: list[dict], temperature: float = 0.2) -> str:
        if not self.online:
            raise LLMError("LLM_API_KEY is not set; use ScriptedPlanner or export LLM_API_KEY.")
        payload = {
            "model": self.model,
            "temperature": temperature,
            "messages": [{"role": "system", "content": system}, *messages],
        }
        req = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = json.loads(resp.read())
            return body["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:300].decode("utf-8", "replace")
            raise LLMError(f"LLM endpoint returned HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, KeyError, IndexError, json.JSONDecodeError) as exc:
            raise LLMError(f"Could not read a chat completion from {self.base_url}: {exc}") from exc


def parse_action(text: str) -> dict:
    """Pull the first JSON object out of a model reply."""
    start = text.find("{")
    if start == -1:
        raise ValueError(f"no JSON object in model reply: {text[:200]!r}")
    obj, _ = json.JSONDecoder().raw_decode(text[start:])
    if not isinstance(obj, dict):
        raise ValueError("model reply JSON was not an object")
    return obj
