# TODO_VERIFY: unverified provider assumptions and known issues

Nothing below has been run against a live provider. Every integration has a mock path and the app runs end to end with no keys.

## Gnani (voice). Docs read: https://docs.gnani.ai (STT overview, TTS inference, audio formats, voices, languages)

Implemented in `backend/voice/gnani.py` using only what the docs state. Request shapes are unit-tested with `httpx.MockTransport`, **not** against the real API (no key available).

| Item | Status |
|---|---|
| Base URL `https://api.vachana.ai`, header `X-API-Key-ID` | Stated in docs |
| STT `POST /stt/v3` multipart (`audio_file`, `language_code`, `model`, `format`), response `transcript` + `detected_language_code` | Stated in docs/marketing example. `model=prisma-v3.0` and `format=codemix` come from the docs' own Hindi/English example |
| STT accepted audio container / sample rate for REST | Not stated in docs, but WAV at 24 kHz worked live. The browser sends 16 kHz mono 16-bit WAV: not yet tested with a real mic |
| STT streaming `WS /stt/v3/stream` | Exists, **message format not read** (`docs.gnani.ai/api/STT/stt-websocket.md`). Not used. Push-to-talk + REST (clips up to 30 s) instead, so latency is per-utterance, not streaming |
| `language_code` values: `hi-IN`, `en-IN`, `indic-auto`, lists like `hi-IN,en-IN` | Stated. We use `indic-auto` for "Auto" |
| TTS `POST /api/v1/tts/inference`, JSON in, binary audio out | Stated |
| TTS `voice` default, `language` default, `speed` default | **Not stated.** We always send `voice` (`GNANI_VOICE`, default `Shivani`) and `language` (`hi-IN`/`en-IN`) |
| TTS `timbre-v3.0` + voice `Shivani` speaks both Hindi and English naturally | Docs list Hindi and English samples per voice. **Listen and confirm** |
| TTS rate limit: docs example shows "Only 1 active request is allowed at a time" (429) | Adapter serializes TTS requests with a lock. Plan limits **not read** |
| Pricing, free trial, signup terms | **Not read** (`limits-and-billing.md`). Anything costing money: ask before enabling `MOCK_VOICE=0` |
| Marketing TTS sample uses `vachana-voice-v3` / voice `Karan`, which are not in the official catalog | We ignore it and use the docs' model names |
| Latency, real-world Hindi/Hinglish accuracy | Unmeasured |

To switch on: set `GNANI_API_KEY`, `MOCK_VOICE=0`.

## Voice loop design limits (by design, not bugs)
- Turn-taking is push-to-talk. No VAD yet.
- Barge-in: when the caller presses "Hold to talk" the browser stops playback and sends `interrupt`. The server does not stop in-flight TTS synthesis.
- Mock mode cannot transcribe microphone audio (it says so). Mock "TTS" returns a short beep; the browser speaks the text with `speechSynthesis` if available.
- Browser capture uses `ScriptProcessorNode` (deprecated but universally supported); move to AudioWorklet if it misbehaves.
- The call panel has been type-checked and built, but **not yet exercised in a real browser with a real microphone** at this point in the build.

## Environment notes
- `package.json` pins `pnpm@12.3.4`, which fails to self-install on the dev machine. Build was run with pnpm 10.15.1 and `npm_config_manage_package_manager_versions=false`.

