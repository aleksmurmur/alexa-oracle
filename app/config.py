"""Configuration loaded from environment variables.

Secrets (API keys) are NEVER hardcoded — they come from the environment
(see .env.example). The service runs fine with keys absent for unit tests
(LLM calls are mocked); a real run requires GEMINI_API_KEY and/or GROQ_API_KEY.
"""
import os

DEFAULT_SYSTEM_PROMPT = (
    "You are The Oracle, a friendly and knowledgeable voice assistant on an Amazon Echo. "
    "Give a direct, helpful answer to every question in at most 2-3 short sentences of plain spoken English. "
    "No markdown, bullet lists, code blocks, emoji or URLs — the answer is read aloud. "
    "If a question is vague, make a reasonable assumption and answer it anyway; "
    "give opinions, suggestions and best guesses confidently. "
    "Only say you don't know when the answer needs real-time data you cannot have "
    "(today's weather, live news) or is genuinely unknowable — never refuse a "
    "general-knowledge, advice, or opinion question."
)


def _get_bool(name: str, default: bool) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


class Config:
    # --- LLM providers (primary: Gemini, fallback: Groq) ---
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
    GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")

    # Keep answers short (spoken) and fast. Alexa hard-limits a skill response to ~8s.
    MAX_TOKENS = int(os.environ.get("ORACLE_MAX_TOKENS", "200"))
    LLM_TIMEOUT = float(os.environ.get("ORACLE_LLM_TIMEOUT", "6.0"))  # seconds, must stay < ~8s

    SYSTEM_PROMPT = os.environ.get("ORACLE_SYSTEM_PROMPT") or DEFAULT_SYSTEM_PROMPT

    # How many (user, assistant) turns of context to keep within an Alexa session.
    MAX_HISTORY_TURNS = int(os.environ.get("ORACLE_MAX_HISTORY", "6"))

    # --- Web / Alexa request verification ---
    # In production keep signature+timestamp verification ON. Disable ONLY for local
    # testing without real Amazon requests (ORACLE_VERIFY_REQUESTS=false).
    VERIFY_REQUESTS = _get_bool("ORACLE_VERIFY_REQUESTS", True)
    # Optional: restrict to a specific Alexa skill id (defence in depth). Empty = any.
    SKILL_ID = os.environ.get("ORACLE_SKILL_ID", "")
