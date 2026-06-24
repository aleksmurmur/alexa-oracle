"""Shared test helpers: build real Alexa request envelopes and invoke the real skill.

We deserialize hand-built request JSON into the SDK's RequestEnvelope and call
skill.invoke(...) — exercising the real dispatch + handler code. Only the LLM call
is mocked. Request verification is disabled here (no real Amazon signatures in tests).
"""
import os
import json

# Must be set before app.config is imported, so the web layer builds with verification off.
os.environ.setdefault("ORACLE_VERIFY_REQUESTS", "false")

import pytest
from ask_sdk_core.serialize import DefaultSerializer
from ask_sdk_model import RequestEnvelope

_serializer = DefaultSerializer()

_APP_ID = "amzn1.ask.skill.test"
_USER_ID = "amzn1.ask.account.test"


def make_envelope(request: dict, session_attributes: dict | None = None, new_session: bool = False):
    env = {
        "version": "1.0",
        "session": {
            "new": new_session,
            "sessionId": "amzn1.echo-api.session.test",
            "application": {"applicationId": _APP_ID},
            "attributes": session_attributes or {},
            "user": {"userId": _USER_ID},
        },
        "context": {
            "System": {
                "application": {"applicationId": _APP_ID},
                "user": {"userId": _USER_ID},
                "device": {"deviceId": "dev-test", "supportedInterfaces": {}},
            }
        },
        "request": request,
    }
    return _serializer.deserialize(json.dumps(env), RequestEnvelope)


def launch_request() -> dict:
    return {"type": "LaunchRequest", "requestId": "r1", "timestamp": "2024-01-01T00:00:00Z", "locale": "en-US"}


def intent_request(name: str, slots: dict | None = None) -> dict:
    req = {
        "type": "IntentRequest",
        "requestId": "r1",
        "timestamp": "2024-01-01T00:00:00Z",
        "locale": "en-US",
        "intent": {"name": name, "confirmationStatus": "NONE"},
    }
    if slots is not None:
        req["intent"]["slots"] = {
            k: {"name": k, "value": v, "confirmationStatus": "NONE"} for k, v in slots.items()
        }
    return req


def ask_request(query) -> dict:
    return intent_request("AskOracleIntent", {"query": query})


def speech_of(response_envelope) -> str:
    """Return the spoken text (SSML stripped of the <speak> wrapper) or '' if none."""
    out = response_envelope.response.output_speech
    if out is None:
        return ""
    return getattr(out, "ssml", None) or getattr(out, "text", "") or ""


@pytest.fixture
def invoke():
    from app.handlers import skill

    def _invoke(request: dict, session_attributes: dict | None = None):
        env = make_envelope(request, session_attributes)
        return skill.invoke(request_envelope=env, context=None)

    return _invoke
