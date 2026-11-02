"""One OpenAI-compatible chat client with schema-validated JSON output."""
from __future__ import annotations

import json
import os
import re
import time
from typing import Protocol, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    def complete_json(self, role: str, system: str, user: str, schema: type[T],
                      temperature: float | None = None) -> T: ...


def extract_json(text: str) -> str:
    """Pull the first JSON object out of a model reply (handles fences / prose)."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("no JSON object found in reply")
    return text[start:end + 1]


class OpenAICompatLLM:
    def __init__(self, cfg: dict):
        llm = cfg["llm"]
        self.base_url = llm["base_url"].rstrip("/")
        key_env = llm["api_key_env"]
        self.key = os.environ.get(key_env, "")
        self.models = llm["models"]
        self.default_temp = llm.get("temperature_writer", 0.4)
        self.timeout = llm.get("timeout_s", 120)
        self._json_mode = True
        self._key_env = key_env

    def _model(self, role: str) -> str:
        m = self.models.get(role) or ""
        if not m:
            raise LLMError(f"llm.models.{role} is empty in config.yaml. Run `jobbot models` to list "
                           f"available models, then set it.")
        return m

    def _chat(self, model: str, messages: list[dict], temperature: float) -> str:
        if not self.key:
            raise LLMError(f"Environment variable {self._key_env} is not set.")
        body = {"model": model, "messages": messages, "temperature": temperature}
        if self._json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.key}"}
        last = ""
        for attempt in range(4):
            r = httpx.post(f"{self.base_url}/chat/completions", json=body, headers=headers,
                           timeout=self.timeout)
            if r.status_code == 400 and self._json_mode:
                self._json_mode = False          # model rejects response_format; retry without it
                body.pop("response_format", None)
                continue
            if r.status_code in (429, 500, 502, 503, 504):
                last = f"HTTP {r.status_code}"
                time.sleep(2 ** attempt * 2)
                continue
            if r.status_code >= 400:
                raise LLMError(f"HTTP {r.status_code}: {r.text[:300]}")
            return r.json()["choices"][0]["message"]["content"] or ""
        raise LLMError(f"LLM request failed after retries ({last})")

    def complete_json(self, role: str, system: str, user: str, schema: type[T],
                      temperature: float | None = None) -> T:
        model = self._model(role)
        temp = 0.0 if role in ("fast", "judge") else (self.default_temp if temperature is None else temperature)
        schema_hint = json.dumps(schema.model_json_schema(), separators=(",", ":"))
        sys_full = (f"{system}\n\nReply with ONE JSON object only, no prose, matching this JSON Schema:\n"
                    f"{schema_hint}")
        messages = [{"role": "system", "content": sys_full}, {"role": "user", "content": user}]
        err = ""
        for _ in range(3):
            reply = self._chat(model, messages, temp)
            try:
                return schema.model_validate_json(extract_json(reply))
            except (ValueError, ValidationError) as e:
                err = str(e)[:600]
                messages += [{"role": "assistant", "content": reply},
                             {"role": "user", "content": f"That reply was invalid: {err}\n"
                                                         f"Return corrected JSON only."}]
        raise LLMError(f"Model did not return valid {schema.__name__} JSON: {err}")

    def list_models(self) -> list[str]:
        r = httpx.get(f"{self.base_url}/models", headers={"Authorization": f"Bearer {self.key}"},
                      timeout=30)
        r.raise_for_status()
        return sorted(m["id"] for m in r.json().get("data", []))
