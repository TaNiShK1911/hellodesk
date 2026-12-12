# Security notes

Scope: a hackathon demo of an AI front desk for one clinic. This lists what is protected, how it is tested, and what is
**not** protected. Every item under "Done" has an automated test in `backend/tests/test_security.py` unless marked otherwise.

## Done

| Area | What | Where |
|---|---|---|
| Injection (SQL) | Only parameterized ORM queries; no string-built SQL anywhere. Search text is bound as a parameter. Names are validated to letters, spaces, `.` `'` `-` (so `'); DROP TABLE` is rejected before it reaches a query). | `backend/db`, `backend/agent/tools.py` |
| Input validation | Phone (Indian mobile, 10 digits), name, service, date (max 60 days ahead), time (30-minute grid inside opening hours), all REST bodies via Pydantic with length/range limits, query params bounded (`limit <= 200`). | `tools.py`, `backend/api/rest.py` |
| XSS | Transcripts and every caller-supplied string are rendered as React text, never as HTML. A test fails the build if any component uses `dangerouslySetInnerHTML` / `innerHTML`. Owner alerts are sent as plain text (no Telegram `parse_mode`). | `components/`, `backend/notify/handoff.py` |
| CORS | Locked to `CORS_ORIGINS` (default: the local dev server), methods limited, no credentials. | `backend/main.py` |
| WebSocket origin | CORS does not cover WebSockets, so `/ws/call` rejects any browser `Origin` that is not in `CORS_ORIGINS`. | `backend/api/ws_call.py` |
| Rate limits | REST: 300 reads and 60 writes per minute per client; retraining 3 starts per 10 minutes. WebSocket: 10 connections per minute, 3 concurrent, 40 messages per 10 seconds per client. Exceeding the message limit ends the call. `429` with `Retry-After`. | `backend/security.py` |
| Size and time caps | Chat text 500 chars; WebSocket JSON frames 8 KB; audio per utterance about 60 s; call length `MAX_CALL_SECONDS` (default 600 s); silent calls are hung up after `MAX_IDLE_SECONDS` (90 s). A dropped connection finalizes the call as `dropped`. | `ws_call.py`, `voice/session.py` |
| Secrets | Only in environment variables / the gitignored `.env`; `.env.example` has blanks. The log formatter replaces any configured secret value and phone-number-like text. httpx request logging is silenced because Telegram puts its bot token in the URL (a test caught this). Provider errors never echo the response body. | `config.py`, `logging_config.py` |
| Security headers | Frontend: Content-Security-Policy (production), `X-Frame-Options: DENY`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy` (microphone for this origin only). API responses: `nosniff`, `DENY`, `Cache-Control: no-store`. | `next.config.mjs`, `backend/security.py` |
| Data retention | Transcripts are kept until deleted. The dashboard has "Delete call" (removes transcript, corrections, handoff; keeps the appointment). `scripts/purge_old_calls.py --days N` deletes older calls. Callers hear a recording notice at the start of every call and `consent_recorded` is stored. | `rest.py`, `scripts/purge_old_calls.py` |
| Logs and PII | Logs contain ids, counts and timings, not transcripts, names or numbers. | `logging_config.py` |

## Not done (read before exposing this to the internet)

- **No authentication.** Demo mode by design. Anyone who can reach the backend port can read transcripts and phone numbers, edit the knowledge base, and place calls. Run it on localhost, or put it behind a VPN or an authenticating reverse proxy.
- **Cancel and reschedule are verified only by name + phone number.** Anyone who knows both can cancel that person's appointment.
- **Rate limiting is in memory and per process**, keyed by socket address. Behind a proxy, set `TRUST_PROXY=1` only if the proxy is yours and overwrites `X-Forwarded-For`.
- **Content-Security-Policy allows `'unsafe-inline'` scripts**, because Next.js injects inline scripts and no nonce setup was done.
- **Caller audio** is sent to the speech provider (Gnani) when real voice is enabled, and transcripts of utterances go to the language model provider (Gemini) when it is enabled. Both are third parties; review their terms before using real patient calls.
- **Synthetic training data** is uploaded to Adaption for optimization. Real call transcripts and owner corrections are used for local retraining only, and are never uploaded by the code in this repository.
- The retrain endpoint starts a local training process; it is rate limited but unauthenticated like everything else.
- Dependencies were not audited (`pip audit` / `pnpm audit` not run).
- Not penetration tested.
