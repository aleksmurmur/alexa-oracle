#!/usr/bin/env python3
"""Local terminal client for The Oracle.

Talk to the running service over POST /alexa with real Alexa-shaped requests — no Echo,
no domain, no signature verification. Multi-turn: the session (and its history) is kept
between turns, exactly like a real skill session.

First run the app with at least one LLM key, e.g.:

    docker run --rm -p 127.0.0.1:8130:8130 \\
        -e ORACLE_VERIFY_REQUESTS=false -e GEMINI_API_KEY=YOUR_KEY alexa-oracle:latest

Then:

    python3 scripts/ask.py                       # interactive chat
    python3 scripts/ask.py "why is the sky blue" # one-shot
"""
import datetime
import json
import os
import re
import sys
import urllib.request
import uuid

URL = os.environ.get("ORACLE_URL", "http://127.0.0.1:8130/alexa")
APP = "amzn1.ask.skill.local-try"
USER = "amzn1.ask.account.local"
SID = "sess-" + uuid.uuid4().hex


def _envelope(text, attrs, new):
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "version": "1.0",
        "session": {
            "new": new,
            "sessionId": SID,
            "application": {"applicationId": APP},
            "attributes": attrs,
            "user": {"userId": USER},
        },
        "context": {"System": {"application": {"applicationId": APP}, "user": {"userId": USER}}},
        "request": {
            "type": "IntentRequest",
            "requestId": "req-" + uuid.uuid4().hex,
            "timestamp": now,
            "locale": "en-US",
            "intent": {
                "name": "AskOracleIntent",
                "confirmationStatus": "NONE",
                "slots": {"query": {"name": "query", "value": text, "confirmationStatus": "NONE"}},
            },
        },
    }


def _speech(resp):
    out = (resp.get("response") or {}).get("outputSpeech") or {}
    text = out.get("ssml") or out.get("text") or ""
    return re.sub(r"</?speak>", "", text).strip()


def ask(text, attrs, new):
    data = json.dumps(_envelope(text, attrs, new)).encode()
    req = urllib.request.Request(URL, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        resp = json.load(r)
    return _speech(resp), (resp.get("sessionAttributes") or {})


def main():
    args = sys.argv[1:]
    if args:
        print(ask(" ".join(args), {}, True)[0])
        return
    print(f"The Oracle — local chat (empty line / Ctrl-C to quit). {URL}")
    attrs, new = {}, True
    while True:
        try:
            q = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not q:
            break
        try:
            answer, attrs = ask(q, attrs, new)
        except Exception as e:  # noqa: BLE001 - dev tool, surface anything
            print("error:", e)
            continue
        new = False
        print("oracle>", answer)


if __name__ == "__main__":
    main()
