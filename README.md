# alexa-oracle

Self-hosted **Alexa Custom Skill** backend "**The Oracle**": ask a free-text question
by voice, get an answer from an LLM. **Gemini 2.5 Flash** (primary) with **Groq /
Llama 3.3 70B** fallback when Gemini hits its free-tier limit. English only (Alexa has
no Russian locale).

No AWS Lambda: the skill calls **our own HTTPS endpoint**. Amazon request signatures are
verified by the official `ask-sdk-webservice-support`, so only Amazon can invoke us.

## Layout
```
app/
  config.py    # config from env (API keys, models, prompt, limits)
  llm.py       # Gemini -> Groq fallback (httpx)
  handlers.py  # Alexa request handlers (ask-sdk-core) + session conversation memory
  web.py       # thin Flask layer: POST /alexa (+ /healthz), signature verification
skill/
  interaction-model.json   # Alexa interaction model (invocation: "the oracle")
Dockerfile                 # runtime image (python:3.13-slim, non-root, gunicorn)
docker-compose.yml         # run: env_file .env, bind ${ORACLE_BIND}:8130, healthcheck
deploy/
  alexa-oracle.service     # systemd unit (bare gunicorn — alternative to Docker)
  caddy-snippet.md         # Caddy vhost (prosloyka edge)
tests/                     # pytest; real dispatch + fallback, only LLM HTTP mocked
```

`requirements.txt` is **runtime only** (what the image installs); dev/test deps are in
`requirements-dev.txt`.

## Local dev / tests (no keys, no deploy needed)
```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest                       # 18 tests, all green
# run locally without Amazon signature verification:
ORACLE_VERIFY_REQUESTS=false flask --app app.web run -p 8130
```

## Docker
```bash
docker compose build
ORACLE_VERIFY_REQUESTS=false docker run --rm -p 127.0.0.1:8130:8130 \
  -e ORACLE_VERIFY_REQUESTS=false alexa-oracle:latest   # smoke: curl /healthz -> ok
# real run: fill .env, then
docker compose up -d
```
The tests mock the LLM HTTP calls; they exercise the real skill dispatch, the
Gemini→Groq fallback, multi-turn context, and graceful error handling.

## Try how it answers (local, one free key, no Alexa/domain/deploy)
1. Get a free Gemini key (1 min, no card): <https://aistudio.google.com/apikey>.
2. Run the app with the key:
   ```bash
   docker run --rm -p 127.0.0.1:8130:8130 \
     -e ORACLE_VERIFY_REQUESTS=false -e GEMINI_API_KEY=YOUR_KEY alexa-oracle:latest
   ```
3. Talk to it from the terminal (real Alexa-shaped requests, multi-turn):
   ```bash
   python3 scripts/ask.py                       # interactive
   python3 scripts/ask.py "why is the sky blue" # one-shot
   ```
   Without a key you get "Sorry, I couldn't reach my brain" — that still proves the wiring.

## Status / what's pending (needs your action)
The code + tests are done. A **real run** still needs (deliberately not done yet):

1. **API keys (free, no credit card):**
   - Gemini: <https://aistudio.google.com/apikey>
   - Groq: <https://console.groq.com/keys>
   - Copy `.env.example` -> `.env`, fill `GEMINI_API_KEY` / `GROQ_API_KEY`.
2. **Deploy on the Pi** (Docker, behind Caddy on the prosloyka, like Matrix/HA):
   - put `.env` next to `docker-compose.yml`; set `ORACLE_BIND=10.0.0.6` (tunnel IP).
   - `docker compose up -d` (the container is gunicorn on `10.0.0.6:8130`, non-root, mem-capped).
   - (Alternative without Docker: `deploy/alexa-oracle.service` bare gunicorn.)
   - DNS: `alexa-oracle` A -> `5.42.101.223`; add the vhost from `deploy/caddy-snippet.md`
     to the `edge` role (Let's Encrypt; path-allowlist: only `/alexa` + `/healthz`).
3. **Create the Alexa skill** (developer.amazon.com, Alexa Skills Kit):
   - New **Custom** skill, model **provide your own** (not Alexa-hosted).
   - Invocation name: **the oracle**. Import `skill/interaction-model.json` (Build > JSON Editor).
   - Endpoint: **HTTPS** -> `https://alexa-oracle.lexamur.ru/alexa`; cert: "trusted CA" (Let's Encrypt).
   - Copy the **Skill ID** into `.env` as `ORACLE_SKILL_ID` (defence in depth), restart the service.
   - Build the model, test in the console / on the Echo:
     "Alexa, ask the oracle why the sky is blue."

## Notes
- Answers are kept short (`ORACLE_MAX_TOKENS`, terse system prompt) — they're spoken aloud,
  and short answers also stay well under Alexa's ~8s response limit.
- Conversation context is kept per session (follow-up questions work until the session ends).
- Keep `ORACLE_VERIFY_REQUESTS=true` in production.
