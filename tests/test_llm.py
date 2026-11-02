"""LLM client behaviour against a fake HTTP layer (no network, no key needed)."""
import json

import httpx
import pytest
from pydantic import BaseModel

from jobbot.llm import LLMError, OpenAICompatLLM, extract_json


class Out(BaseModel):
    n: int
    tags: list[str]


def make(monkeypatch, replies):
    """replies: list of (status, content) returned in order."""
    monkeypatch.setenv("TESTKEY", "k")
    cfg = {"llm": {"base_url": "https://x.test/v1", "api_key_env": "TESTKEY",
                   "models": {"fast": "m1", "writer": "m2", "judge": "m3"}}}
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append(dict(json))
        status, content = replies[min(len(calls) - 1, len(replies) - 1)]
        body = {"choices": [{"message": {"content": content}}]} if status == 200 else {"error": "x"}
        return httpx.Response(status, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr("time.sleep", lambda s: None)
    return OpenAICompatLLM(cfg), calls


def test_extract_json_handles_fences_and_prose():
    assert json.loads(extract_json('Sure!\n```json\n{"a": 1}\n```\nDone')) == {"a": 1}
    assert json.loads(extract_json('prefix {"a": {"b": 2}} suffix')) == {"a": {"b": 2}}
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_valid_reply(monkeypatch):
    llm, calls = make(monkeypatch, [(200, '{"n": 3, "tags": ["a"]}')])
    r = llm.complete_json("fast", "sys", "user", Out)
    assert r.n == 3 and calls[0]["model"] == "m1" and calls[0]["temperature"] == 0.0


def test_invalid_reply_is_repaired(monkeypatch):
    llm, calls = make(monkeypatch, [(200, '{"n": "oops"}'), (200, '{"n": 1, "tags": []}')])
    assert llm.complete_json("writer", "s", "u", Out).n == 1
    assert "invalid" in calls[1]["messages"][-1]["content"]


def test_gives_up_after_three_invalid(monkeypatch):
    llm, _ = make(monkeypatch, [(200, "not json")])
    with pytest.raises(LLMError):
        llm.complete_json("writer", "s", "u", Out)


def test_json_mode_rejected_falls_back(monkeypatch):
    llm, calls = make(monkeypatch, [(400, ""), (200, '{"n": 2, "tags": []}')])
    assert llm.complete_json("fast", "s", "u", Out).n == 2
    assert "response_format" in calls[0] and "response_format" not in calls[1]


def test_retries_on_429(monkeypatch):
    llm, calls = make(monkeypatch, [(429, ""), (200, '{"n": 5, "tags": []}')])
    assert llm.complete_json("fast", "s", "u", Out).n == 5 and len(calls) == 2


def test_missing_model_or_key_is_a_clear_error(monkeypatch):
    monkeypatch.setenv("TESTKEY", "k")
    llm = OpenAICompatLLM({"llm": {"base_url": "https://x.test/v1", "api_key_env": "TESTKEY", "models": {"fast": ""}}})
    with pytest.raises(LLMError, match="jobbot models"):
        llm.complete_json("fast", "s", "u", Out)
    monkeypatch.delenv("TESTKEY")
    llm = OpenAICompatLLM({"llm": {"base_url": "https://x.test/v1", "api_key_env": "TESTKEY", "models": {"fast": "m"}}})
    with pytest.raises(LLMError, match="TESTKEY"):
        llm.complete_json("fast", "s", "u", Out)
