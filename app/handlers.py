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


class AskOracleIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name(ASK_INTENT)(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        query = None
        intent = handler_input.request_envelope.request.intent
        if intent and intent.slots and QUERY_SLOT in intent.slots:
            query = intent.slots[QUERY_SLOT].value
        if not query or not query.strip():
            log.info("AskOracle: empty query slot")
            return handler_input.response_builder.speak(NO_QUERY).ask(WELCOME_REPROMPT).response

        history = _get_history(handler_input)
        t0 = time.monotonic()
        try:
            answer = llm.ask(query, history)
        except llm.LLMError as e:
            log.warning("AskOracle: LLM unavailable after %.1fs: %s", time.monotonic() - t0, e)
            # Keep the session open so the user can retry; don't poison history.
            return handler_input.response_builder.speak(LLM_DOWN).ask(REPROMPT).response
        log.info("AskOracle q=%r (%.1fs) a=%r", query, time.monotonic() - t0, answer[:160])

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
    sb.add_request_handler(AskOracleIntentHandler())
    sb.add_request_handler(HelpIntentHandler())
    sb.add_request_handler(CancelOrStopIntentHandler())
    sb.add_request_handler(FallbackIntentHandler())
    sb.add_request_handler(SessionEndedRequestHandler())
    sb.add_exception_handler(CatchAllExceptionHandler())
    return sb.create()


skill = build_skill()
