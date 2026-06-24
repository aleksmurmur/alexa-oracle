"""LLM client tests: provider success, Gemini->Groq fallback, total failure, key gating.

httpx calls are mocked (pytest-httpx). We assert on returned text AND on which
provider(s) were actually called (request order), so the fallback logic is really
exercised, not just stubbed.
"""
import pytest

from app import llm
from app.config import Config


@pytest.fixture
def both_keys(monkeypatch):
    monkeypatch.setattr(Config, "GEMINI_API_KEY", "gemini-test-key")
    monkeypatch.setattr(Config, "GROQ_API_KEY", "groq-test-key")


def _gemini_ok(text):
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


def _groq_ok(text):
    return {"choices": [{"message": {"content": text}}]}


def test_gemini_primary_success(httpx_mock, both_keys):
    httpx_mock.add_response(json=_gemini_ok("The sky is blue due to Rayleigh scattering."))
    answer = llm.ask("why is the sky blue")
    assert "Rayleigh" in answer
    reqs = httpx_mock.get_requests()
    assert len(reqs) == 1
    assert "generativelanguage" in str(reqs[0].url)  # only Gemini was called


def test_fallback_to_groq_on_gemini_429(httpx_mock, both_keys):
    httpx_mock.add_response(status_code=429)              # Gemini rate-limited
    httpx_mock.add_response(json=_groq_ok("Fallback answer from Groq."))  # Groq succeeds
    answer = llm.ask("what time is it on mars")
    assert answer == "Fallback answer from Groq."
    reqs = httpx_mock.get_requests()
    assert len(reqs) == 2
    assert "generativelanguage" in str(reqs[0].url)      # tried Gemini first
    assert "api.groq.com" in str(reqs[1].url)            # then fell back to Groq


def test_fallback_on_gemini_malformed_response(httpx_mock, both_keys):
    httpx_mock.add_response(json={"candidates": []})      # valid 200 but no answer
    httpx_mock.add_response(json=_groq_ok("Recovered via Groq."))
    answer = llm.ask("anything")
    assert answer == "Recovered via Groq."
    assert len(httpx_mock.get_requests()) == 2


def test_all_providers_fail_raises(httpx_mock, both_keys):
    httpx_mock.add_response(status_code=500)              # Gemini fails
    httpx_mock.add_response(status_code=503)              # Groq fails
    with pytest.raises(llm.LLMError):
        llm.ask("question")
    assert len(httpx_mock.get_requests()) == 2            # both were attempted


def test_skips_provider_without_key(httpx_mock, monkeypatch):
    monkeypatch.setattr(Config, "GEMINI_API_KEY", "")     # no Gemini key
    monkeypatch.setattr(Config, "GROQ_API_KEY", "groq-test-key")
    httpx_mock.add_response(json=_groq_ok("Only Groq configured."))
    answer = llm.ask("hello")
    assert answer == "Only Groq configured."
    reqs = httpx_mock.get_requests()
    assert len(reqs) == 1
    assert "api.groq.com" in str(reqs[0].url)             # Gemini skipped entirely


def test_no_provider_configured_raises(monkeypatch):
    monkeypatch.setattr(Config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(Config, "GROQ_API_KEY", "")
    with pytest.raises(llm.LLMError):
        llm.ask("question")


def test_history_is_sent_to_gemini(httpx_mock, both_keys):
    """Conversation history must be forwarded to the provider as prior turns."""
    httpx_mock.add_response(json=_gemini_ok("ok"))
    history = [
        {"role": "user", "text": "first question"},
        {"role": "assistant", "text": "first answer"},
    ]
    llm.ask("second question", history)
    sent = httpx_mock.get_requests()[0]
    import json as _json
    body = _json.loads(sent.content)
    texts = [p["text"] for c in body["contents"] for p in c["parts"]]
    assert texts == ["first question", "first answer", "second question"]
    # assistant turn mapped to gemini role "model"
    roles = [c["role"] for c in body["contents"]]
    assert roles == ["user", "model", "user"]
