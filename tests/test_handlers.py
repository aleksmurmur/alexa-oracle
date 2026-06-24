"""Skill handler tests: real dispatch via skill.invoke, only the LLM mocked.

Verifies welcome, question answering, multi-turn context propagation, empty-slot
handling, graceful LLM-failure handling, and stop/help — by asserting on the actual
spoken text and session attributes the SDK produces.
"""
import pytest

from tests.conftest import launch_request, ask_request, intent_request, speech_of


def test_launch_welcomes_and_keeps_session(invoke):
    resp = invoke(launch_request())
    assert "Oracle here" in speech_of(resp)
    assert resp.response.should_end_session is not True  # session stays open


def test_ask_question_calls_llm_and_speaks_answer(invoke, monkeypatch):
    monkeypatch.setattr("app.llm.ask", lambda q, history=None: "Forty two.")
    resp = invoke(ask_request("the meaning of life"))
    assert "Forty two." in speech_of(resp)
    # history persisted for follow-ups
    history = resp.session_attributes["history"]
    assert history == [
        {"role": "user", "text": "the meaning of life"},
        {"role": "assistant", "text": "Forty two."},
    ]
    assert resp.response.should_end_session is not True


def test_multiturn_passes_growing_history(invoke, monkeypatch):
    calls = []

    def fake_ask(q, history=None):
        calls.append((q, list(history or [])))
        return f"answer to {q}"

    monkeypatch.setattr("app.llm.ask", fake_ask)

    r1 = invoke(ask_request("q1"))
    r2 = invoke(ask_request("q2"), session_attributes=r1.session_attributes)

    assert calls[0] == ("q1", [])                       # first turn: no prior history
    assert calls[1][0] == "q2"
    assert calls[1][1] == [                              # second turn: previous turn included
        {"role": "user", "text": "q1"},
        {"role": "assistant", "text": "answer to q1"},
    ]
    assert "answer to q2" in speech_of(r2)


def test_empty_query_reprompts_without_calling_llm(invoke, monkeypatch):
    called = {"n": 0}

    def fake_ask(q, history=None):
        called["n"] += 1
        return "should not happen"

    monkeypatch.setattr("app.llm.ask", fake_ask)
    resp = invoke(ask_request(None))
    assert called["n"] == 0
    assert "ask" in speech_of(resp).lower()
    assert resp.response.should_end_session is not True


def test_llm_error_is_graceful(invoke, monkeypatch):
    from app import llm

    def boom(q, history=None):
        raise llm.LLMError("providers down")

    monkeypatch.setattr("app.llm.ask", boom)
    resp = invoke(ask_request("anything"))
    assert "couldn't reach my brain" in speech_of(resp).lower()
    # history not poisoned with a failed turn, session stays open to retry
    assert "history" not in resp.session_attributes or resp.session_attributes["history"] == []
    assert resp.response.should_end_session is not True


def test_unexpected_exception_caught(invoke, monkeypatch):
    # A non-LLMError must be caught by the global exception handler (no 500 to Alexa).
    def boom(q, history=None):
        raise ValueError("unexpected")

    monkeypatch.setattr("app.llm.ask", boom)
    resp = invoke(ask_request("anything"))
    assert speech_of(resp)  # produced a spoken response rather than crashing
    assert resp.response.should_end_session is not True


def test_stop_ends_session(invoke):
    resp = invoke(intent_request("AMAZON.StopIntent"))
    assert resp.response.should_end_session is True
    assert "goodbye" in speech_of(resp).lower()


def test_help_explains(invoke):
    resp = invoke(intent_request("AMAZON.HelpIntent"))
    assert "ask" in speech_of(resp).lower()
    assert resp.response.should_end_session is not True
