"""Thin Flask web layer.

Exposes a single POST endpoint that Amazon calls. Signature + timestamp
verification (so ONLY Amazon can invoke us) is done by the official
ask-sdk-webservice-support handler. Verification can be disabled via
ORACLE_VERIFY_REQUESTS=false for local testing only.
"""
from __future__ import annotations

import logging

from flask import Flask, request, jsonify, Response as FlaskResponse
from ask_sdk_webservice_support.webservice_handler import WebserviceSkillHandler

from .handlers import skill
from .config import Config

logging.basicConfig(level=logging.INFO)
# httpx logs the full request URL at INFO — keep it quiet so no key/PII lands in logs.
logging.getLogger("httpx").setLevel(logging.WARNING)

app = Flask(__name__)

_webservice_handler = WebserviceSkillHandler(
    skill=skill,
    verify_signature=Config.VERIFY_REQUESTS,
    verify_timestamp=Config.VERIFY_REQUESTS,
)


@app.get("/healthz")
def healthz() -> FlaskResponse:
    return FlaskResponse("ok", mimetype="text/plain")


@app.post("/alexa")
def alexa() -> FlaskResponse:
    response = _webservice_handler.verify_request_and_dispatch(
        http_request_headers=request.headers,
        http_request_body=request.get_data(as_text=True),
    )
    # The SDK returns the serialized response as a dict; serialize to JSON for the HTTP body.
    if isinstance(response, (str, bytes)):
        return FlaskResponse(response, mimetype="application/json")
    return jsonify(response)


# `flask --app app.web run` for local dev; gunicorn `app.web:app` in production.
