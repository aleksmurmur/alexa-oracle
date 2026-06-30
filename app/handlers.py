"""Alexa Custom Skill request handlers (ask-sdk-core).

Skill "The Oracle": the user asks a free-text question (AMAZON.SearchQuery slot),
we forward it to the LLM (Gemini -> Groq fallback) and speak the answer back,
keeping a short conversation history within the session for follow-up questions.
All user-facing text is English (Alexa has no Russian locale).
"""
from __future__ import annotations

import logging
import time

from ask_sdk_core.skill_builder import SkillBuilder
from ask_sdk_core.dispatch_components import AbstractRequestHandler, AbstractExceptionHandler
from ask_sdk_core.handler_input import HandlerInput
from ask_sdk_core.utils import is_request_type, is_intent_name
from ask_sdk_model import Response

from . import llm
from .config import Config

log = logging.getLogger("oracle.handlers")

ASK_INTENT = "AskOracleIntent"
QUERY_SLOT = "query"

# AMAZON.SearchQuery needs exactly one carrier word before the slot, and that word is
# stripped from the captured value. To keep the meaning ("who X" vs "why X"), we use one
# intent per leading word (each with a single-word sample like "who {query}") and glue the
# word back here from the intent name. ASK_INTENT uses real carriers (ask/tell me/...), so
# its query is passed through as-is (empty prefix).
LEAD_WORDS = {
    "WhoIntent": "who", "WhatIntent": "what", "WhyIntent": "why", "HowIntent": "how",
    "WhenIntent": "when", "WhereIntent": "where", "WhichIntent": "which", "WhoseIntent": "whose",
    "IsIntent": "is", "AreIntent": "are", "WasIntent": "was", "CanIntent": "can",
    "CouldIntent": "could", "DoIntent": "do", "DoesIntent": "does", "DidIntent": "did",
    "ShouldIntent": "should", "WouldIntent": "would", "WillIntent": "will",
}
QUESTION_INTENTS = {ASK_INTENT: "", **LEAD_WORDS}

WELCOME = "Oracle here. Ask me anything."
WELCOME_REPROMPT = "What would you like to ask?"
HELP = "Ask me any question, for example: ask the oracle why the sky is blue. What is your question?"
GOODBYE = "Goodbye."
REPROMPT = "Anything else?"
NO_QUERY = "I didn't catch a question. What would you like to ask?"
LLM_DOWN = "Sorry, I couldn't reach my brain right now. Please try again in a moment."


def _get_history(handler_input: HandlerInput) -> list:
    return handler_input.attributes_manager.session_attributes.get("history", [])


def _save_history(handler_input: HandlerInput, history: list) -> None:
    # Keep only the most recent N turns (each turn = user + assistant = 2 entries).
    trimmed = history[-(2 * Config.MAX_HISTORY_TURNS):]
    handler_input.attributes_manager.session_attributes["history"] = trimmed


class LaunchRequestHandler(AbstractRequestHandler):
    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_request_type("LaunchRequest")(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        return (
            handler_input.response_builder
            .speak(WELCOME)
            .ask(WELCOME_REPROMPT)
            .response
        )


class QuestionIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input: HandlerInput) -> bool:
        if not is_request_type("IntentRequest")(handler_input):
            return False
        intent = handler_input.request_envelope.request.intent
        return bool(intent) and intent.name in QUESTION_INTENTS

    def handle(self, handler_input: HandlerInput) -> Response:
        intent = handler_input.request_envelope.request.intent
        prefix = QUESTION_INTENTS.get(intent.name, "")
        slot_val = ""
        if intent.slots and QUERY_SLOT in intent.slots:
            slot_val = intent.slots[QUERY_SLOT].value or ""
        # Glue the stripped leading word back onto the captured query.
        query = (prefix + " " + slot_val).strip()
        if not query:
            log.info("Question(%s): empty query slot", intent.name)
            return handler_input.response_builder.speak(NO_QUERY).ask(WELCOME_REPROMPT).response

        history = _get_history(handler_input)
        t0 = time.monotonic()
        try:
            answer = llm.ask(query, history)
        except llm.LLMError as e:
            log.warning("AskOracle: LLM unavailable after %.1fs: %s", time.monotonic() - t0, e)
            # Keep the session open so the user can retry; don't poison history.
            return handler_input.response_builder.speak(LLM_DOWN).ask(REPROMPT).response
        log.info("Question q=%r (%.1fs) a=%r", query, time.monotonic() - t0, answer[:160])

        history = history + [
            {"role": "user", "text": query},
            {"role": "assistant", "text": answer},
        ]
        _save_history(handler_input, history)
        return handler_input.response_builder.speak(answer).ask(REPROMPT).response


class HelpIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name("AMAZON.HelpIntent")(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        return handler_input.response_builder.speak(HELP).ask(WELCOME_REPROMPT).response


class CancelOrStopIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input: HandlerInput) -> bool:
        return (
            is_intent_name("AMAZON.CancelIntent")(handler_input)
            or is_intent_name("AMAZON.StopIntent")(handler_input)
        )

    def handle(self, handler_input: HandlerInput) -> Response:
        # End the session.
        return handler_input.response_builder.speak(GOODBYE).set_should_end_session(True).response


class FallbackIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name("AMAZON.FallbackIntent")(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        return handler_input.response_builder.speak(NO_QUERY).ask(WELCOME_REPROMPT).response


class SessionEndedRequestHandler(AbstractRequestHandler):
    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_request_type("SessionEndedRequest")(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        return handler_input.response_builder.response


class CatchAllExceptionHandler(AbstractExceptionHandler):
    """Any unhandled error -> a graceful spoken message, never a 500 to Alexa."""

    def can_handle(self, handler_input: HandlerInput, exception: Exception) -> bool:
        return True

    def handle(self, handler_input: HandlerInput, exception: Exception) -> Response:
        log.exception("oracle: unhandled exception: %s", exception)
        return handler_input.response_builder.speak(LLM_DOWN).ask(REPROMPT).response


def build_skill():
    sb = SkillBuilder()
    if Config.SKILL_ID:
        sb.skill_id = Config.SKILL_ID
    sb.add_request_handler(LaunchRequestHandler())
    sb.add_request_handler(QuestionIntentHandler())
    sb.add_request_handler(HelpIntentHandler())
    sb.add_request_handler(CancelOrStopIntentHandler())
    sb.add_request_handler(FallbackIntentHandler())
    sb.add_request_handler(SessionEndedRequestHandler())
    sb.add_exception_handler(CatchAllExceptionHandler())
    return sb.create()


skill = build_skill()