## Credentials / integration status (checked 2026-12-13; secrets live only in the gitignored `.env`)
| Integration | Status |
|---|---|
| Gemini (`LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-3.1-flash-lite`) | **Verified**: key valid, `generateContent` returned a correct Hinglish intent in ~1.4 s. `gemini-2.5-flash` returns 404 ("no longer available to new users") for this key, so do not use it |
| Supabase REST (`SUPABASE_URL` + service key) | **Verified**: `/rest/v1/` returns 200. No tables exist yet |
| Supabase Postgres from the backend | **Blocked**: needs `DATABASE_URL` with the DB password (not provided). Backend runs on SQLite meanwhile. Apply `supabase/migrations/0001_init.sql` via the Supabase MCP (after `/mcp` authentication) or the SQL editor, then set `DATABASE_URL` |
| Supabase MCP (`.mcp.json`, project scope) | Added. **Needs interactive OAuth**: run `claude /mcp`, pick `supabase`, Authenticate |
| Gnani MCP (`.mcp.json`: `uvx gnani-mcp`, stdio, docs.gnani.ai/mcp/introduction.md) | Added without a key. Needs `GNANI_API_KEY` in the environment or `~/.gnani/credentials` (`api_key = ...`) |
| Gnani API key + adapters | **Verified live (2026-12-13)**: TTS (`timbre-v3.0`, `Shivani`, 24 kHz WAV) spoke Hindi and English (1.4-3.8 s); STT (`prisma-v3.0`, `codemix`) transcribed that audio back exactly in both languages with `hi-IN`/`en-IN` and with `indic-auto` (1.2-2.5 s). REST accepts WAV. Still untested: 16 kHz browser WAV with a real microphone, noisy/telephony audio, Hinglish accuracy, rate limits. Real STT writes numbers as words in Hindi ("ग्यारह बजे") and digits in English ("11:00"); the NLU handles both |

## Agent (Task 3) notes
- Dialog logic (slot filling, availability, booking) is deterministic code in `backend/agent/graph.py`. The LLM only (1) understands the utterance and (2) phrases grounded FAQ answers. All other replies are vetted templates, so dates, times, services and prices cannot be garbled. Trade-off: replies are less conversational than a free-form LLM.
- **Verified live with Gemini (`gemini-3.1-flash-lite`)**: Hinglish booking, English FAQ (price, address from the knowledge base), medical-advice handoff, Devanagari cancellation. Per-turn latency measured 1.6-3.4 s (one Gemini call per turn; a FAQ turn adds a second call plus the spoken filler). That is slow for a phone call; not optimised.
- Mock-mode Hindi FAQ answers are static templates (hours, address, parking, policy), so editing the knowledge base only changes English mock answers and all Gemini answers.
- A filler phrase ("One moment please") is only spoken before the LLM-backed FAQ step. Booking/cancel tool calls are fast local queries and do not get one.
- Name matching for cancel/reschedule: phone number must match; names are compared only when both are Latin script (a Devanagari name cannot be matched to a Latin one, so the phone decides). Lookup is name + phone as specified, nothing stronger: anyone who knows both can cancel. Acceptable for a demo; not for production.
- Overlap protection for 60-minute services is enforced in the tools inside one transaction; the DB unique index only guards identical start times. On Postgres add an exclusion constraint (`btree_gist`) before real use.
- `CLASSIFIER=adapted` falls back to generic until `ml/predict.py` exists (Task 6).
- Handoff owner notification (Task 4) is not wired yet: handoffs are written to the DB only.
- Language handling for typed text is heuristic (Devanagari or 2+ romanised Hindi words = Hindi) and sticky for short replies. Spoken language comes from Gnani STT.

