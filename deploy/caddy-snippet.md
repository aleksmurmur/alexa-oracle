# Caddy vhost for the Oracle endpoint (add to the `edge` role Caddyfile on the prosloyka)

Not deployed yet (DNS + keys pending). When ready:

1. DNS: `alexa-oracle` A -> `5.42.101.223` (the prosloyka), like `mtx` / `ha`.
2. Add this vhost to `roles/edge/templates/Caddyfile.j2` in the matrix-infra repo,
   gated behind a `livekit`-style enable flag. Path-allowlist: only the skill endpoint
   is public, everything else 403.

```caddy
alexa-oracle.lexamur.ru {
    @skill path /alexa /healthz
    handle @skill {
        # Backend runs on the Pi (tunnel IP), bound to 10.0.0.6:8130
        reverse_proxy 10.0.0.6:8130
    }
    handle {
        respond 403
    }
}
```

Amazon requires a valid CA cert (Let's Encrypt via Caddy is fine). The backend itself
also verifies the Alexa request signature (`ORACLE_VERIFY_REQUESTS=true`), so even if the
URL leaks, only Amazon-signed requests are processed.
