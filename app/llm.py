"""LLM client: Gemini (primary) with Groq fallback.

`ask(question, history)` tries Gemini first; on ANY failure (rate limit 429,
HTTP error, timeout, malformed response) it falls back to Groq. A provider with
no API key configured is skipped. If every available provider fails, LLMError is
raised — the Alexa handler turns that into a graceful spoken message.

History is a list of {"role": "user"|"assistant", "text": str}, oldest first.
"""
from __future__ import annotations

import logging
from typing import Callable, List, Dict

import httpx

from .config import Config

log = logging.getLogger("oracle.llm")

History = List[Dict[str, str]]


class LLMError(Exception):
    """Raised when no provider could produce an answer."""


GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def _call_gemini(question: str, history: History) -> str:
    """Call the Gemini REST API. Raises on any failure."""
    contents = []
    for turn in history:
        role = "model" if turn.get("role") == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": turn["text"]}]})
    contents.append({"role": "user", "parts": [{"text": question}]})

    payload = {
        "system_instruction": {"parts": [{"text": Config.SYSTEM_PROMPT}]},
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": Config.MAX_TOKENS,
            # Disable "thinking": flash models otherwise spend the token budget on
            # internal reasoning (truncated answers) and take 10s+ — too slow for voice.
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }
    url = GEMINI_URL.format(model=Config.GEMINI_MODEL)
    resp = httpx.post(
        url,
        # Key in a header, NOT the URL query: httpx logs request URLs, so a key in the
        # query string would leak into logs on every call.
        headers={"x-goog-api-key": Config.GEMINI_API_KEY},
        json=payload,
        timeout=Config.LLM_TIMEOUT,
    )
    resp.raise_for_status()  # 429 / 4xx / 5xx -> HTTPStatusError -> fallback
    data = resp.json()
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as e:
        raise LLMError(f"gemini: unexpected response shape: {data!r}") from e
    text = (text or "").strip()
    if not text:
        raise LLMError("gemini: empty answer")
    return text


def _call_groq(question: str, history: History) -> str:
    """Call the Groq chat-completions API (OpenAI-compatible). Raises on any failure."""
    messages = [{"role": "system", "content": Config.SYSTEM_PROMPT}]
    for turn in history:
        role = "assistant" if turn.get("role") == "assistant" else "user"
        messages.append({"role": role, "content": turn["text"]})
    messages.append({"role": "user", "content": question})

    payload = {
        "model": Config.GROQ_MODEL,
        "messages": messages,
        "max_tokens": Config.MAX_TOKENS,
    }
    resp = httpx.post(
        GROQ_URL,
        headers={"Authorization": f"Bearer {Config.GROQ_API_KEY}"},
        json=payload,
        timeout=Config.LLM_TIMEOUT,
    )
    resp.raise_for_status()
    data = resp.json()
    try:
        text = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as e:
        raise LLMError(f"groq: unexpected response shape: {data!r}") from e
    text = (text or "").strip()
    if not text:
        raise LLMError("groq: empty answer")
    return text


def _providers() -> List[tuple[str, Callable[[str, History], str], str]]:
    """Ordered (name, fn, api_key). Order defines primary -> fallback."""
    return [
        ("gemini", _call_gemini, Config.GEMINI_API_KEY),
        ("groq", _call_groq, Config.GROQ_API_KEY),
    ]


def ask(question: str, history: History | None = None) -> str:
    """Return an answer, trying providers in order. Raises LLMError if all fail."""
    history = history or []
    last_err: Exception | None = None
    tried = 0
    for name, fn, api_key in _providers():
        if not api_key:
            continue
        tried += 1
        try:
            answer = fn(question, history)
            if tried > 1:
                log.warning("llm: answered via fallback provider %s", name)
            return answer
        except Exception as e:  # noqa: BLE001 - any failure -> next provider
            last_err = e
            log.warning("llm: provider %s failed: %s", name, e)
            continue
    if tried == 0:
        raise LLMError("no LLM provider configured (set GEMINI_API_KEY and/or GROQ_API_KEY)")
    raise LLMError(f"all LLM providers failed; last error: {last_err}") from last_err