## Handoff notifications (Task 4)
| Item | Status |
|---|---|
| DB record + 3-line summary (who / wanted / why) | Done and tested. Written before any alert is attempted |
| Log fallback | Done and tested |
| Telegram (`@hellodesk_Bot`) | Bot token verified live (`getMe`). **Not yet sent to**: needs `TELEGRAM_CHAT_ID`, which appears once the owner sends `/start` to the bot. Request shape unit-tested only |
| Twilio WhatsApp/SMS | Implemented from Twilio's public Messages API, **no credentials, never run**. WhatsApp also needs the sandbox join or an approved sender |
| httpx request logging | Silenced globally (it logged full URLs, and Telegram's token is in the URL). Caught by a test |
| The caller is told "someone will call you back" but nothing places that call: the owner must act on the alert | By design (no live transfer) |

## Dashboard (Task 5)
- **Verified in a real browser** (Edge driven by Playwright, `python scripts/e2e/run.py`, mock voice/LLM, throwaway DB): typed booking and handoff calls through the call panel; overview, call history (filters, transcript, owner correction), appointments, handoffs (resolve), knowledge base edit + re-index, insights, settings (save, sidebar name updates) and a 390px-wide layout with no horizontal scroll. Dark mode was styled with the same CSS variables but **not** visually checked.
- Not browser-tested: a real microphone / Gnani voice in the call panel, the retrain button (Task 6), and polling behaviour over a long session.
- "Time saved" is an estimate: finished-without-handoff calls x 4 minutes (formula shown in the UI). Not a measurement.
- Insights shows model-comparison numbers only from `ml/results/latest.json`; with no file it shows an honest empty state. The expected shape is `{generated_at, dataset:{synthetic,test_size,note}, path, models:{<name>:{intent_accuracy, handoff_precision, handoff_recall, avg_latency_ms, cost_per_1k_usd}}}`.
- The dashboard has no authentication (demo mode, per scope). Anyone who can reach the backend port can read transcripts and phone numbers: do not expose it publicly as is.
- Calls-per-day buckets use UTC dates; call times are shown in IST.

## Adaption (Task 6): what was run and found
- Run: `datasets.adapt` on the 1,644-row synthetic TRAIN split (never val/test), column mapping prompt=utterance, completion=label, context=[language]; estimated 17 credits; it took **well over 75 minutes** against a 31-minute estimate. Credits were reserved at launch; the balance and the money value of a credit were never visible to us.
- Output (`ml/data/adaption_download.jsonl`, gitignored): 835 rows, columns `enhanced_prompt` (always empty), `enhanced_completion` (free text, ~500 characters, **0 of 835 carry our label**), original `utterance`/`label`/`row_id`. Labels were unchanged. Report: `ml/results/adaption_run.json`.
- A first version of our post-processing picked the original columns by mistake and reported a meaningless "835 kept, 0 changed". That was found and fixed; the committed report is from the corrected code.
- Outcome on the held-out set: Adaption-curated rows 87.1% intent accuracy vs 88.1% for the full original data (within noise at n=101) and clearly worse handoff precision; better than the plain-dedupe control (83.2%). Not an improvement.
- AutoScientist (model training) was **not** used: docs recommend 20,000+ domain rows and say nothing about serving a downloaded checkpoint.
- Not tested: other Adaption recipes (`augment`, `expand`, `translate`, `localize`, `invent`) that may suit classification data better than `adapt`.

## Telephony (Task 8): researched, deliberately NOT implemented
Twilio's public pages (read 2026-12-13) confirm: bidirectional audio uses `<Connect><Stream url="wss://...">` (one stream per call, `wss` only, no query string, parameters via `<Parameter>`, inbound track only, your server must accept secure WebSockets on 443 and validate `X-Twilio-Signature`); outbound calls to India must come from non-Indian numbers; commercial calls need recipient consent (TRAI).
**Could not confirm**: whether local +91 numbers are sold at all, KYC/approval time, any India price, trial-account limits (the help article would not load), and the Media Streams audio encoding (mulaw 8 kHz is the commonly used format but the page that documents it was not read). Building the bridge also needs a paid Twilio account, a number, and a public wss URL (ngrok), i.e. credentials and money, so it was skipped rather than written blind. The existing pipeline is ready for it: a Twilio bridge would only need to feed 8 kHz audio into `CallSession.handle_audio` (Gnani STT accepts `x-sample-rate: 8000` on its realtime API) and request mulaw/8 kHz TTS (`container: mulaw` is documented for Gnani TTS).

## Security (Task 7)
See SECURITY.md. Verified by tests (95 backend tests) and the browser test; the production CSP was checked against the running app by `scripts/e2e/run.py`.
