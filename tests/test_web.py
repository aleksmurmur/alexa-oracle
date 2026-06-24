"""Flask endpoint tests: real /alexa route -> WebserviceSkillHandler -> skill,
with signature/timestamp verification disabled (ORACLE_VERIFY_REQUESTS=false set
in conftest) and the LLM mocked. Confirms the HTTP layer wires up and returns a
valid Alexa response envelope.
"""
import json

import pytest

from tests.conftest import make_envelope, ask_request, launch_request


@pytest.fixture
def client():
    from app.web import app
    app.testing = True
    return app.test_client()


def _envelope_dict(request: dict) -> dict:
    # Round-trip through the SDK to produce a valid envelope dict (serialize() returns a dict).
    from ask_sdk_core.serialize import DefaultSerializer
    env = make_envelope(request)
    return DefaultSerializer().serialize(env)


def test_healthz(client):
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.data == b"ok"


def test_alexa_endpoint_returns_answer(client, monkeypatch):
    monkeypatch.setattr("app.llm.ask", lambda q, history=None: "Mocked oracle answer.")
    resp = client.post("/alexa", json=_envelope_dict(ask_request("why is the sky blue")))
    assert resp.status_code == 200
    body = resp.get_json()
    assert "Mocked oracle answer." in body["response"]["outputSpeech"]["ssml"]


def test_alexa_endpoint_launch(client):
    resp = client.post("/alexa", json=_envelope_dict(launch_request()))
    assert resp.status_code == 200
    body = resp.get_json()
    assert "Oracle here" in body["response"]["outputSpeech"]["ssml"]
